from fastapi import APIRouter

router = APIRouter()


@router.get("/v1/models")
@router.get("/models", include_in_schema=False)
async def models():
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "created": 0, "owned_by": "local"}
            for name in ["deepseek-ui", "deepseek-ui-harness"]
        ],
    }
