import os
import sys

from openai import OpenAI

client = OpenAI(
    base_url=os.getenv("GATEWAY_URL", "http://127.0.0.1:8000/v1"),
    api_key=os.getenv("LOCAL_API_KEY", "local"),
    max_retries=0,
    timeout=930,
)
with client.chat.completions.create(
    model="deepseek-ui",
    messages=[{"role": "user", "content": "Write a Python HTTP server"}],
    stream=True,
) as stream:
    for chunk in stream:
        delta = chunk.choices[0].delta
        reasoning = getattr(delta, "reasoning_content", None)
        if reasoning:
            print(reasoning, end="", file=sys.stderr, flush=True)
        if delta.content:
            print(delta.content, end="", flush=True)
print()
