import sys
import json
import urllib.error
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
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def ehlo(self): pass
        def starttls(self, context): captured["tls"] = context
        def login(self, username, password): captured["login"] = (username, password)
        def send_message(self, message): captured["message"] = message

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


def test_resend_api_uses_https_and_keeps_token_in_fragment(monkeypatch):
    captured = {}
    class FakeResponse:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["auth"] = request.get_header("Authorization")
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse()
    monkeypatch.setattr(mail_delivery.urllib.request, "urlopen", fake_urlopen)
    env = {
        "COMMUNITY_MAIL_ENABLED": "true",
        "COMMUNITY_RESEND_API_KEY": "re_test_secret",
        "COMMUNITY_RESEND_FROM_EMAIL": "Literary Community <noreply@example.test>",
        "COMMUNITY_PUBLIC_APP_URL": "https://community.example.test",
    }
    sender = mail_delivery.configured_mail_sender(env)
    assert isinstance(sender, mail_delivery.ResendMailSender)
    sender.send_account_link("writer@example.test", "verify_email", "token/secret")
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["auth"] == "Bearer re_test_secret"
    assert captured["payload"]["to"] == ["writer@example.test"]
    assert "#purpose=verify_email&token=token%2Fsecret" in captured["payload"]["text"]
    assert "?token=" not in captured["payload"]["text"]


def test_resend_requires_sender_and_https_app_url():
    env = {
        "COMMUNITY_MAIL_ENABLED": "true",
        "COMMUNITY_RESEND_API_KEY": "re_test",
        "COMMUNITY_PUBLIC_APP_URL": "https://community.example.test",
    }
    with pytest.raises(mail_delivery.MailConfigurationError):
        mail_delivery.configured_mail_sender(env)



def test_brevo_api_uses_https_and_verified_sender(monkeypatch):
    captured = {}
    class FakeResponse:
        status = 201
        def __enter__(self): return self
        def __exit__(self, *args): return False
    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["api_key"] = request.get_header("Api-key")
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse()
    monkeypatch.setattr(mail_delivery.urllib.request, "urlopen", fake_urlopen)
    env = {
        "COMMUNITY_MAIL_ENABLED": "true",
        "COMMUNITY_BREVO_API_KEY": "xkeysib_test_secret",
        "COMMUNITY_BREVO_FROM_EMAIL": "messaset@gmail.com",
        "COMMUNITY_BREVO_SENDER_NAME": "Lamine Literary Community",
        "COMMUNITY_PUBLIC_APP_URL": "https://community.example.test",
    }
    sender = mail_delivery.configured_mail_sender(env)
    assert isinstance(sender, mail_delivery.BrevoMailSender)
    sender.send_account_link("writer@example.test", "verify_email", "token/secret")
    assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured["api_key"] == "xkeysib_test_secret"
    assert captured["payload"]["sender"]["email"] == "messaset@gmail.com"
    assert captured["payload"]["to"] == [{"email": "writer@example.test"}]
    assert "#purpose=verify_email&token=token%2Fsecret" in captured["payload"]["textContent"]
    assert "?token=" not in captured["payload"]["textContent"]


def test_unknown_mail_purpose_is_rejected_without_network():
    sender = mail_delivery.SMTPMailSender(mail_delivery.SMTPSettings.from_env(valid_env()))
    with pytest.raises(ValueError):
        sender.send_account_link("writer@example.test", "other", "token")
