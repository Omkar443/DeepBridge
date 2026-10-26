"""Local contract smoke check. It cannot dispatch or execute any tool."""

import json
import logging


def check_contract():
    # Negative fixtures are expected, not operational model failures. This CLI
    # runs in a separate process; suppress only their exact warning message.
    logger = logging.getLogger("gateway")

    def expected_warning(record):
        return record.msg != "tool_validation_failed"

    logger.addFilter(expected_warning)
    try:
        return _check_contract()
    finally:
        logger.removeFilter(expected_warning)


def _check_contract():
    try:
        from app.errors import GatewayError
        from app.protocol.harness import parse_response
        from app.protocol.schemas import ChatRequest
    except ImportError:
        return {"state": "runtime_required"}
    request = ChatRequest.model_validate(
        {
            "model": "deepseek-ui-harness",
            "messages": [{"role": "user", "content": "local diagnostic"}],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": "diagnostic_echo",
                        "parameters": {
                            "type": "object",
                            "properties": {"text": {"type": "string"}},
                            "required": ["text"],
                            "additionalProperties": False,
                        },
                    },
                }
            ],
        }
    )
    valid = {
        "content": None,
        "tool_calls": [
            {
                "name": "diagnostic_echo",
                "arguments": {"text": "local"},
            }
        ],
    }
    try:
        result = parse_response(json.dumps(valid), request)
        if result["tool_calls"][0]["function"]["name"] != "diagnostic_echo":
            return {"state": "failed"}
        for invalid in (
            {"content": None, "tool_calls": [{"name": "unknown", "arguments": {}}]},
            {
                "content": None,
                "tool_calls": [{"name": "diagnostic_echo", "arguments": {"text": 7}}],
            },
            {"content": None, "tool_calls": [{"name": "diagnostic_echo"}]},
        ):
            try:
                parse_response(json.dumps(invalid), request)
            except GatewayError:
                continue
            return {"state": "failed"}
    except (GatewayError, ValueError, KeyError, TypeError):
        return {"state": "failed"}
    return {"state": "passed", "tools_executed": 0}
