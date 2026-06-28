"""Ollama LLM client with streaming support."""

import json
from typing import AsyncIterator

import aiohttp

OLLAMA_BASE = "http://localhost:11434"
DEFAULT_MODEL = "qwen2.5:14b-instruct-q8_0"
# Lighter alternative (faster, lower Japanese quality):
# DEFAULT_MODEL = "qwen2.5:7b"


async def chat_stream(
    system_prompt: str,
    messages: list[dict],
    model: str = DEFAULT_MODEL,
    json_mode: bool = False,
) -> AsyncIterator[str]:
    """Stream tokens from Ollama chat API."""
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}] + messages,
        "stream": True,
        "options": {
            "temperature": 0.85,
            "top_p": 0.9,
            "repeat_penalty": 1.1,
            "num_predict": 150,   # cap output; scammer replies are short (2-3 sentences)
        },
    }
    if json_mode:
        payload["format"] = "json"
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{OLLAMA_BASE}/api/chat",
            json=payload,
            timeout=aiohttp.ClientTimeout(total=120),
        ) as resp:
            resp.raise_for_status()
            async for line in resp.content:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                token = data.get("message", {}).get("content", "")
                if token:
                    yield token
                if data.get("done"):
                    break


async def chat(
    system_prompt: str,
    messages: list[dict],
    model: str = DEFAULT_MODEL,
    json_mode: bool = False,
) -> str:
    """Get a complete response from Ollama (non-streaming)."""
    tokens = []
    async for token in chat_stream(system_prompt, messages, model, json_mode=json_mode):
        tokens.append(token)
    return "".join(tokens)


async def health_check() -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{OLLAMA_BASE}/api/tags",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as resp:
                return resp.status == 200
    except Exception:
        return False


async def list_models() -> list[str]:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{OLLAMA_BASE}/api/tags") as resp:
                data = await resp.json()
                return [m["name"] for m in data.get("models", [])]
    except Exception:
        return []
