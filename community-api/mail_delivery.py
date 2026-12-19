"""Configurable SMTP delivery for account verification and recovery links.

No network connection is made at import time. Production callers must explicitly
enable mail and provide a complete TLS-protected SMTP configuration.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote, urlsplit


class MailConfigurationError(RuntimeError):
    """Raised when account mail is enabled without safe, complete settings."""


class MailSender(Protocol):
    def send_account_link(self, recipient: str, purpose: str, raw_token: str) -> None: ...


@dataclass(frozen=True, slots=True)
class SMTPSettings:
    host: str
    port: int
    username: str
    password: str
    sender: str
    public_app_url: str
    tls_mode: str = "starttls"

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "SMTPSettings":
        env = os.environ if environ is None else environ
        required = (
            "COMMUNITY_SMTP_HOST",
            "COMMUNITY_SMTP_USERNAME",
            "COMMUNITY_SMTP_PASSWORD",
            "COMMUNITY_SMTP_SENDER",
            "COMMUNITY_PUBLIC_APP_URL",
        )
        missing = [key for key in required if not env.get(key, "").strip()]
        if missing:
            raise MailConfigurationError(
                "Account email is enabled but required SMTP settings are missing"
            )
        try:
            port = int(env.get("COMMUNITY_SMTP_PORT", "587"))
        except ValueError as exc:
            raise MailConfigurationError("SMTP port must be a valid integer") from exc
        if not 1 <= port <= 65535:
            raise MailConfigurationError("SMTP port is outside the valid range")
        tls_mode = env.get("COMMUNITY_SMTP_TLS", "starttls").strip().lower()
        if tls_mode not in {"starttls", "ssl"}:
            raise MailConfigurationError("SMTP TLS mode must be starttls or ssl")
        public_url = env["COMMUNITY_PUBLIC_APP_URL"].strip().rstrip("/")
        parsed = urlsplit(public_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise MailConfigurationError(
                "Public application URL must be an HTTPS origin or base path"
            )
        return cls(
            host=env["COMMUNITY_SMTP_HOST"].strip(),
            port=port,
            username=env["COMMUNITY_SMTP_USERNAME"].strip(),
            password=env["COMMUNITY_SMTP_PASSWORD"],
            sender=env["COMMUNITY_SMTP_SENDER"].strip(),
            public_app_url=public_url,
            tls_mode=tls_mode,
        )


class SMTPMailSender:
    def __init__(self, settings: SMTPSettings):
        self.settings = settings

    def send_account_link(self, recipient: str, purpose: str, raw_token: str) -> None:
        if purpose not in {"verify_email", "reset_password"}:
            raise ValueError("Unsupported account email purpose")
        if not recipient or not raw_token:
            raise ValueError("Recipient and one-time token are required")

        # Keep the secret in the URL fragment: browsers do not send fragments in
        # HTTP requests or Referer headers. The client must POST it to the API.
        route = "verify-email" if purpose == "verify_email" else "reset-password"
        link = (
            f"{self.settings.public_app_url}?mode=api"
            f"#purpose={quote(purpose, safe='')}&token={quote(raw_token, safe='')}"
        )
        subject = (
            "Verify your literary community email"
            if purpose == "verify_email"
            else "Reset your literary community password"
        )
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.settings.sender
        message["To"] = recipient
        message.set_content(
            "Use the following secure link to continue. It expires and can be used once.\n\n"
            f"{link}\n\nIf you did not request this, you can ignore this message."
        )

        context = ssl.create_default_context()
        if self.settings.tls_mode == "ssl":
            with smtplib.SMTP_SSL(
                self.settings.host, self.settings.port, context=context, timeout=15
            ) as smtp:
                smtp.login(self.settings.username, self.settings.password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(
                self.settings.host, self.settings.port, timeout=15
            ) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(self.settings.username, self.settings.password)
                smtp.send_message(message)


def mail_enabled(environ: dict[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return env.get("COMMUNITY_MAIL_ENABLED", "false").strip().lower() == "true"


def configured_mail_sender(
    environ: dict[str, str] | None = None,
) -> SMTPMailSender | None:
    """Return no sender while disabled; validate all settings when enabled."""
    if not mail_enabled(environ):
        return None
    return SMTPMailSender(SMTPSettings.from_env(environ))
