"""Transactional account-token lifecycle helpers.

Callers own the SQLAlchemy transaction and must commit only after the complete
account operation succeeds. PostgreSQL row locks serialize competing consumers.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy import delete, select

from auth_tokens import create_one_time_token, digest_one_time_token


TOKEN_TTL = {
    "verify_email": timedelta(hours=24),
    "reset_password": timedelta(minutes=30),
}
VALID_PURPOSES = frozenset(TOKEN_TTL)


def _aware(value: datetime) -> datetime:
    """SQLite may return naive datetimes for timezone-aware columns."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def issue_account_token(db, user, token_model, purpose: str, now=None):
    """Replace outstanding tokens for this account/purpose and return raw token once."""
    if purpose not in VALID_PURPOSES:
        raise ValueError("Unsupported account token purpose")
    if not getattr(user, "is_active", False) or getattr(user, "deleted_at", None) is not None:
        raise ValueError("Cannot issue account tokens for an unavailable account")
    instant = now or datetime.now(timezone.utc)
    if getattr(user, "id", None) is None:
        db.flush()
    # Lock the account row so two simultaneous issuances cannot both remain valid.
    db.scalar(
        select(type(user)).where(type(user).id == user.id)
        .with_for_update().execution_options(populate_existing=True)
    )
    db.execute(delete(token_model).where(
        token_model.user_id == user.id,
        token_model.purpose == purpose,
        token_model.consumed_at.is_(None),
    ))
    generated = create_one_time_token()
    row = token_model(
        user_id=user.id,
        purpose=purpose,
        token_digest=generated.digest,
        created_at=instant,
        expires_at=instant + TOKEN_TTL[purpose],
    )
    db.add(row)
    db.flush()
    return generated.raw


def consume_account_token(
    db, raw_token: str, token_model, user_model, purpose: str, now=None,
    new_password_hash: str | None = None,
):
    """Consume a token once and atomically apply verification or password reset.

    Returns the affected user, or None for every invalid/expired/replayed token.
    The caller must commit the transaction after a non-None result.
    """
    if purpose not in VALID_PURPOSES:
        raise ValueError("Unsupported account token purpose")
    try:
        digest = digest_one_time_token(raw_token)
    except (TypeError, ValueError):
        return None
    instant = now or datetime.now(timezone.utc)
    # Discover the owning account without a row lock, then always lock in the
    # same order as issuance: account first, token second. This avoids a
    # user<->token lock-order inversion when issuance races consumption.
    candidate = db.scalar(select(token_model).where(
        token_model.token_digest == digest,
        token_model.purpose == purpose,
    ))
    if candidate is None:
        return None
    user = db.scalar(
        select(user_model).where(user_model.id == candidate.user_id)
        .with_for_update().execution_options(populate_existing=True)
    )
    if user is None or not user.is_active or getattr(user, "deleted_at", None) is not None:
        return None
    token = db.scalar(
        select(token_model).where(
            token_model.id == candidate.id,
            token_model.token_digest == digest,
            token_model.purpose == purpose,
        ).with_for_update().execution_options(populate_existing=True)
    )
    if token is None or token.consumed_at is not None:
        return None
    if _aware(token.expires_at) <= _aware(instant):
        return None
    if purpose == "verify_email":
        if user.email_verified:
            return None
        user.email_verified = True
    else:
        if not new_password_hash:
            raise ValueError("A new password hash is required for password reset")
        user.password_hash = new_password_hash
        user.token_version += 1
    token.consumed_at = instant
    # Invalidate every other outstanding token for the same purpose.
    db.execute(delete(token_model).where(
        token_model.user_id == user.id,
        token_model.purpose == purpose,
        token_model.id != token.id,
        token_model.consumed_at.is_(None),
    ))
    db.flush()
    return user
