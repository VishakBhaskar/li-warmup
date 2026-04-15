import secrets
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.setting import Setting
from app.models.user import User
from app.services.auth import require_admin
from app.services.settings_service import (
    SESSION_TIMEOUT_KEY,
    WORKER_SECRET_TOKEN_KEY,
    get_effective_worker_secret,
    get_session_timeout_minutes,
    get_setting_value,
    serialize_setting_for_response,
    serialize_setting_for_storage,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _worker_ws_url(token: str) -> str:
    base = settings.FRONTEND_URL.replace("5173", "8000")
    ws_base = base.replace("http://", "ws://").replace("https://", "wss://")
    return f"{ws_base}/ws/worker?token={token}"


@router.get("")
async def get_all_settings(
    _user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await db.execute(select(Setting))
    settings_list = result.scalars().all()
    return {
        setting.key: serialize_setting_for_response(setting.key, setting.value)
        for setting in settings_list
    }


@router.get("/runtime")
async def get_runtime_settings(
    _user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    worker_token = await get_effective_worker_secret(db)
    timeout_minutes = await get_session_timeout_minutes(db)
    return {
        "worker_secret_token": worker_token,
        "worker_ws_url": _worker_ws_url(worker_token),
        "max_concurrent": 1,
        "session_timeout_minutes": timeout_minutes,
    }


@router.put("/{key}")
async def upsert_setting(
    key: str,
    body: dict[str, Any],
    _user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    setting = await db.get(Setting, key)
    stored_value = serialize_setting_for_storage(key, body)
    if setting:
        setting.value = stored_value
    else:
        setting = Setting(key=key, value=stored_value)
        db.add(setting)
    await db.flush()
    return {"status": "ok", "key": key}


@router.post("/worker-token/rotate")
async def rotate_worker_token(
    _user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    new_token = secrets.token_urlsafe(32)
    stored_value = serialize_setting_for_storage(
        WORKER_SECRET_TOKEN_KEY,
        {"value": new_token},
    )
    setting = await db.get(Setting, WORKER_SECRET_TOKEN_KEY)
    if setting is None:
        setting = Setting(key=WORKER_SECRET_TOKEN_KEY, value=stored_value)
        db.add(setting)
    else:
        setting.value = stored_value
    await db.flush()
    return {
        "status": "ok",
        "worker_secret_token": new_token,
        "worker_ws_url": _worker_ws_url(new_token),
    }


@router.post("/test-email")
async def test_email(
    _user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    from app.services.email import send_alert_email

    api_key = await get_setting_value(db, "resend_api_key", "")
    email = await get_setting_value(db, "alert_email", "")

    if not api_key or not email:
        return {
            "status": "error",
            "message": "Resend API key or alert email not configured",
        }

    from app.config import settings as cfg

    orig_key, orig_email = cfg.RESEND_API_KEY, cfg.ALERT_EMAIL
    cfg.RESEND_API_KEY = str(api_key)
    cfg.ALERT_EMAIL = str(email)
    try:
        await send_alert_email(
            "LinkedIn Warmup - Test Email",
            (
                "This is a test email from your LinkedIn Warmup dashboard. "
                "If you received this, email alerts are working correctly."
            ),
        )
        return {"status": "ok", "message": f"Test email sent to {email}"}
    finally:
        cfg.RESEND_API_KEY = orig_key
        cfg.ALERT_EMAIL = orig_email


@router.get("/runtime/summary")
async def get_runtime_summary(
    _user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    timeout_minutes = await get_session_timeout_minutes(db)
    return {
        "session_timeout_minutes": timeout_minutes,
        "max_concurrent": 1,
        "worker_secret_source": "database"
        if await get_setting_value(db, WORKER_SECRET_TOKEN_KEY)
        else "environment",
        "editable_keys": [SESSION_TIMEOUT_KEY],
    }


__all__ = [
    "get_all_settings",
    "get_runtime_settings",
    "get_runtime_summary",
    "router",
    "rotate_worker_token",
    "test_email",
    "upsert_setting",
]
