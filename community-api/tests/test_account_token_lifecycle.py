import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["COMMUNITY_JWT_SECRET"] = "test-only-secret-that-is-at-least-32-characters-long"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main
from account_token_lifecycle import issue_account_token, consume_account_token

main.Base.metadata.create_all(bind=main.engine)


def create_user(db, suffix):
    user = main.User(
        email=f"{suffix}@example.test",
        username=suffix,
        display_name="Token Lifecycle",
        password_hash="old-password-hash",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_issuing_new_token_invalidates_previous_outstanding_token():
    with main.SessionLocal() as db:
        user = create_user(db, "issue-replace")
        first = issue_account_token(db, user, main.AccountToken, "verify_email")
        db.commit()
        second = issue_account_token(db, user, main.AccountToken, "verify_email")
        db.commit()
        assert first != second
        assert db.scalar(select(main.AccountToken).where(
            main.AccountToken.user_id == user.id,
            main.AccountToken.purpose == "verify_email",
        )) is not None
        assert consume_account_token(
            db, first, main.AccountToken, main.User, "verify_email"
        ) is None
        assert consume_account_token(
            db, second, main.AccountToken, main.User, "verify_email"
        ) is not None
        db.commit()
        assert db.get(main.User, user.id).email_verified is True


def test_token_expiry_and_purpose_separation():
    now = datetime.now(timezone.utc)
    with main.SessionLocal() as db:
        user = create_user(db, "expiry-purpose")
        verify = issue_account_token(
            db, user, main.AccountToken, "verify_email", now=now
        )
        db.commit()
        assert consume_account_token(
            db, verify, main.AccountToken, main.User, "reset_password", now=now
        ) is None
        assert consume_account_token(
            db, verify, main.AccountToken, main.User, "verify_email",
            now=now + timedelta(hours=24),
        ) is None
        db.rollback()
        assert db.get(main.User, user.id).email_verified is False


def test_password_reset_consumes_token_and_revokes_existing_sessions():
    now = datetime.now(timezone.utc)
    with main.SessionLocal() as db:
        user = create_user(db, "reset-atomic")
        user.token_version = 4
        raw = issue_account_token(
            db, user, main.AccountToken, "reset_password", now=now
        )
        db.commit()
        consumed = consume_account_token(
            db, raw, main.AccountToken, main.User, "reset_password",
            now=now + timedelta(minutes=1),
            new_password_hash="new-encoded-password-hash",
        )
        assert consumed is not None
        assert consumed.password_hash == "new-encoded-password-hash"
        assert consumed.token_version == 5
        db.commit()
        assert consume_account_token(
            db, raw, main.AccountToken, main.User, "reset_password", now=now
        ) is None


def test_reset_requires_new_password_hash():
    with main.SessionLocal() as db:
        user = create_user(db, "reset-needs-hash")
        raw = issue_account_token(db, user, main.AccountToken, "reset_password")
        db.commit()
        with pytest.raises(ValueError):
            consume_account_token(
                db, raw, main.AccountToken, main.User, "reset_password"
            )
        db.rollback()
