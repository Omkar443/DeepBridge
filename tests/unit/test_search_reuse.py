import asyncio

import pytest

from app.conversations.hybrid import HybridConversations
from app.protocol.schemas import ChatRequest, Message
from tests.unit.test_hybrid import run, setup
from tests.unit.test_hybrid_browser import browser_service  # noqa: F401


def query(text, session="search-agent"):
    job = ChatRequest(messages=[Message(role="user", content=text)])
    job._website_search = True
    job._hybrid_session = session
    job._hybrid_epoch = "search-v1"
    return job


async def test_search_reuses_chat_with_only_current_query_and_isolates_sessions():
    service, worker = setup(hybrid_chat_reuse_until_failure=True)

    async def toggle(value):
        assert value

    async def sources():
        return [{"url": "https://example.org/current", "title": "Current"}]

    worker.adapter.configure_search = toggle
    worker.adapter.search_sources = sources
    worker.outputs = ["Answer one", "Answer two", "Other session", "Return to first"]
    first = query("Exact first query")
    await run(service, first)
    url = worker.page.url
    await run(service, query("Exact second query"))
    assert worker.page.url == url
    assert worker.prepared[-1][1] is True
    assert worker.prompts[-1] == "[User]\nExact second query"
    assert "first query" not in worker.prompts[-1]
    assert len(service.hybrid.data["search-agent"].history) == 2
    await run(service, query("Other query", "other-search"))
    assert worker.page.url != url
    await run(service, query("Continue first"))
    assert worker.page.url == url
    assert worker.prompts[-1] == "[User]\nContinue first"


async def test_search_locator_survives_restart_without_replaying_queries(tmp_path):
    service, worker = setup(hybrid_chat_reuse_until_failure=True)
    checkpoint = tmp_path / "continuity.json"
    service.hybrid = HybridConversations(service.settings, checkpoint)

    async def noop(*args):
        return []

    worker.adapter.configure_search = noop
    worker.adapter.search_sources = noop
    worker.outputs = ["First answer", "Second answer"]
    await run(service, query("original query"))
    url = worker.page.url
    service.hybrid = HybridConversations(service.settings, checkpoint)
    worker.adapter.verify_checkpoint = lambda *_: noop()

    async def verified(*_):
        return "matched"

    worker.adapter.verify_checkpoint = verified
    worker.adapter.restored_checkpoint = lambda: None
    await run(service, query("only this query is new"))
    assert worker.page.url == url
    assert worker.prompts[-1] == "[User]\nonly this query is new"


@pytest.mark.browser
async def test_native_search_continuation_captures_only_current_sources(browser_service):  # noqa: F811
    service, worker, page = browser_service
    service.settings.hybrid_chat_reuse_until_failure = True
    service.settings.first_content_timeout_seconds = 3
    service.settings.generation_timeout_seconds = 10
    service.settings.network_response_grace_seconds = 1
    await page.evaluate("""() => {window.send = () => {
      sends++;
      const input=document.querySelector('textarea');
      const question=input.value; input.value='';
      const user=document.createElement('div');user.className='ds-message';user.dataset.role='user';
      user.textContent=question;
      const answer=document.createElement('div');answer.className='ds-message';
      answer.dataset.role='assistant';
      document.querySelector('#stop').style.display='block';
      document.querySelector('#send').disabled=true;
      document.querySelector('#messages').append(user,answer);
      setTimeout(()=> {answer.textContent='Answer '+sends;
      const source=document.createElement('a');source.setAttribute('data-citation','');
      source.href='https://source.example/'+sends;source.textContent='Native source '+sends;
      answer.append(source);document.querySelector('#stop').style.display='none';
      document.querySelector('#send').disabled=false;},80);
    };} """)

    async def toggle(_value):
        pass

    worker.adapter.configure_search = toggle
    first = query("First search")
    await asyncio.wait_for(run(service, first), 20)
    url = page.url
    second = query("Second search")
    await asyncio.wait_for(run(service, second), 20)
    assert page.url == url
    assert await page.evaluate("chats") == 1
    assert await page.evaluate("sends") == 2
    assert second._website_sources == [
        {"url": "https://source.example/2", "title": "Native source 2"}
    ]
    assert "First search" not in await page.locator('[data-role="user"]').last.inner_text()
    assert "tool_calls" not in await page.locator('[data-role="user"]').last.inner_text()


async def test_search_session_header_has_distinct_namespace_and_validation(monkeypatch):
    import hashlib

    import httpx

    import app.api.search as module
    from app.config import Settings
    from app.main import create_app
    from tests.fakes import fake_lifespan

    seen = []

    async def complete(job, request):
        seen.append(job._hybrid_session)
        job._website_sources = [{"url": "https://example.org/native", "title": "Native"}]
        return {"choices": [{"message": {"content": "Answer"}}]}

    monkeypatch.setattr(module, "chat", complete)
    settings = Settings(_env_file=None)
    app = create_app(settings, fake_lifespan(settings))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            for session in ("agent-a", "agent-a", "agent-b"):
                response = await client.post(
                    "/internal/web-search",
                    json={"query": "current query"},
                    headers={"x-deepbridge-session": session},
                )
                assert response.status_code == 200
            assert seen[0] == seen[1] != seen[2]
            assert seen[0] != hashlib.sha256(b"agent-a").hexdigest()
            response = await client.post(
                "/internal/web-search",
                json={"query": "invalid"},
                headers={"x-deepbridge-session": "not a session"},
            )
            assert response.status_code == 400
            assert len(seen) == 3
