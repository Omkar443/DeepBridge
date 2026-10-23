"""Manual login is a human-owned wait, independent of the model/browser request deadline."""

import asyncio
from uuid import uuid4

from app.errors import GatewayError
from app.target_policy import scoped_url


class TargetLogin:
    def login_status(self, sid):
        session = self.session(sid)
        return {
            "session_id": sid,
            "origin": session.origin,
            "login_id": session.login_id,
            "state": session.login_state,
            "manual_login": session.manual,
            "authentication_verified": False,
            "message": "Ready means the human finished login; verify access with scoped evidence.",
        }

    async def begin_login(self, sid, path="/"):
        session = self.session(sid)
        try:
            return await self._begin_login(sid, path)
        except BaseException:
            # A preparation timeout/cancellation must not leave a phantom
            # pending login whose human dialog was never created.
            if session.login_state == "pending" and session.login_task is None:
                session.login_state = "unavailable"
                session.login_event.set()
            raise

    async def _begin_login(self, sid, path="/"):
        session = self.session(sid)
        url = scoped_url(session.origin, path)
        async with self._action_lock(session):
            if session.login_state == "pending":
                return self.login_status(sid)
            if session.page.is_closed():
                raise GatewayError(
                    "browser_unavailable", "Use open to reopen the target profile.", 503
                )
            # Remove active testing scripts BEFORE enabling unrestricted human SSO.
            await session.page.goto("about:blank")
            for extra in session.context.pages:
                if extra != session.page:
                    await extra.close()
            for proposal in session.proposals.values():
                proposal["task"].cancel()
            session.proposals.clear()
            session.auth_headers.clear()
            session.manual, session.armed, session.require_resume = True, False, True
            session.login_id, session.login_state = uuid4().hex, "pending"
            session.login_task = None
            session.login_event = asyncio.Event()
            try:
                await session.page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await session.page.bring_to_front()
            except Exception:
                pass  # Keep the manual browser and explicit Resume fallback available.
            login_id = session.login_id

            async def review():
                try:
                    async with asyncio.timeout(self.login_timeout):
                        ready = await self.login_reviewer({"target": session.origin})
                    state = "ready" if ready else "cancelled"
                except TimeoutError:
                    state = "expired"
                except asyncio.CancelledError:
                    return
                except Exception:
                    state = "unavailable"
                async with session.lock:
                    if self.sessions.get(sid) is session and session.login_id == login_id:
                        session.login_state = state
                        if state == "ready":
                            session.manual = False
                        session.login_event.set()

            session.login_task = asyncio.create_task(review())
            self.tasks.add(session.login_task)
            session.login_task.add_done_callback(self.tasks.discard)
        return self.login_status(sid)

    async def wait_login(self, sid, login_id, wait_seconds=20):
        session = self.session(sid)
        if login_id != session.login_id:
            raise GatewayError(
                "login_changed", "The login request changed; read status again.", 409
            )
        if session.login_state == "pending":
            try:
                await asyncio.wait_for(asyncio.shield(session.login_event.wait()), wait_seconds)
            except TimeoutError:
                pass
        return self.login_status(sid)

    async def resume_login(self, sid, login_id):
        """The plugin invokes this only for an explicit HUMAN login-complete message."""
        session = self.session(sid)
        async with self._action_lock(session):
            if not login_id or login_id != session.login_id:
                raise GatewayError(
                    "login_changed", "Read the current login state before resuming.", 409
                )
            if session.page.is_closed():
                raise GatewayError("browser_unavailable", "Reopen the target profile first.", 503)
            if session.login_task and not session.login_task.done():
                session.login_task.cancel()
            session.login_state, session.manual = "ready", False
            session.login_event.set()
        return self.login_status(sid)
