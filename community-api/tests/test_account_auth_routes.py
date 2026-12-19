"""End-to-end account verification and recovery route tests using a fake mail sender."""
import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["COMMUNITY_JWT_SECRET"] = "test-only-secret-that-is-at-least-32-characters-long"
os.environ["COMMUNITY_ALLOW_UNVERIFIED_SIGNUP"] = "true"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
import main

main.Base.metadata.create_all(bind=main.engine)
client = TestClient(main.app)


class FakeSender:
    def __init__(self):
        self.sent = []

    def send_account_link(self, recipient, purpose, raw_token):
        self.sent.append((recipient, purpose, raw_token))


def enable_verified_signup(monkeypatch):
    sender = FakeSender()
    monkeypatch.setenv("COMMUNITY_ENV", "test")
    monkeypatch.setenv("COMMUNITY_ALLOW_VERIFIED_SIGNUP", "true")
    monkeypatch.setenv("COMMUNITY_ALLOW_UNVERIFIED_SIGNUP", "false")
    monkeypatch.setattr(main, "configured_mail_sender", lambda: sender)
    return sender


def test_verified_registration_does_not_issue_session_until_email_verified(monkeypatch):
    sender = enable_verified_signup(monkeypatch)
    response = client.post("/v1/auth/register", json={
        "email": "verified-route@example.com",
        "username": "verifiedroute",
        "display_name": "Verified Route",
        "password": "strong-test-password-123",
    })
    assert response.status_code == 201, response.text
    assert "access_token" not in response.json()
    assert len(sender.sent) == 1
    email, purpose, raw = sender.sent[0]
    assert email == "verified-route@example.com"
    assert purpose == "verify_email"

    login = client.post("/v1/auth/login", json={
        "email": email, "password": "strong-test-password-123"
    })
    assert login.status_code == 401

    verified = client.post("/v1/auth/verify-email", json={"token": raw})
    assert verified.status_code == 200, verified.text
    assert client.post("/v1/auth/verify-email", json={"token": raw}).status_code == 400

    login = client.post("/v1/auth/login", json={
        "email": email, "password": "strong-test-password-123"
    })
    assert login.status_code == 200, login.text


def test_password_reset_response_is_generic_and_reset_revokes_sessions(monkeypatch):
    sender = enable_verified_signup(monkeypatch)
    created = client.post("/v1/auth/register", json={
        "email": "reset-route@example.com",
        "username": "resetroute",
        "display_name": "Reset Route",
        "password": "strong-test-password-123",
    })
    assert created.status_code == 201, created.text
    verify_raw = sender.sent[-1][2]
    assert client.post("/v1/auth/verify-email", json={"token": verify_raw}).status_code == 200
    logged = client.post("/v1/auth/login", json={
        "email": "reset-route@example.com",
        "password": "strong-test-password-123",
    })
    assert logged.status_code == 200, logged.text
    old_headers = {"Authorization": "Bearer " + logged.json()["access_token"]}

    unknown = client.post("/v1/auth/password-reset/request", json={
        "email": "nobody-reset@example.com"
    })
    known = client.post("/v1/auth/password-reset/request", json={
        "email": "reset-route@example.com"
    })
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()
    assert len(sender.sent) == 2
    reset_raw = sender.sent[-1][2]

    confirmed = client.post("/v1/auth/password-reset/confirm", json={
        "token": reset_raw, "new_password": "another-strong-password-456"
    })
    assert confirmed.status_code == 200, confirmed.text
    assert client.get("/v1/me", headers=old_headers).status_code == 401
    assert client.post("/v1/auth/password-reset/confirm", json={
        "token": reset_raw, "new_password": "third-strong-password-789"
    }).status_code == 400
    new_login = client.post("/v1/auth/login", json={
        "email": "reset-route@example.com",
        "password": "another-strong-password-456",
    })
    assert new_login.status_code == 200, new_login.text


def test_verified_signup_fails_closed_without_mail_configuration(monkeypatch):
    monkeypatch.setenv("COMMUNITY_ENV", "production")
    monkeypatch.setenv("COMMUNITY_ALLOW_VERIFIED_SIGNUP", "true")
    monkeypatch.setattr(main, "configured_mail_sender", lambda: None)
    response = client.post("/v1/auth/register", json={
        "email": "no-mail@example.com",
        "username": "nomailverified",
        "display_name": "No Mail",
        "password": "strong-test-password-123",
    })
    assert response.status_code == 503
    assert client.post("/v1/auth/login", json={
        "email": "no-mail@example.com",
        "password": "strong-test-password-123",
    }).status_code == 401


def test_resend_verification_replaces_old_token_and_uses_generic_response(monkeypatch):
    sender = enable_verified_signup(monkeypatch)
    created = client.post("/v1/auth/register", json={
        "email": "resend-route@example.com",
        "username": "resendroute",
        "display_name": "Resend Route",
        "password": "strong-test-password-123",
    })
    assert created.status_code == 201, created.text
    first_token = sender.sent[-1][2]
    unknown = client.post("/v1/auth/verify-email/request", json={"email": "unknown-resend@example.com"})
    resent = client.post("/v1/auth/verify-email/request", json={"email": "resend-route@example.com"})
    assert unknown.status_code == resent.status_code == 202
    assert unknown.json() == resent.json()
    assert len(sender.sent) == 2
    second_email, second_purpose, second_token = sender.sent[-1]
    assert second_email == "resend-route@example.com"
    assert second_purpose == "verify_email"
    assert second_token != first_token
    assert client.post("/v1/auth/verify-email", json={"token": first_token}).status_code == 400
    assert client.post("/v1/auth/verify-email", json={"token": second_token}).status_code == 200
    verified = client.post("/v1/auth/verify-email/request", json={"email": "resend-route@example.com"})
    assert verified.status_code == 202
    assert verified.json() == unknown.json()
    assert len(sender.sent) == 2


def test_resend_verification_mail_failure_keeps_generic_response_and_invalidates_token(monkeypatch):
    sender = enable_verified_signup(monkeypatch)
    created = client.post("/v1/auth/register", json={
        "email": "resend-failure@example.com",
        "username": "resendfailure",
        "display_name": "Resend Failure",
        "password": "strong-test-password-123",
    })
    assert created.status_code == 201, created.text
    first_token = sender.sent[-1][2]
    attempted_tokens = []
    def fail_delivery(recipient, purpose, raw_token):
        attempted_tokens.append(raw_token)
        raise RuntimeError("SMTP unavailable")
    sender.send_account_link = fail_delivery
    failed = client.post("/v1/auth/verify-email/request", json={"email": "resend-failure@example.com"})
    unknown = client.post("/v1/auth/verify-email/request", json={"email": "unknown-failure@example.com"})
    assert failed.status_code == unknown.status_code == 202
    assert failed.json() == unknown.json()
    assert len(attempted_tokens) == 1
    assert client.post("/v1/auth/verify-email", json={"token": attempted_tokens[0]}).status_code == 400
    assert client.post("/v1/auth/verify-email", json={"token": first_token}).status_code == 400
