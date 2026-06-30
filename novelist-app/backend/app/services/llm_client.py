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
    """Generate and parse JSON response (handles markdown code blocks)."""
    text = await generate_text(system_prompt, user_message, model, max_tokens)
    # Try to extract JSON from markdown code blocks
    if "```json" in text:
        start = text.index("```json") + 7
        end = text.index("```", start)
        text = text[start:end].strip()
    elif "```" in text:
        start = text.index("```") + 3
        end = text.index("```", start)
        text = text[start:end].strip()
    return json.loads(text)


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
