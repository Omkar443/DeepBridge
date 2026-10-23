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

        async def ask(agent: str, prompt: str) -> str:
            result = await client.chat.completions.create(
                model="deepseek-ui",
                messages=[{"role": "user", "content": prompt}],
                extra_body={"conversation_id": agent},
            )
            answer = result.choices[0].message.content or ""
            print(f"\n{agent}:\n{answer}")
            return answer

        plan, research = await asyncio.gather(
            ask("planner", "Plan a tiny async Python HTTP health-check server."),
            ask("researcher", "List requirements for a reliable async health-check server."),
        )
        code = await ask("coder", f"Implement this plan:\n{plan}\nRequirements:\n{research}")
        await ask("reviewer", f"Review this code for bugs:\n{code}")


if __name__ == "__main__":
    asyncio.run(main())
