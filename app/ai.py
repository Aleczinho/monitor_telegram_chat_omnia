"""Optional AI Analysis (roadmap Task 06)."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from app.config import Settings


class AIClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider = settings.ai_provider
        self.model = settings.ai_model or "claude-3-5-sonnet-20241022"
        self._api_key = settings.ai_api_key

    async def analyze_pull_request(self, title: str, body: str) -> str | None:
        if self.provider == "none" or not self._api_key:
            return None
        # Minimal stub logic
        return f"AI summary of {title}"

    async def close(self) -> None:
        pass
