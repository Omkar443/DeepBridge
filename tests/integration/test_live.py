import asyncio
import os
from time import perf_counter
from uuid import uuid4

import pytest
from openai import AsyncOpenAI

pytestmark = pytest.mark.integration


async def test_authenticated_gateway():
    if os.environ.get("RUN_DEEPSEEK_INTEGRATION") != "1":
        pytest.skip(
            "Set RUN_DEEPSEEK_INTEGRATION=1; requires manually authenticated running gateway"
        )
    async with AsyncOpenAI(
        base_url=os.getenv("GATEWAY_URL", "http://127.0.0.1:8000/v1"),
        api_key=os.getenv("LOCAL_API_KEY", "local"),
        max_retries=0,
        timeout=240,
    ) as client:

        async def ask(name):
            return await client.chat.completions.create(
                model="deepseek-ui",
                messages=[{"role": "user", "content": "Reply only with PONG"}],
                extra_body={"conversation_id": name},
            )

        response = await ask("live-nonstream")
        assert (response.choices[0].message.content or "").strip() == "PONG"
        stream = await client.chat.completions.create(
            model="deepseek-ui",
            messages=[{"role": "user", "content": "Reply only with PONG"}],
            stream=True,
        )
        assert (
            "".join([chunk.choices[0].delta.content or "" async for chunk in stream]).strip()
            == "PONG"
        )
        results = await asyncio.gather(ask("live-coder"), ask("live-reviewer"))
        assert all((r.choices[0].message.content or "").strip() == "PONG" for r in results)


async def test_live_continuation_and_incremental_stream():
    if os.environ.get("RUN_DEEPSEEK_INTEGRATION") != "1":
        pytest.skip("Requires explicitly enabled authenticated gateway")
    async with AsyncOpenAI(
        base_url=os.getenv("GATEWAY_URL", "http://127.0.0.1:8000/v1"),
        api_key=os.getenv("LOCAL_API_KEY", "local"),
        max_retries=0,
        timeout=240,
    ) as client:
        conversation = "live-memory-" + uuid4().hex
        first = await client.chat.completions.create(
            model="deepseek-ui",
            messages=[{"role": "user", "content": "Remember the word ORCHID. Reply only OK."}],
            extra_body={"conversation_id": conversation},
        )
        assert first.choices[0].message.content.strip() == "OK"
        second = await client.chat.completions.create(
            model="deepseek-ui",
            messages=[
                {
                    "role": "user",
                    "content": "What word did I ask you to remember? Reply only that word.",
                }
            ],
            extra_body={"conversation_id": conversation},
        )
        assert second.choices[0].message.content.strip() == "ORCHID"
        stream = await client.chat.completions.create(
            model="deepseek-ui",
            stream=True,
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Write 20 numbered lines, each saying PONG and its line number. "
                        "No introduction."
                    ),
                }
            ],
        )
        pieces, first_content, completed = [], None, None
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                first_content = first_content or perf_counter()
                pieces.append(delta)
            if chunk.choices[0].finish_reason == "stop":
                completed = perf_counter()
        assert len(pieces) > 1
        assert completed is not None and completed > first_content
        assert "PONG" in "".join(pieces)
