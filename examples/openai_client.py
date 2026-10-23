import os

from openai import OpenAI

client = OpenAI(
    base_url=os.getenv("GATEWAY_URL", "http://127.0.0.1:8000/v1"),
    api_key=os.getenv("LOCAL_API_KEY", "local"),
    max_retries=0,
    timeout=240,
)
response = client.chat.completions.create(
    model="deepseek-ui", messages=[{"role": "user", "content": "Explain TCP sockets"}]
)
print(response.choices[0].message.content)
