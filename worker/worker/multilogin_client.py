"""Multilogin X API client for browser profile management."""
import hashlib
import logging
import time
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)

MLX_API = "https://api.multilogin.com"
MLX_LAUNCHER = "https://launcher.mlx.yt:45001/api/v2"
MLX_LAUNCHER_V1 = "https://launcher.mlx.yt:45001/api/v1"

# Token validity window (30 min) — refresh after 25 min
TOKEN_REFRESH_SECS = 25 * 60


class MultiloginError(Exception):
    """Raised when a Multilogin API call fails."""


class MultiloginClient:
    """Async client for the Multilogin X cloud + local launcher APIs."""

    def __init__(self, email: str, password: str) -> None:
        self._email = email
        self._password = password
        self._token: str | None = None
        self._token_time: float = 0.0

    # ── Authentication ────────────────────────────────────────────

    async def signin(self) -> str:
        """Sign in and return the bearer token."""
        md5_pw = hashlib.md5(self._password.encode()).hexdigest()
        payload = {"email": self._email, "password": md5_pw}

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{MLX_API}/user/signin", json=payload
            ) as resp:
                body = await resp.json()
                if resp.status != 200:
                    detail = body.get("message", body)
                    raise MultiloginError(f"Signin failed ({resp.status}): {detail}")

                token = body.get("data", {}).get("token")
                if not token:
                    raise MultiloginError(f"No token in signin response: {body}")

                self._token = token
                self._token_time = time.monotonic()
                logger.info("Multilogin signin successful")
                return token

    async def _ensure_token(self) -> str:
        """Return a valid token, refreshing if needed."""
        if (
            self._token is None
            or (time.monotonic() - self._token_time) > TOKEN_REFRESH_SECS
        ):
            await self.signin()
        return self._token  # type: ignore[return-value]

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    # ── Profile operations ────────────────────────────────────────

    async def list_profiles(self, folder_id: str | None = None) -> list[dict[str, Any]]:
        """List browser profiles."""
        token = await self._ensure_token()
        payload: dict[str, Any] = {
            "is_removed": False,
            "limit": 100,
            "offset": 0,
            "search_text": "",
        }
        if folder_id:
            payload["storage_type"] = "local"
            payload["folder_id"] = folder_id

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{MLX_API}/profile/search",
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            ) as resp:
                body = await resp.json()
                if resp.status != 200:
                    raise MultiloginError(f"list_profiles failed: {body}")
                return body.get("data", {}).get("profiles", [])

    async def start_profile(self, folder_id: str, profile_id: str) -> int:
        """Start a Multilogin profile and return the CDP port.

        Uses the launcher v2 API on localhost:45001.
        """
        token = await self._ensure_token()
        url = (
            f"{MLX_LAUNCHER}/profile/f/{folder_id}/p/{profile_id}"
            f"/start?automation_type=playwright&headless_mode=false"
        )

        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(connector=connector) as session:
            async with session.get(
                url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=aiohttp.ClientTimeout(total=120),
            ) as resp:
                body = await resp.json()
                if resp.status != 200:
                    msg = body.get("status", {}).get("message", str(body))
                    raise MultiloginError(
                        f"start_profile failed ({resp.status}): {msg}"
                    )

                port_str = body.get("data", {}).get("port")
                if not port_str:
                    raise MultiloginError(f"No port in start response: {body}")

                port = int(port_str)
                logger.info(
                    "Profile %s started on port %d", profile_id[:8], port
                )
                return port

    async def stop_profile(self, profile_id: str) -> None:
        """Stop a running Multilogin profile."""
        token = await self._ensure_token()
        url = f"{MLX_LAUNCHER_V1}/profile/stop/p/{profile_id}"

        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(connector=connector) as session:
            try:
                async with session.get(
                    url,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    if resp.status == 200:
                        logger.info("Profile %s stopped", profile_id[:8])
                    else:
                        body = await resp.text()
                        logger.warning(
                            "stop_profile %s returned %d: %s",
                            profile_id[:8], resp.status, body,
                        )
            except Exception as exc:
                logger.warning("Error stopping profile %s: %s", profile_id[:8], exc)

    async def is_profile_running(self, port: int) -> bool:
        """Check if a browser profile is accessible on the given CDP port."""
        url = f"http://127.0.0.1:{port}/json/version"
        connector = aiohttp.TCPConnector()
        async with aiohttp.ClientSession(connector=connector) as session:
            try:
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=2)
                ) as resp:
                    return resp.status == 200
            except Exception:
                return False
