from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.setting import Setting

WORKER_SECRET_TOKEN_KEY = "worker_secret_token"
SESSION_TIMEOUT_KEY = "session_timeout"
GLOBAL_CIRCUIT_BREAKER_KEY = "global_circuit_breaker"
SENSITIVE_SETTING_KEYS = {
    "multilogin_password",
    "resend_api_key",
    WORKER_SECRET_TOKEN_KEY,
}


def _fernet() -> Fernet:
    digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def is_sensitive_setting(key: str) -> bool:
    return key in SENSITIVE_SETTING_KEYS


def _wrap_sensitive_value(value: str) -> dict[str, Any]:
    token = _fernet().encrypt(value.encode()).decode()
    return {
        "encrypted": True,
        "ciphertext": token,
        "updated_at": datetime.utcnow().isoformat(),
    }


def _unwrap_sensitive_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    if value.get("encrypted") is not True:
        return value.get("value", value)

    ciphertext = value.get("ciphertext")
    if not isinstance(ciphertext, str) or not ciphertext:
        return ""

    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def serialize_setting_for_storage(key: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not is_sensitive_setting(key):
        return payload

    raw = payload.get("value", "")
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raw = json.dumps(raw)
    return _wrap_sensitive_value(raw)


def serialize_setting_for_response(key: str, stored_value: Any) -> dict[str, Any]:
    if not isinstance(stored_value, dict):
        return {"value": stored_value}

    if key not in SENSITIVE_SETTING_KEYS:
        return stored_value

    decrypted = _unwrap_sensitive_value(stored_value)
    if not decrypted:
        return {"value": ""}
    if len(decrypted) <= 8:
        return {"value": "***"}
    return {"value": decrypted[:4] + "***" + decrypted[-4:]}


async def get_setting_value(
    db: AsyncSession,
    key: str,
    default: Any = None,
) -> Any:
    row = await db.get(Setting, key)
    if row is None:
        return default

    value = row.value
    if is_sensitive_setting(key):
        decrypted = _unwrap_sensitive_value(value)
        return decrypted if decrypted != "" else default
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


async def get_effective_worker_secret(db: AsyncSession) -> str:
    token = await get_setting_value(db, WORKER_SECRET_TOKEN_KEY)
    if isinstance(token, str) and token:
        return token
    return settings.WORKER_SECRET_TOKEN


async def get_session_timeout_minutes(db: AsyncSession) -> int:
    raw = await get_setting_value(db, SESSION_TIMEOUT_KEY, 45)
    try:
        timeout = int(raw)
    except (TypeError, ValueError):
        timeout = 45
    return max(10, min(120, timeout))


async def get_circuit_breaker_state(db: AsyncSession) -> dict[str, Any]:
    raw = await get_setting_value(db, GLOBAL_CIRCUIT_BREAKER_KEY, {})
    return raw if isinstance(raw, dict) else {}


async def is_global_pause_active(db: AsyncSession, now: datetime) -> bool:
    state = await get_circuit_breaker_state(db)
    pause_until = state.get("pause_until")
    if not isinstance(pause_until, str) or not pause_until:
        return False
    try:
        pause_dt = datetime.fromisoformat(pause_until)
    except ValueError:
        return False
    return pause_dt > now


async def set_circuit_breaker(
    db: AsyncSession,
    pause_until: datetime,
    reason: str,
) -> Setting:
    payload = {
        "pause_until": pause_until.isoformat(),
        "reason": reason,
    }
    setting = await db.get(Setting, GLOBAL_CIRCUIT_BREAKER_KEY)
    if setting is None:
        setting = Setting(key=GLOBAL_CIRCUIT_BREAKER_KEY, value=payload)
        db.add(setting)
    else:
        setting.value = payload
    await db.flush()
    return setting
