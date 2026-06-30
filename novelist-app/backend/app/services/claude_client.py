"""Claude API client for text generation with streaming support."""

import json
from typing import AsyncIterator

from anthropic import AsyncAnthropic

from app.config import ANTHROPIC_API_KEY, DEFAULT_MODEL


def get_client() -> AsyncAnthropic:
    return AsyncAnthropic(api_key=ANTHROPIC_API_KEY)


async def generate_text(
    system_prompt: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 8192,
) -> str:
    """Non-streaming text generation."""
    client = get_client()
    model = model or DEFAULT_MODEL

    response = await client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    return response.content[0].text


async def generate_text_stream(
    system_prompt: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 8192,
) -> AsyncIterator[str]:
    """Streaming text generation — yields content chunks."""
    client = get_client()
    model = model or DEFAULT_MODEL

    async with client.messages.stream(
        model=model,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    ) as stream:
        async for text in stream.text_stream:
            yield text


async def generate_json(
    system_prompt: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 4096,
) -> dict | list:
    """Generate and parse JSON response."""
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
