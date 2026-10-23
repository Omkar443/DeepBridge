"""Real browser startup + health/readiness diagnostic; submits no prompt."""

import asyncio
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import create_app


async def main() -> None:
    settings = Settings(
        _env_file=None, browser_profile_dir=Path(".data/startup-check-profile"), local_api_key=""
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://local"
        ) as client:
            health = await client.get("/health")
            readiness = await client.get("/ready")
            print(
                json.dumps(
                    {
                        "health_status": health.status_code,
                        "ready_status": readiness.status_code,
                        "readiness": readiness.json(),
                    }
                )
            )
            assert health.status_code == 200


if __name__ == "__main__":
    asyncio.run(main())
