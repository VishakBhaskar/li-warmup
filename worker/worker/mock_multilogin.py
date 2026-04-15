"""Mock Multilogin client for MOCK_MODE testing.

Same API surface as MultiloginClient but no real HTTP calls.
"""
import asyncio
import logging
import random

logger = logging.getLogger(__name__)


class MockMultiloginClient:
    """Simulates MultiloginClient without any network calls."""

    def __init__(self, email: str = "", password: str = "") -> None:
        self._email = email
        self._token = "mock-token-abc123"

    async def signin(self) -> str:
        logger.info("[MOCK] Multilogin signin → success")
        await asyncio.sleep(0.1)
        return self._token

    async def list_profiles(self, folder_id: str | None = None) -> list[dict]:
        await asyncio.sleep(0.1)
        return [
            {"uuid": "mock-profile-1", "name": "Mock Profile 1"},
            {"uuid": "mock-profile-2", "name": "Mock Profile 2"},
        ]

    async def start_profile(self, folder_id: str, profile_id: str) -> int:
        port = random.randint(10000, 60000)
        logger.info(
            "[MOCK] Starting profile %s → port %d (2s delay)",
            profile_id[:8], port,
        )
        await asyncio.sleep(2.0)
        return port

    async def stop_profile(self, profile_id: str) -> None:
        logger.info("[MOCK] Stopping profile %s (1s delay)", profile_id[:8])
        await asyncio.sleep(1.0)

    async def is_profile_running(self, port: int) -> bool:
        return True
