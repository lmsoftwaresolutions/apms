"""Async SMTP email adapter for platform admin OTPs and tenant owner invites."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)


def _send_sync(to_email: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


async def send_email(to_email: str, subject: str, body: str) -> bool:
    if not settings.smtp_host:
        logger.warning("SMTP_HOST is not configured; skipping email to %s (%s)", to_email, subject)
        return False
    try:
        await asyncio.to_thread(_send_sync, to_email, subject, body)
        return True
    except Exception:
        logger.exception("Failed to send email to %s (%s)", to_email, subject)
        return False


class EmailService:
    @staticmethod
    async def send_platform_login_code(to_email: str, code: str) -> bool:
        subject = "Your APMS platform sign-in code"
        body = (
            f"Your one-time APMS platform portal sign-in code is: {code}\n\n"
            "This code expires in 10 minutes. If you did not try to sign in, ignore this email."
        )
        return await send_email(to_email, subject, body)

    @staticmethod
    async def send_owner_invite(
        to_email: str,
        owner_name: str,
        tenant_name: str,
        setup_url: str,
    ) -> bool:
        subject = f"Set up your APMS account for {tenant_name}"
        body = (
            f"Hello {owner_name},\n\n"
            f"Your organization '{tenant_name}' has been created on APMS.\n\n"
            f"Set your password using this one-time link (valid for 72 hours):\n{setup_url}\n\n"
            "Once set, you can sign in to APMS with your email and password."
        )
        return await send_email(to_email, subject, body)

