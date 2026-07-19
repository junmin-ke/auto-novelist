"""Unified LLM client — supports both DashScope (Qwen) and Anthropic (Claude).

Public API (all async):
    generate_text(system, user_message, max_tokens) -> str
    generate_text_stream(system, user_message, max_tokens) -> AsyncIterator[str]
    generate_json(system, user_message, max_tokens) -> dict|list
    generate_with_tools(system, tools, messages, max_tokens) -> LLMResponse

LLMResponse is a dataclass containing:
    text: str          — accumulated text content from this turn
    tool_calls: list   — list of ToolCall(name, id, arguments) or empty
"""

import json
from dataclasses import dataclass, field
from typing import AsyncIterator

from app.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    DASHSCOPE_API_KEY,
    DASHSCOPE_BASE_URL,
    DEFAULT_MODEL,
    LLM_PROVIDER,
)


@dataclass
class ToolCall:
    name: str
    id: str
    arguments: dict


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


# ── Client factory (lazy) ──

_anthropic_client = None
_openai_client = None


def _get_anthropic_client():
    global _anthropic_client
    if _anthropic_client is None:
        from anthropic import AsyncAnthropic
        _anthropic_client = AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
    return _anthropic_client


def _get_openai_client():
    global _openai_client
    if _openai_client is None:
        from openai import AsyncOpenAI
        _openai_client = AsyncOpenAI(
            api_key=DASHSCOPE_API_KEY,
            base_url=DASHSCOPE_BASE_URL,
        )
    return _openai_client


# ── Public API ──


async def generate_text(
    system_prompt: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 8192,
) -> str:
    """Non-streaming text generation."""
    model = model or DEFAULT_MODEL

    if LLM_PROVIDER == "anthropic":
        client = _get_anthropic_client()
        response = await client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        )
        return response.content[0].text
    else:
        client = _get_openai_client()
        response = await client.chat.completions.create(
            model=model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        return response.choices[0].message.content or ""


async def generate_text_stream(
    system_prompt: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 8192,
) -> AsyncIterator[str]:
    """Streaming text generation — yields content chunks."""
    model = model or DEFAULT_MODEL

    if LLM_PROVIDER == "anthropic":
        client = _get_anthropic_client()
        async with client.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            async for text in stream.text_stream:
                yield text
    else:
        client = _get_openai_client()
        stream = await client.chat.completions.create(
            model=model,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta if chunk.choices else None
            if delta and delta.content:
                yield delta.content


async def generate_json(
    system_prompt: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 4096,
) -> dict | list:
    """Generate and parse JSON response with one repair retry."""
    text = await generate_text(system_prompt, user_message, model, max_tokens)
    try:
        return parse_json_response(text)
    except ValueError as first_error:
        repair_prompt = (
            user_message
            + "\n\n上一轮输出无法解析为 JSON。请只返回一个合法 JSON 对象或数组，"
            + "不要使用 Markdown，不要添加解释。"
        )
        repaired = await generate_text(system_prompt, repair_prompt, model, max_tokens)
        try:
            return parse_json_response(repaired)
        except ValueError as second_error:
            raise ValueError(
                f"Failed to parse LLM JSON response: {second_error}; first error: {first_error}"
            ) from second_error


def parse_json_response(text: str) -> dict | list:
    """Parse a JSON object/array from model text."""
    candidate = _extract_json_candidate(text)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON near char {exc.pos}: {exc.msg}") from exc
    if not isinstance(parsed, (dict, list)):
        raise ValueError("JSON response must be an object or array")
    return parsed


def _extract_json_candidate(text: str) -> str:
    stripped = text.strip()
    fenced = _extract_fenced_json(stripped)
    if fenced:
        stripped = fenced

    if stripped.startswith(("{", "[")):
        return _balanced_json_prefix(stripped)

    starts = [idx for idx in (stripped.find("{"), stripped.find("[")) if idx >= 0]
    if not starts:
        raise ValueError("No JSON object or array found")
    return _balanced_json_prefix(stripped[min(starts):])


def _extract_fenced_json(text: str) -> str | None:
    fence_start = text.find("```")
    if fence_start < 0:
        return None
    content_start = text.find("\n", fence_start + 3)
    if content_start < 0:
        return None
    fence_end = text.find("```", content_start + 1)
    if fence_end < 0:
        return None
    return text[content_start + 1:fence_end].strip()


def _balanced_json_prefix(text: str) -> str:
    opener = text[0]
    closer = "}" if opener == "{" else "]"
    stack = [closer]
    in_string = False
    escaped = False

    for index, char in enumerate(text[1:], start=1):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            stack.append("}")
        elif char == "[":
            stack.append("]")
        elif char in ("}", "]"):
            if not stack or char != stack[-1]:
                raise ValueError("Mismatched JSON brackets")
            stack.pop()
            if not stack:
                return text[: index + 1].strip()

    raise ValueError("Unclosed JSON object or array")


async def generate_with_tools(
    system_prompt: str,
    tools: list[dict],
    messages: list[dict],
    model: str | None = None,
    max_tokens: int = 16384,
) -> LLMResponse:
    """Send a conversation turn with tool definitions.

    Messages should be in the format:
        {"role": "user"|"assistant"|"tool", "content": str,
         "tool_calls": [...], "tool_call_id": str}

    The system_prompt is added automatically as the first message
    (or passed via system= for Anthropic).

    Returns an LLMResponse with text and/or tool_calls.
    """
    model = model or DEFAULT_MODEL

    if LLM_PROVIDER == "anthropic":
        return await _anthropic_tool_turn(
            system_prompt, tools, messages, model, max_tokens
        )
    else:
        return await _openai_tool_turn(
            system_prompt, tools, messages, model, max_tokens
        )


# ── Provider-specific implementations ──


async def _openai_tool_turn(
    system_prompt: str,
    tools: list[dict],
    messages: list[dict],
    model: str,
    max_tokens: int,
) -> LLMResponse:
    """DashScope / OpenAI-compatible tool calling turn."""
    client = _get_openai_client()

    # System prompt goes as first message
    full_messages = [{"role": "system", "content": system_prompt}]
    full_messages.extend(messages)

    # Convert tools to OpenAI format if needed (add "type": "function" wrapper)
    openai_tools = []
    for t in tools:
        if "type" in t:
            openai_tools.append(t)
        else:
            openai_tools.append({
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("parameters", t.get("input_schema", {"type": "object", "properties": {}})),
                },
            })

    response = await client.chat.completions.create(
        model=model,
        messages=full_messages,
        tools=openai_tools or None,
        max_tokens=max_tokens,
    )

    choice = response.choices[0]
    msg = choice.message

    text = msg.content or ""
    tool_calls = []
    if msg.tool_calls:
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments)
            except (json.JSONDecodeError, TypeError):
                args = {}
            tool_calls.append(ToolCall(
                name=tc.function.name,
                id=tc.id,
                arguments=args,
            ))

    return LLMResponse(text=text, tool_calls=tool_calls)


async def _anthropic_tool_turn(
    system_prompt: str,
    tools: list[dict],
    messages: list[dict],
    model: str,
    max_tokens: int,
) -> LLMResponse:
    """Anthropic tool calling turn."""
    client = _get_anthropic_client()

    # Convert tools to Anthropic format (ensure input_schema key)
    anthropic_tools = []
    for t in tools:
        if "input_schema" in t:
            anthropic_tools.append(t)
        else:
            anthropic_tools.append({
                "name": t["name"],
                "description": t.get("description", ""),
                "input_schema": t.get("parameters", t.get("input_schema", {"type": "object", "properties": {}})),
            })

    response = await client.messages.create(
        model=model,
        system=system_prompt,
        tools=anthropic_tools if anthropic_tools else None,
        messages=messages,
        max_tokens=max_tokens,
    )

    text_parts = []
    tool_calls = []
    for block in response.content:
        if block.type == "text":
            text_parts.append(block.text)
        elif block.type == "tool_use":
            tool_calls.append(ToolCall(
                name=block.name,
                id=block.id,
                arguments=dict(block.input) if block.input else {},
            ))

    return LLMResponse(text="".join(text_parts), tool_calls=tool_calls)


# ── Helper for providers that need tool result format ──


def build_tool_result_message(tool_call: ToolCall, result: dict) -> dict:
    """Build a tool result message in the correct format for the current provider."""
    if LLM_PROVIDER == "anthropic":
        return {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": tool_call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            ],
        }
    else:
        return {
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": json.dumps(result, ensure_ascii=False),
        }
