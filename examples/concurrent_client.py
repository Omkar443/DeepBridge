import asyncio
import os

from openai import AsyncOpenAI


async def main() -> None:
    async with AsyncOpenAI(
        base_url=os.getenv("GATEWAY_URL", "http://127.0.0.1:8000/v1"),
        api_key=os.getenv("LOCAL_API_KEY", "local"),
        max_retries=0,
        timeout=240,
    ) as client:

        async def ask(agent: str) -> None:
            response = await client.chat.completions.create(
                model="deepseek-ui",
                messages=[
                    {"role": "user", "content": f"Give one useful idea for the {agent} agent."}
                ],
                extra_body={"conversation_id": agent},
            )
            print(agent, response.choices[0].message.content)

        await asyncio.gather(*(ask(agent) for agent in ["planner", "coder", "reviewer"]))


if __name__ == "__main__":
    asyncio.run(main())
