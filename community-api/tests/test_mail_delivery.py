import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mail_delivery


def valid_env():
    return {
        "COMMUNITY_MAIL_ENABLED": "true",
        "COMMUNITY_SMTP_HOST": "smtp.example.test",
        "COMMUNITY_SMTP_PORT": "587",
        "COMMUNITY_SMTP_USERNAME": "mailer",
        "COMMUNITY_SMTP_PASSWORD": "test-secret",
        "COMMUNITY_SMTP_SENDER": "noreply@example.test",
        "COMMUNITY_PUBLIC_APP_URL": "https://community.example.test",
    }


def test_mail_is_disabled_by_default_and_does_not_require_credentials():
    assert mail_delivery.configured_mail_sender({}) is None


def test_enabled_mail_requires_complete_configuration():
    with pytest.raises(mail_delivery.MailConfigurationError):
        mail_delivery.configured_mail_sender({"COMMUNITY_MAIL_ENABLED": "true"})


@pytest.mark.parametrize("url", [
    "http://community.example.test",
    "https://user:pass@community.example.test",
    "https://community.example.test?token=secret",
    "https://community.example.test#token=secret",
])
def test_public_app_url_rejects_non_https_or_ambiguous_urls(url):
    env = valid_env()
    env["COMMUNITY_PUBLIC_APP_URL"] = url
    with pytest.raises(mail_delivery.MailConfigurationError):
        mail_delivery.SMTPSettings.from_env(env)


def test_invalid_tls_mode_and_port_are_rejected():
    env = valid_env()
    env["COMMUNITY_SMTP_TLS"] = "none"
    with pytest.raises(mail_delivery.MailConfigurationError):
        mail_delivery.SMTPSettings.from_env(env)
    env = valid_env()
    env["COMMUNITY_SMTP_PORT"] = "70000"
    with pytest.raises(mail_delivery.MailConfigurationError):
        mail_delivery.SMTPSettings.from_env(env)


def test_message_contains_fragment_token_not_query_parameter(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            captured["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context):
            captured["tls"] = context

        def login(self, username, password):
            captured["login"] = (username, password)

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setattr(mail_delivery.smtplib, "SMTP", FakeSMTP)
    sender = mail_delivery.SMTPMailSender(mail_delivery.SMTPSettings.from_env(valid_env()))
    sender.send_account_link("writer@example.test", "verify_email", "raw/token+secret")
    message = captured["message"]
    body = message.get_content()
    assert "#purpose=verify_email&token=raw%2Ftoken%2Bsecret" in body
    assert "?token=" not in body
    assert message["To"] == "writer@example.test"
    assert captured["tls"] is not None
    assert captured["login"] == ("mailer", "test-secret")


def test_unknown_mail_purpose_is_rejected_without_network():
    sender = mail_delivery.SMTPMailSender(mail_delivery.SMTPSettings.from_env(valid_env()))
    with pytest.raises(ValueError):
        sender.send_account_link("writer@example.test", "other", "token")
