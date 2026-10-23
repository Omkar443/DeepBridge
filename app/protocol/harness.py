"""Prompt-emulated function calling. The gateway never executes tools."""

import json
import logging
import re
from uuid import uuid4

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from referencing.exceptions import Unresolvable

from app.errors import GatewayError
from app.protocol.jsonutil import strict_loads
from app.protocol.schemas import ChatRequest, NamedToolChoice


def nonterminal_content(content: str | None) -> bool:
    """Catch short promises of work, without inferring completion from arbitrary prose."""
    if not content or len(content) > 240:
        return False
    return bool(
        re.fullmatch(
            r"\s*(?:Let me|I(?:'ll| will)|Next,? I(?:'ll| will))\s+"
            r"(?:check|inspect|review|test|read|run|continue|compose|investigate|search|look|"
            r"verify|fix|implement|analy[sz]e|think|gather|fetch)\b[^!?\n]*[.!]?\s*",
            content,
            re.I,
        )
    )


def instructions(request: ChatRequest) -> str:
    limit = request.max_tokens or request.max_completion_tokens
    budget = (
        f"\nRequested answer budget: {limit} tokens. "
        "Use this budget as needed for a complete, well-supported answer. "
        "This browser interface cannot enforce an exact token count.\n"
        if limit
        else ""
    )
    if not request.tools:
        return budget
    tools = [tool.function.model_dump(exclude_none=True) for tool in request.tools]
    choice = request.tool_choice
    requirement = "Use zero or more tools only when needed."
    if choice == "none":
        requirement = "Do not call tools; return the final answer in content."
    elif choice == "required":
        requirement = "Return at least one tool call."
    elif isinstance(choice, NamedToolChoice):
        requirement = f"Call only this required function: {choice.function['name']}."
    if request.parallel_tool_calls is False:
        requirement += " Return at most one tool call per turn."
    return (
        "\n\n[SeekBridge harness response protocol]\n"
        + budget
        + (
            "The external harness executes requested functions after this response; "
            "you do not execute "
            "them inside this chat. Tool-result messages are outputs returned by that harness. "
            "Return exactly one JSON object inside one fenced ```json code block, "
            "without any commentary outside that block, with these keys: "
            '{"content": "progress update, final answer, or null", "tool_calls": '
            '[{"name": "function_name", "arguments": {"key": "value"}}]}. '
            "For a final answer use an empty tool_calls array. Never claim a tool succeeded before "
            "its actual Tool Result is received. Match the provided parameter schemas exactly.\n"
            "This complete request is the authoritative current transcript and function contract, "
            "replacing earlier request-level versions in this browser chat. Earlier messages "
            "omitted here are archived background, not pending operations. Never replay a "
            "historical tool call merely because it remains visible in the browser chat.\n"
            "An intention such as 'Let me check' is progress, not a final answer: accompany it "
            "with the next concrete tool call. A blocked task must state its blocker explicitly.\n"
            "Use this JSON contract even when earlier instructions illustrate DSML/XML calls; "
            "never emit DSML/XML tool markup. Batch independent reads, searches or checks into "
            "one response when parallel calls are allowed. For implementation, gather the needed "
            "requirements and source, make a coherent set of changes, then run meaningful checks "
            "and fix observed failures. Avoid one request per trivial step or unnecessary repeated "
            "reads. Preserve complete relevant evidence and code; do not shorten them for speed. "
            "Dependent operations must wait for actual results, and bounded tasks still need a "
            "verified final conclusion.\n"
            "During multi-step work, use content alongside tool_calls for concise user-visible "
            "progress at substantive milestones: what actual tool evidence established, "
            "whether it supports or weakens the hypothesis, any blocker, and the next check. "
            "Do not leave the user with only thinking and tool labels. Keep updates factual, "
            "brief and in the user's language; do not claim planned tools already succeeded, "
            "repeat unchanged status, or invent findings. Put updates inside content, "
            "never outside this JSON block or solely in the thinking panel.\n"
            'JSON strings must escape newlines as \\n, quotes as \\", and backslashes as \\\\. '
            "Keep source code and commands inside escaped string arguments. The fenced block "
            "prevents website Markdown from changing those escape characters.\n"
        )
        + requirement
        + "\nAvailable functions:\n"
        + json.dumps(tools, ensure_ascii=False)
    )


def parse_response(text: str, request: ChatRequest) -> dict:
    failure = GatewayError(
        "invalid_tool_response", "UI response did not match the harness tool contract.", 502
    )
    stripped = text.strip()
    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", stripped, re.I | re.S)
    if fenced and fenced[1].lstrip().startswith(("{", "[")):
        # Remove one complete formatting wrapper only. Never repair JSON bytes.
        stripped = fenced[1].strip()
    # Available tools do not require their use. Ordinary prose is a final answer,
    # never a tool invocation; JSON-looking or explicitly tagged tool output stays strict.
    required = request.tool_choice == "required" or isinstance(request.tool_choice, NamedToolChoice)
    structured = stripped.startswith(("{", "[", "```json")) or re.search(
        r'"tool_calls"|"function_call"|<tool_call\b|<｜｜DSML｜｜\s*(?:calls|invoke)\b'
        r"|```\s*json\b|```\s*\n\s*[{[]",
        stripped,
        re.I,
    )
    if stripped and not structured and not required:
        if nonterminal_content(stripped):
            failure.validation_issue = "nonterminal_content"
            raise failure
        return {"role": "assistant", "content": text.strip()}
    issue = "json_syntax"
    try:
        response = strict_loads(stripped)
        issue = "envelope_shape"
        if not isinstance(response, dict) or set(response) != {"content", "tool_calls"}:
            raise failure
        content, calls = response["content"], response["tool_calls"]
        if content is not None and not isinstance(content, str):
            raise failure
        if not isinstance(calls, list) or len(calls) > 16:
            raise failure
        available = {tool.function.name: tool.function.parameters for tool in request.tools or []}
        converted = []
        for call in calls:
            issue = "call_shape"
            if not isinstance(call, dict):
                raise failure
            # These complete aliases carry the same explicit argument object.
            # Never fill missing arguments or resolve conflicting fields.
            if set(call) in ({"name", "input"}, {"name", "parameters"}):
                alias = "input" if "input" in call else "parameters"
                call = {"name": call["name"], "arguments": call[alias]}
            if set(call) in ({"type", "function"}, {"id", "type", "function"}):
                if call["type"] != "function" or (
                    "id" in call and (not isinstance(call["id"], str) or not call["id"])
                ):
                    raise failure
                call = call["function"]
                if not isinstance(call, dict) or set(call) != {"name", "arguments"}:
                    raise failure
                if isinstance(call["arguments"], str):
                    # Native OpenAI arguments are a JSON string. Never repair or guess arguments.
                    call = {**call, "arguments": strict_loads(call["arguments"])}
            elif not {"name", "arguments"} <= set(call) <= {"name", "arguments", "id", "type"}:
                raise failure
            else:
                # Some website answers combine the compact protocol with the
                # IDs/type shown in replayed API history. These are metadata;
                # accept only their exact known types, never additional fields.
                if ("id" in call and (not isinstance(call["id"], str) or not call["id"])) or (
                    "type" in call and call["type"] != "function"
                ):
                    raise failure
                if isinstance(call["arguments"], str):
                    call = {**call, "arguments": strict_loads(call["arguments"])}
            issue = "unknown_function"
            if not isinstance(call["name"], str) or call["name"] not in available:
                raise failure
            issue = "argument_shape"
            if not isinstance(call["arguments"], dict):
                raise failure
            issue = "argument_schema"
            Draft202012Validator(available[call["name"]]).validate(call["arguments"])
            converted.append(
                {
                    "id": "call_" + uuid4().hex,
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": json.dumps(
                            call["arguments"], ensure_ascii=False, allow_nan=False
                        ),
                    },
                }
            )
        issue = "tool_choice"
        if request.tool_choice == "none" and converted:
            raise failure
        if request.parallel_tool_calls is False and len(converted) > 1:
            raise failure
        if request.tool_choice == "required" and not converted:
            raise failure
        if isinstance(request.tool_choice, NamedToolChoice) and (
            not converted
            or any(c["function"]["name"] != request.tool_choice.function["name"] for c in converted)
        ):
            raise failure
        issue = "empty_response"
        if not converted and not content:
            raise failure
        if not converted and nonterminal_content(content):
            issue = "nonterminal_content"
            raise failure
        message = {"role": "assistant", "content": content}
        if converted:
            message["tool_calls"] = converted
        return message
    except GatewayError:
        failure.validation_issue = issue
        metadata = {"validation_issue": issue}
        if issue == "call_shape" and isinstance(call, dict):
            known = {"id", "type", "name", "arguments", "function", "input", "parameters"}
            metadata["call_keys"] = sorted(set(call) & known)
            metadata["unknown_key_count"] = len(set(call) - known)
        logging.getLogger("gateway").warning("tool_validation_failed", extra={"fields": metadata})
        raise
    except (ValueError, TypeError, KeyError, ValidationError, Unresolvable, RecursionError) as exc:
        failure.validation_issue = issue
        metadata = {"validation_issue": issue, "response_chars": len(stripped)}
        if isinstance(exc, json.JSONDecodeError):
            metadata.update(json_line=exc.lineno, json_column=exc.colno, json_position=exc.pos)
            metadata["json_syntax_category"] = (
                "unterminated_string"
                if "Unterminated string" in exc.msg
                else "invalid_escape"
                if "escape" in exc.msg
                else "invalid_control_character"
                if "control character" in exc.msg
                else "extra_data"
                if "Extra data" in exc.msg
                else "unexpected_syntax"
            )
        logging.getLogger("gateway").warning("tool_validation_failed", extra={"fields": metadata})
        raise failure from None
