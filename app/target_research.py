"""Private in-memory auth fork: model-controlled testing never takes over human login."""

import asyncio
import base64
import json
import re
from contextlib import suppress
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from playwright.async_api import Error as BrowserError

from app.errors import GatewayError
from app.target_audit import digest
from app.target_http import CapturedResponse
from app.target_policy import public_url, target_origin


class TargetResearch:
    async def _close_research(self, session):
        self._release_budget_leases(session)
        context, session.research_context = session.research_context, None
        session.research_page = None
        session.research_source_hash = None
        session.research_crashed = False
        session.research_rendering = False
        session.render_document = None
        session.application_responses.clear()
        session.application_response_slots = 0
        session.application_cookie_sources.clear()
        session.native_request = None
        session.research_auth_headers.clear()
        session.armed = False
        if context is not None:
            try:
                async with asyncio.timeout(3):
                    await context.close()
            except (BrowserError, TimeoutError):
                pass

    async def _ensure_research(self, session):
        # Credential-bearing state stays inside this process/Chromium. Scoped
        # mode copies the primary origin. Explicit application mode mirrors the
        # target's dedicated human profile for multi-host SSO/API compatibility.
        # Profiles are never shared between targets; no storage_state file.
        host = urlsplit(session.origin).hostname
        async with asyncio.timeout(20):
            state = await session.context.storage_state(indexed_db=True)
        cookies = [
            cookie
            for cookie in state["cookies"]
            if session.application_access
            or host == cookie["domain"].lstrip(".")
            or host.endswith("." + cookie["domain"].lstrip("."))
        ]
        origins = [
            origin
            for origin in state["origins"]
            if session.application_access or origin["origin"] == session.origin
        ]
        storage = {}
        if self._on_target(session, session.page.url):
            storage = await session.page.evaluate(
                "() => Object.fromEntries(Object.entries(sessionStorage))"
            )

        # Register credential-like storage locally before rendering/capturing any
        # evidence. Preserve ordinary business identifiers and application state.
        def credentials(value, key=""):
            if isinstance(value, dict):
                for name, item in value.items():
                    credentials(item, str(name))
                if isinstance(value.get("name"), str) and "value" in value:
                    credentials(value["value"], value["name"])
                if isinstance(value.get("key"), str) and "value" in value:
                    credentials(value["value"], value["key"])
            elif isinstance(value, list):
                for item in value:
                    credentials(item, key)
            elif isinstance(value, str):
                if re.search(
                    r"token|secret|password|credential|authorization|session|api.?key", key, re.I
                ):
                    session.secret_values.append(value)
                try:
                    decoded = json.loads(value)
                except (ValueError, TypeError):
                    return
                if isinstance(decoded, (dict, list)):
                    credentials(decoded, key)

        credentials(origins)
        credentials(storage)
        session.secret_values = list(dict.fromkeys(session.secret_values))[-256:]
        source_hash = digest({"cookies": cookies, "origins": origins, "session": storage})
        if (
            session.research_context is not None
            and session.research_page is not None
            and not session.research_page.is_closed()
            and not session.research_crashed
            and session.research_source_hash == source_hash
        ):
            return
        await self._close_research(session)
        browser = session.context.browser
        if browser is None:
            raise GatewayError(
                "browser_unavailable", "The target's native browser is unavailable.", 503
            )
        context = await browser.new_context(
            storage_state={"cookies": cookies, "origins": origins},
            service_workers="block",
            accept_downloads=False,
            viewport={"width": 1365, "height": 900},
        )
        session.research_context = context
        try:
            if urlsplit(session.origin).hostname in {"127.0.0.1", "localhost"}:
                # A locally fulfilled document has no network address-space
                # classification. Permit dependencies only for explicit local
                # test targets; never grant public targets access to loopback.
                await context.grant_permissions(["local-network-access"], origin=session.origin)
            await self._install_application_observer(session, context)
            page = session.research_page = await context.new_page()

            def crashed(_page):
                if session.research_page is page:
                    session.research_crashed = True

            page.on("crash", crashed)
            self._watch_budget_requests(session, context)
            await context.route("**/*", lambda route: self._route(session, route))
            await context.route_web_socket("**/*", lambda socket: socket.close())
            await self._research_bootstrap(session, session.origin + "/")
            await page.evaluate(
                """values => { for(const [key,value] of Object.entries(values))
                  sessionStorage.setItem(key,value); }""",
                storage,
            )
            session.research_source_hash = source_hash
            session.armed = True
        except BaseException:
            await self._close_research(session)
            raise

    async def _research_bootstrap(self, session, url):
        session.research_bootstrap = url
        try:
            if urlsplit(session.origin).hostname in {"127.0.0.1", "localhost"}:
                await session.research_context.grant_permissions(
                    ["local-network-access"], origin=target_origin(public_url(url))
                )
            await session.research_page.goto(url, wait_until="domcontentloaded", timeout=15000)
        finally:
            session.research_bootstrap = None

    async def _native_fetch(self, session, url, method, body, headers, capture_bytes):
        # Playwright evaluate has no per-call timeout. Bound driver failures too,
        # without replaying a request that might already have reached the target.
        capture_bytes = self.budgets.capture_limit(session.origin, capture_bytes)
        try:
            async with asyncio.timeout(30):
                return await self._native_fetch_once(
                    session, url, method, body, headers, capture_bytes
                )
        except Exception:
            if session.budget_error is not None:
                raise session.budget_error from None
            raise

    async def _native_fetch_once(self, session, url, method, body, headers, capture_bytes):
        page = session.research_page
        origin = target_origin(public_url(url))
        asset_read = origin in session.asset_origins and (
            origin not in session.application_origins
            or urlsplit(url).path.lower().endswith((".js", ".mjs", ".css", ".map"))
        )
        bootstrap = url if origin == session.origin or asset_read else session.origin + "/"
        await self._research_bootstrap(session, bootstrap)
        metadata = asyncio.get_running_loop().create_future()
        tasks = set()
        cdp = None
        request_ids = set()

        def sent(event):
            request = event.get("request", {})
            if request.get("url") == url and request.get("method") == method:
                request_ids.add(event["requestId"])

        def extra(event):
            if event.get("requestId") in request_ids and not metadata.done():
                pairs = [
                    {"name": name, "value": item}
                    for name, value in event.get("headers", {}).items()
                    for item in str(value).split("\n")
                ]
                metadata.set_result((event["statusCode"], pairs))

        try:
            cdp = await session.research_context.new_cdp_session(page)
            cdp.on("Network.requestWillBeSent", sent)
            cdp.on("Network.responseReceivedExtraInfo", extra)
            await cdp.send("Network.enable")
        except BrowserError:
            if cdp is not None:
                with suppress(BrowserError):
                    await cdp.detach()
            cdp = None

        async def collect(response):
            if response.url == url and response.request.method == method:
                pairs = await response.headers_array()
                if not metadata.done():
                    metadata.set_result((response.status, pairs))

        def observed(response):
            task = asyncio.create_task(collect(response))
            tasks.add(task)

            def finished(done):
                tasks.discard(done)
                if not done.cancelled():
                    done.exception()  # Metadata loss cannot discard a captured response.

            task.add_done_callback(finished)

        page.on("response", observed)
        session.native_request = {
            "url": url,
            "method": method,
            "body": body,
            "capture_bytes": capture_bytes,
        }
        started = perf_counter()
        try:
            value = await page.evaluate(
                r"""async ({url,method,body,headers,limit}) => {
              const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);
              window.__harnessObserve=false;
              try {
                const response=await fetch(url,{method,body:body ?? undefined,headers,
                  credentials:'include',redirect:'manual',signal:controller.signal});
                const reader=response.body?.getReader(),chunks=[];let size=0,truncated=false;
                if(reader) while(true) {
                  const {done,value}=await reader.read();if(done)break;
                  const take=value.slice(0,Math.max(0,limit+1-size));chunks.push(take);
                  size+=take.length;
                  if(size>limit) {truncated=true;await reader.cancel();break;}
                }
                const data=new Uint8Array(Math.min(size,limit));let offset=0;
                for(const chunk of chunks){const take=chunk.slice(0,data.length-offset);
                  data.set(take,offset);offset+=take.length;}
                let encoded='';for(let i=0;i<data.length;i+=32768)
                  encoded+=String.fromCharCode(...data.subarray(i,i+32768));
                return {status:response.status,headers:[...response.headers.entries()],
                  body:btoa(encoded),truncated,
                  opaque:response.type==='opaqueredirect'};
              } finally {clearTimeout(timer);}
            }""",
                {
                    "url": url,
                    "method": method,
                    "body": body,
                    "headers": headers,
                    "limit": capture_bytes,
                },
            )
            headers_complete = True
            try:
                async with asyncio.timeout(2):
                    status, pairs = await asyncio.shield(metadata)
            except TimeoutError:
                # Preserve available body/page metadata if the driver loses
                # header events. Mark the evidence gap; never repeat the fetch.
                headers_complete = False
                status = value["status"]
                pairs = [{"name": name, "value": item} for name, item in value["headers"]]
            captured_headers = httpx.Headers([(row["name"], row["value"]) for row in pairs])
            content_type = captured_headers.get("content-type", "")
            encoding = "utf-8"
            if "charset=" in content_type:
                encoding = content_type.split("charset=", 1)[1].split(";", 1)[0].strip(' "')
            for observation in reversed(session.network):
                if observation["method"] == method and not observation.get("blocked"):
                    observation["status"] = status
                    break
            return CapturedResponse(
                status,
                captured_headers,
                base64.b64decode(value["body"]),
                value["truncated"],
                False,
                encoding,
                (perf_counter() - started) * 1000,
                body_unavailable=value["opaque"],
                headers_complete=headers_complete,
            )
        finally:
            session.native_request = None
            page.remove_listener("response", observed)
            if cdp is not None:
                with suppress(BrowserError, TimeoutError):
                    async with asyncio.timeout(2):
                        await cdp.detach()
            pending = list(tasks)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
