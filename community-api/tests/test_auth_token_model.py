"""Persistence model checks for the future email verification/recovery flow."""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["DATABASE_URL"]="sqlite://"
os.environ["COMMUNITY_JWT_SECRET"]="test-only-secret-that-is-at-least-32-characters-long"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import main
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

main.Base.metadata.create_all(bind=main.engine)


def test_user_email_verification_defaults_to_false():
    with main.SessionLocal() as db:
        user=main.User(
            email="unverified-model@example.test",
            username="unverifiedmodel",
            display_name="Unverified Model",
            password_hash="test-only",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        assert user.email_verified is False


def test_account_token_stores_digest_only_and_tracks_single_use_metadata():
    raw_token="example-raw-secret-that-must-never-be-persisted"
    digest="a"*64
    now=datetime.now(timezone.utc)
    with main.SessionLocal() as db:
        user=main.User(
            email="token-model@example.test",
            username="tokenmodel",
            display_name="Token Model",
            password_hash="test-only",
        )
        db.add(user)
        db.flush()
        token=main.AccountToken(
            user_id=user.id,
            purpose="verify_email",
            token_digest=digest,
            created_at=now,
            expires_at=now+timedelta(hours=1),
        )
        db.add(token)
        db.commit()
        stored=db.scalar(select(main.AccountToken).where(main.AccountToken.token_digest==digest))
        assert stored is not None
        assert stored.token_digest==digest
        assert not hasattr(stored,"raw")
        assert stored.consumed_at is None
        stored.consumed_at=now
        db.commit()
        assert db.get(main.AccountToken,stored.id).consumed_at is not None


def test_account_token_rejects_unknown_purpose():
    with main.SessionLocal() as db:
        user=main.User(
            email="token-purpose@example.test",
            username="tokenpurpose",
            display_name="Token Purpose",
            password_hash="test-only",
        )
        db.add(user)
        db.flush()
        db.add(main.AccountToken(
            user_id=user.id,
            purpose="arbitrary",
            token_digest="b"*64,
            expires_at=datetime.now(timezone.utc)+timedelta(hours=1),
        ))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        else:
            raise AssertionError("Unknown token purpose must be rejected by the database")


def test_schema_migrates_existing_users_without_auto_verification():
    schema=(Path(__file__).resolve().parents[1]/"schema.sql").read_text()
    assert "ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT FALSE" in schema
    assert "purpose IN ('verify_email','reset_password')" in schema
    assert "token_digest VARCHAR(64) NOT NULL UNIQUE" in schema
    assert "raw_token" not in schema
