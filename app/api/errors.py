from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.errors import GatewayError
from app.protocol.schemas import ChatRequest


def install_errors(app: FastAPI) -> None:
    @app.exception_handler(GatewayError)
    async def gateway_error(request: Request, exc: GatewayError):
        return JSONResponse(
            exc.payload(),
            status_code=exc.status,
            headers={"Retry-After": str(exc.retry_after)} if hasattr(exc, "retry_after") else None,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Pydantic's default error includes input values: never echo credentials/prompts.
        # Only public field names may be reflected; an unknown key can itself be a secret.
        locations = sorted(
            {
                str(error["loc"][1])
                if len(error["loc"]) > 1 and error["loc"][1] in ChatRequest.model_fields
                else "<unknown>"
                for error in exc.errors()
            }
        )[:10]
        error = GatewayError(
            "invalid_request_error",
            "Invalid or unsupported request fields: " + ", ".join(locations),
            400,
        )
        return JSONResponse(error.payload(), status_code=400)

    @app.exception_handler(RecursionError)
    async def recursion_error(request: Request, exc: RecursionError):
        return JSONResponse(
            GatewayError(
                "invalid_request_error", "Request nesting exceeds supported limits.", 400
            ).payload(),
            status_code=400,
        )
