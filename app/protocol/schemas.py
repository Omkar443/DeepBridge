import asyncio
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from app.protocol.jsonutil import strict_loads


class FunctionCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=128, pattern=r"^[\w.:-]+$")
    arguments: str

    @field_validator("arguments")
    @classmethod
    def json_arguments(cls, value):
        if not isinstance(strict_loads(value), dict):
            raise ValueError("Function arguments must be a JSON object")
        return value


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=128)
    type: Literal["function"] = "function"
    function: FunctionCall


class FunctionDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=128, pattern=r"^[\w.:-]+$")
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    strict: bool | None = None

    @field_validator("parameters")
    @classmethod
    def safe_schema(cls, value):
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError

        def references(node):
            if isinstance(node, dict):
                for key, item in node.items():
                    if key in {"$ref", "$dynamicRef"} and (
                        not isinstance(item, str) or not item.startswith("#")
                    ):
                        raise ValueError("Only in-document JSON schema references are supported")
                    references(item)
            elif isinstance(node, list):
                for item in node:
                    references(item)

        references(value)
        try:
            Draft202012Validator.check_schema(value)
        except SchemaError:
            raise ValueError("Invalid tool parameter JSON schema") from None
        return value


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["function"] = "function"
    function: FunctionDefinition


class NamedToolChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["function"]
    function: dict[Literal["name"], str]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[ToolCall] | None = Field(None, max_length=16)
    tool_call_id: str | None = Field(None, min_length=1, max_length=128)
    name: str | None = Field(None, min_length=1, max_length=128)

    @field_validator("content", mode="before")
    @classmethod
    def text_parts(cls, value):
        if isinstance(value, list):
            if not value or any(
                not isinstance(part, dict)
                or set(part) != {"type", "text"}
                or part.get("type") != "text"
                or not isinstance(part.get("text"), str)
                for part in value
            ):
                raise ValueError("Only text content is supported")
            return "\n".join(part["text"] for part in value)
        return value

    @model_validator(mode="after")
    def validate_role(self):
        if self.reasoning_content is not None and self.role != "assistant":
            raise ValueError("Only assistant messages can contain reasoning_content")
        if self.tool_calls and self.role != "assistant":
            raise ValueError("Only assistant messages can contain tool calls")
        if self.role == "tool" and not self.tool_call_id:
            raise ValueError("Tool results require tool_call_id")
        if self.role != "tool" and self.tool_call_id:
            raise ValueError("tool_call_id belongs to tool results")
        if (
            not self.content
            and not (self.role == "assistant" and self.tool_calls)
            and not (self.role == "tool" and isinstance(self.content, str))
        ):
            raise ValueError("Message content cannot be empty")
        return self


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    _harness_response: dict | None = PrivateAttr(default=None)
    _cancel_event: asyncio.Event | None = PrivateAttr(default=None)
    _serialized_prompt: str | None = PrivateAttr(default=None)
    _website_search: bool = PrivateAttr(default=False)
    _website_sources: list[dict] = PrivateAttr(default_factory=list)
    _website_ui: dict = PrivateAttr(default_factory=dict)
    _hybrid_session: str | None = PrivateAttr(default=None)
    _hybrid_epoch: str = PrivateAttr(default="0")
    model: Literal["deepseek-ui", "deepseek-ui-harness"] = "deepseek-ui"
    messages: list[Message] = Field(min_length=1, max_length=1000)
    stream: bool = False
    conversation_id: str | None = Field(
        None, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.:-]+$"
    )
    n: Literal[1] = 1
    tools: list[ToolDefinition] | None = Field(None, max_length=128)
    tool_choice: Literal["auto", "none", "required"] | NamedToolChoice | None = None
    parallel_tool_calls: bool | None = None
    max_tokens: int | None = Field(None, ge=1, le=32768)
    max_completion_tokens: int | None = Field(None, ge=1, le=32768)
    # UI has no supported parameter controls. Unknown fields fail rather than being ignored.

    @model_validator(mode="after")
    def last_is_user(self) -> "ChatRequest":
        if self.model == "deepseek-ui":
            if any(
                name in self.model_fields_set
                for name in (
                    "tools",
                    "tool_choice",
                    "parallel_tool_calls",
                    "max_tokens",
                    "max_completion_tokens",
                )
            ):
                raise ValueError("Harness fields require model deepseek-ui-harness")
            if any(
                m.role not in {"system", "user", "assistant"} or m.tool_calls or m.tool_call_id
                for m in self.messages
            ):
                raise ValueError("Text model supports system, user and assistant messages only")
            if self.messages[-1].role != "user":
                raise ValueError("The last message must have role user")
            return self
        if self.messages[-1].role not in {"user", "tool"}:
            raise ValueError("Harness requests must end with user or tool results")
        if self.max_tokens is not None and self.max_completion_tokens is not None:
            raise ValueError("Specify one output limit")
        names = [tool.function.name for tool in self.tools or []]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate function names")
        if self.tool_choice == "required" and not names:
            raise ValueError("Required tool choice needs tools")
        if isinstance(self.tool_choice, NamedToolChoice):
            if (
                set(self.tool_choice.function) != {"name"}
                or self.tool_choice.function["name"] not in names
            ):
                raise ValueError("Named tool choice must select an available function")
        pending: set[str] = set()
        for message in self.messages:
            if message.role == "tool":
                if message.tool_call_id not in pending:
                    raise ValueError("Unmatched or duplicate tool result")
                pending.remove(message.tool_call_id)
            else:
                if pending:
                    raise ValueError("Missing tool results before next message")
                ids = [call.id for call in message.tool_calls or []]
                if len(ids) != len(set(ids)):
                    raise ValueError("Duplicate tool call IDs")
                pending.update(ids)
        if pending:
            raise ValueError("Missing tool results")
        return self
