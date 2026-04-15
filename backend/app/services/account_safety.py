from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models.account import Account


def build_account_safety_warnings(account: Account) -> list[dict[str, str]]:
    warnings: list[dict[str, str]] = [
        {
            "code": "proxy_manual_check",
            "severity": "warning",
            "message": (
                "Proxy settings are managed in Multilogin. Verify a dedicated "
                "residential or mobile proxy is assigned and that its timezone "
                "matches this account before enabling automation."
            ),
        }
    ]

    persona = account.persona_config or {}
    preferred = persona.get("preferred_active_window") if isinstance(persona, dict) else None
    if isinstance(preferred, dict):
        pref_start = preferred.get("start")
        pref_end = preferred.get("end")
        if (
            isinstance(pref_start, int)
            and isinstance(pref_end, int)
            and (
                account.active_window_start < pref_start - 1
                or account.active_window_end > pref_end + 2
            )
        ):
            warnings.append(
                {
                    "code": "window_outside_persona",
                    "severity": "info",
                    "message": (
                        "The active window is noticeably outside the persona's "
                        "preferred hours. Aligning them reduces behavioral drift."
                    ),
                }
            )

    if account.cooldown_until and account.cooldown_until > datetime.now(timezone.utc):
        warnings.append(
            {
                "code": "cooldown_active",
                "severity": "warning",
                "message": (
                    f"Cooldown is active until {account.cooldown_until.isoformat()}. "
                    "Automation should stay paused until then."
                ),
            }
        )

    if account.quarantined_until and account.quarantined_until > datetime.now(timezone.utc):
        warnings.append(
            {
                "code": "quarantine_active",
                "severity": "warning",
                "message": (
                    f"Quarantine is active until {account.quarantined_until.isoformat()} "
                    "after repeated failures."
                ),
            }
        )

    return warnings


def get_account_block_reason(account: Account, now: datetime | None = None) -> str | None:
    current = now or datetime.now(timezone.utc)
    if account.cooldown_until and account.cooldown_until > current:
        return f"Cooldown active until {account.cooldown_until.isoformat()}"
    if account.quarantined_until and account.quarantined_until > current:
        return f"Quarantine active until {account.quarantined_until.isoformat()}"
    return None
