from __future__ import annotations

import asyncio
import json
import time
from enum import Enum

from app.core.config import settings


class LLMProvider(str, Enum):
    GEMINI = "gemini"
    GROQ = "groq"
    BEDROCK = "bedrock"


try:
    PROVIDER = LLMProvider(settings.llm_provider.strip().lower())
except ValueError as exc:
    raise RuntimeError(
        f"Unsupported LLM_PROVIDER={settings.llm_provider!r}. "
        "Use gemini, groq, or bedrock."
    ) from exc

_last_call = 0.0
_rate_lock = asyncio.Lock()


async def _rate_limit() -> None:
    """Serialize outbound LLM calls and keep a conservative request rate."""
    global _last_call

    async with _rate_lock:
        now = time.monotonic()
        wait = settings.llm_min_interval_seconds - (now - _last_call)

        if wait > 0:
            await asyncio.sleep(wait)

        _last_call = time.monotonic()


async def generate(
    prompt: str,
    temperature: float = 0.0,
) -> str:
    await _rate_limit()

    if PROVIDER == LLMProvider.GEMINI:
        return await _call_gemini(prompt, temperature)

    if PROVIDER == LLMProvider.GROQ:
        return await _call_groq(prompt, temperature)

    if PROVIDER == LLMProvider.BEDROCK:
        return await _call_bedrock(prompt, temperature)

    raise RuntimeError(f"Unsupported LLM provider: {PROVIDER}")


async def _call_gemini(prompt: str, temperature: float) -> str:
    import google.generativeai as genai

    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    genai.configure(api_key=api_key)

    model = genai.GenerativeModel("gemini-2.0-flash")
    response = await model.generate_content_async(
        prompt,
        generation_config=genai.GenerationConfig(
            temperature=temperature,
        ),
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    return response.text.strip()


async def _call_groq(prompt: str, temperature: float) -> str:
    from groq import AsyncGroq

    api_key = settings.groq_api_key.strip()
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")

    client = AsyncGroq(api_key=api_key)

    try:
        response = await client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a strict PostgreSQL text-to-SQL generator. "
                        "Follow the user's supplied SQL-generation rules exactly."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=temperature,
        )
    finally:
        await client.close()

    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("Groq returned an empty response.")

    return content.strip()


async def _call_bedrock(prompt: str, temperature: float) -> str:
    import boto3

    region = settings.aws_region
    model_id = settings.bedrock_model_id.strip()

    if not model_id:
        raise RuntimeError("BEDROCK_MODEL_ID is not configured.")

    client = boto3.client(
        "bedrock-runtime",
        region_name=region,
    )

    body = json.dumps(
        {
            "anthropic_version": "bedrock-2023-05-31",
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "max_tokens": 2048,
            "temperature": temperature,
        }
    )

    response = await asyncio.to_thread(
        client.invoke_model,
        modelId=model_id,
        body=body,
    )

    payload = json.loads(response["body"].read())
    content = payload.get("content", [])

    if not content or not content[0].get("text"):
        raise RuntimeError("Bedrock returned an empty response.")

    return content[0]["text"].strip()
