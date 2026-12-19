# Authentication lifecycle: verification and password recovery

Status: design contract only. No email provider is configured, no messages are sent, and public registration remains disabled in production.

## Current implementation boundary

- Password login uses a generic denial for unknown accounts and wrong passwords, a dummy hash verification, and persistent email/IP throttles.
- Authenticated password changes verify the current password and increment `token_version`, revoking existing sessions.
- Registration is rejected in production and when `COMMUNITY_ALLOW_UNVERIFIED_SIGNUP` is not explicitly enabled. The development-only path is not a production onboarding flow.
- Email verification and password recovery endpoints do not exist.

## Required account states

Add an explicit `email_verified` boolean (default false) before enabling public registration. Existing accounts must not be silently marked verified by a schema migration. Login must reject unverified accounts with the same public response as other credential failures; internal logs may record the reason without recording secrets.

## One-time token storage

Use a dedicated token table with:
- user foreign key, purpose constrained to `verify_email` or `reset_password`;
- SHA-256/HMAC digest only (never persist or log the raw token);
- created and expiry timestamps, nullable consumed timestamp;
- indexes supporting lookup by purpose/digest and expiry cleanup.

Generate at least 32 random bytes using a cryptographically secure generator and encode URL-safe without padding. Tokens expire, are single-use, and are invalidated after successful consumption. Issuing a newer token for the same user and purpose invalidates older outstanding tokens.

## Endpoint behavior

- Registration: create an unverified account and issue a verification token; do not issue an authenticated session. Respond generically where duplicate-account enumeration is a concern.
- Verification request: return the same generic success response whether the account exists or not. Apply per-IP and per-account keyed throttles.
- Verification consume: lock token and user rows in one transaction; reject expired, consumed, mismatched-purpose, inactive-user, or invalid tokens. Mark verified and consume token atomically.
- Password-reset request: generic response regardless of account existence; do not disclose whether mail was sent. Apply throttles.
- Password-reset consume: validate token and password policy, lock token and user rows, update password hash, consume token, and increment `token_version` atomically to revoke every session.
- Do not put tokens in logs, analytics, referrers, or query strings if avoidable. Prefer a short-lived URL fragment or a POST body from the client flow, with no third-party assets on the token page.

## Mail delivery boundary

Define a small mail-sender interface with an SMTP implementation configured only by environment variables (host, port, username, password, sender, TLS mode, and public app URL). Validate configuration at startup when verification/recovery is enabled. Fail closed: never enable production signup if the mail sender is absent or invalid. Do not hardcode credentials or test against a live mail server in CI. Tests must inject a fake sender and assert message intent without printing token values.

## Required automated tests before enabling the feature

- token entropy, digest-only persistence, expiry, single-use, purpose separation, and invalidation of older tokens;
- concurrent token consumption allows exactly one successful use (PostgreSQL row locks);
- generic request responses for existing and unknown addresses;
- throttling and cleanup for request endpoints;
- verification required before login;
- password reset revokes all previously issued access tokens;
- SMTP misconfiguration prevents production startup or keeps signup disabled;
- migration behavior for existing accounts is explicit and does not auto-verify them;
- API and demo client never store or log raw reset/verification tokens.

## Release gates

1. Implement models, migration/schema, sender interface, endpoints, and tests on the feature branch.
2. Review client UX and token-handling behavior.
3. Configure a mail provider and secrets only after the owner chooses a provider and explicitly authorizes configuration.
4. Run CI and security review.
5. Keep production signup closed until all gates pass. No deployment or merge is implied by this document.
