"""Optional email notifications via Resend."""
import asyncio
import logging

from app.config import settings

logger = logging.getLogger(__name__)


def _send_email_sync(subject: str, body: str) -> None:
    """Send email synchronously (called from a thread)."""
    try:
        import resend
        resend.api_key = settings.RESEND_API_KEY
        resend.Emails.send({
            "from": "LinkedIn Warmup <onboarding@resend.dev>",
            "to": [settings.ALERT_EMAIL],
            "subject": subject,
            "text": body,
        })
        logger.info("Alert email sent: %s", subject)
    except Exception as exc:
        logger.warning("Failed to send alert email: %s", exc)


async def send_alert_email(subject: str, body: str) -> None:
    """Send an alert email if Resend is configured. Non-blocking."""
    if not settings.RESEND_API_KEY or not settings.ALERT_EMAIL:
        return
    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, _send_email_sync, subject, body)
