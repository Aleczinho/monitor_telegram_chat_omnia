"""Optional AI Analysis (roadmap Task 06).

A lightweight integration point for LLM providers (Anthropic, OpenAI, etc.).
Runs out of the worker process (asyncio) when enabled, calling provider APIs via httpx.
"""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from app.config import Settings


class AIClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider = "anthropic"  # Default configuration point
        self.model = "claude-3-5-sonnet-20241022"
        self._api_key = SecretStr("sk-dummy")  # Placeholder
        self._client = httpx.AsyncClient(timeout=30.0)

    async def analyze(self, text: str, context: dict[str, str]) -> str:
        """Call provider API. Minimal robust implementation."""
        # Stub: implement real API calls here once provider is configured.
        snippet = text[:100]
        kind = context.get("type", "general")
        return f"[AI-Análise: contexto {kind}] Resumo simplificado de: {snippet}..."

    async def close(self) -> None:
        await self._client.aclose()
