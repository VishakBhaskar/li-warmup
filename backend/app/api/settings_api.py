from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.setting import Setting
from app.models.user import User
from app.services.auth import get_current_user, require_admin

router = APIRouter(prefix="/api/settings", tags=["settings"])

# Settings that are safe to return to the frontend (no secrets in plaintext)
_MASKED_KEYS = {"resend_api_key", "multilogin_password"}


def _mask(key: str, value: Any) -> Any:
    """Mask sensitive values for frontend display."""
    if key in _MASKED_KEYS and isinstance(value, dict):
        v = value.get("value", "")
        if v:
            return {**value, "value": v[:4] + "***" + v[-4:] if len(v) > 8 else "***"}
    return value


@router.get("")
async def get_all_settings(_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    result = await db.execute(select(Setting))
    settings_list = result.scalars().all()
    return {
        s.key: _mask(s.key, s.value) for s in settings_list
    }


@router.put("/{key}")
async def upsert_setting(
    key: str, body: dict[str, Any], _user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict:
    setting = await db.get(Setting, key)
    if setting:
        setting.value = body
    else:
        setting = Setting(key=key, value=body)
        db.add(setting)
    await db.flush()
    return {"status": "ok", "key": key}


@router.post("/test-email")
async def test_email(_user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)) -> dict:
    """Send a test email using stored Resend config."""
    from app.services.email import send_alert_email

    # Read config from settings table
    api_key_row = await db.get(Setting, "resend_api_key")
    email_row = await db.get(Setting, "alert_email")

    api_key = api_key_row.value.get("value", "") if api_key_row else ""
    email = email_row.value.get("value", "") if email_row else ""

    if not api_key or not email:
        return {"status": "error", "message": "Resend API key or alert email not configured"}

    # Temporarily set for the email send
    from app.config import settings as cfg
    orig_key, orig_email = cfg.RESEND_API_KEY, cfg.ALERT_EMAIL
    cfg.RESEND_API_KEY = api_key
    cfg.ALERT_EMAIL = email
    try:
        await send_alert_email(
            "LinkedIn Warmup — Test Email",
            "This is a test email from your LinkedIn Warmup dashboard. If you received this, email alerts are working correctly.",
        )
        return {"status": "ok", "message": f"Test email sent to {email}"}
    finally:
        cfg.RESEND_API_KEY = orig_key
        cfg.ALERT_EMAIL = orig_email


from app.api.settings_api_runtime import *  # noqa: F401,F403,E402
