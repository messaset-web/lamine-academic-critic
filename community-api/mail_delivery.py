"""Configurable transactional email delivery via Resend HTTPS API or SMTP."""
from __future__ import annotations

import json
import os
import smtplib
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote, urlsplit


class MailConfigurationError(RuntimeError):
    """Raised when account mail is enabled without safe, complete settings."""


class MailSender(Protocol):
    def send_account_link(self, recipient: str, purpose: str, raw_token: str) -> None: ...


def _account_message(public_app_url: str, recipient: str, purpose: str, raw_token: str):
    if purpose not in {"verify_email", "reset_password"}:
        raise ValueError("Unsupported account email purpose")
    if not recipient or not raw_token:
        raise ValueError("Recipient and one-time token are required")
    link = (
        f"{public_app_url}?mode=api"
        f"#purpose={quote(purpose, safe='')}&token={quote(raw_token, safe='')}"
    )
    subject = (
        "Verify your literary community email"
        if purpose == "verify_email"
        else "Reset your literary community password"
    )
    body = (
        "Use the following secure link to continue. It expires and can be used once.\n\n"
        f"{link}\n\nIf you did not request this, you can ignore this message."
    )
    return subject, body


@dataclass(frozen=True, slots=True)
class ResendSettings:
    api_key: str
    sender: str
    public_app_url: str

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "ResendSettings":
        env = os.environ if environ is None else environ
        required = ("COMMUNITY_RESEND_API_KEY", "COMMUNITY_RESEND_FROM_EMAIL", "COMMUNITY_PUBLIC_APP_URL")
        missing = [key for key in required if not env.get(key, "").strip()]
        if missing:
            raise MailConfigurationError("Resend email settings are incomplete")
        public_url = env["COMMUNITY_PUBLIC_APP_URL"].strip().rstrip("/")
        parsed = urlsplit(public_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise MailConfigurationError("Public application URL must be an HTTPS origin or base path")
        return cls(
            api_key=env["COMMUNITY_RESEND_API_KEY"].strip(),
            sender=env["COMMUNITY_RESEND_FROM_EMAIL"].strip(),
            public_app_url=public_url,
        )


class ResendMailSender:
    def __init__(self, settings: ResendSettings):
        self.settings = settings

    def send_account_link(self, recipient: str, purpose: str, raw_token: str) -> None:
        subject, body = _account_message(self.settings.public_app_url, recipient, purpose, raw_token)
        payload = json.dumps({
            "from": self.settings.sender,
            "to": [recipient],
            "subject": subject,
            "text": body,
        }).encode("utf-8")
        request = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.settings.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"Resend API returned HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            # Do not include response bodies or credentials in application logs.
            raise RuntimeError(f"Resend API returned HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Resend API connection failed: {type(exc.reason).__name__}") from None


@dataclass(frozen=True, slots=True)
class BrevoSettings:
    api_key: str
    sender_email: str
    sender_name: str
    public_app_url: str

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "BrevoSettings":
        env = os.environ if environ is None else environ
        required = ("COMMUNITY_BREVO_API_KEY", "COMMUNITY_BREVO_FROM_EMAIL", "COMMUNITY_PUBLIC_APP_URL")
        missing = [key for key in required if not env.get(key, "").strip()]
        if missing:
            raise MailConfigurationError("Brevo email settings are incomplete")
        public_url = env["COMMUNITY_PUBLIC_APP_URL"].strip().rstrip("/")
        parsed = urlsplit(public_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise MailConfigurationError("Public application URL must be an HTTPS origin or base path")
        return cls(env["COMMUNITY_BREVO_API_KEY"].strip(), env["COMMUNITY_BREVO_FROM_EMAIL"].strip(), env.get("COMMUNITY_BREVO_SENDER_NAME", "Literary Community").strip() or "Literary Community", public_url)


class BrevoMailSender:
    def __init__(self, settings: BrevoSettings):
        self.settings = settings

    def send_account_link(self, recipient: str, purpose: str, raw_token: str) -> None:
        subject, body = _account_message(self.settings.public_app_url, recipient, purpose, raw_token)
        payload = json.dumps({"sender": {"name": self.settings.sender_name, "email": self.settings.sender_email}, "to": [{"email": recipient}], "subject": subject, "textContent": body}).encode("utf-8")
        request = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=payload, headers={"api-key": self.settings.api_key, "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"Brevo API returned HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Brevo API returned HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Brevo API connection failed: {type(exc.reason).__name__}") from None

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
            raise MailConfigurationError("Account email is enabled but required SMTP settings are missing")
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
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise MailConfigurationError("Public application URL must be an HTTPS origin or base path")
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
        subject, body = _account_message(self.settings.public_app_url, recipient, purpose, raw_token)
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.settings.sender
        message["To"] = recipient
        message.set_content(body)
        context = ssl.create_default_context()
        if self.settings.tls_mode == "ssl":
            with smtplib.SMTP_SSL(self.settings.host, self.settings.port, context=context, timeout=15) as smtp:
                smtp.login(self.settings.username, self.settings.password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(self.settings.host, self.settings.port, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(self.settings.username, self.settings.password)
                smtp.send_message(message)


def mail_enabled(environ: dict[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return env.get("COMMUNITY_MAIL_ENABLED", "false").strip().lower() == "true"


def configured_mail_sender(environ: dict[str, str] | None = None) -> MailSender | None:
    """Prefer Resend's HTTPS API when configured; otherwise retain SMTP compatibility."""
    env = os.environ if environ is None else environ
    if not mail_enabled(env):
        return None
    if env.get("COMMUNITY_BREVO_API_KEY", "").strip():
        return BrevoMailSender(BrevoSettings.from_env(env))
    if env.get("COMMUNITY_RESEND_API_KEY", "").strip():
        return ResendMailSender(ResendSettings.from_env(env))
    return SMTPMailSender(SMTPSettings.from_env(env))
