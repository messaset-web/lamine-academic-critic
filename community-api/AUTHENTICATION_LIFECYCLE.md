# Authentication lifecycle: verification and password recovery

Status: implementation and automated tests are present on the isolated feature branch. No SMTP provider is configured, no real email has been sent, and the community API is not deployed. Production registration remains closed unless an operator deliberately configures verified signup and mail delivery.

## Current implementation

- Login uses a generic denial for unknown accounts and wrong passwords, a dummy password-hash verification, and persistent database-backed email/IP throttles.
- Authenticated password changes verify the current password and increment `token_version`, revoking existing sessions.
- Verified registration creates an unverified account, issues a one-time verification token, sends an email, and does not issue an authenticated session. It is enabled only with `COMMUNITY_ALLOW_VERIFIED_SIGNUP=true` and a fully configured enabled mail sender.
- The legacy `COMMUNITY_ALLOW_UNVERIFIED_SIGNUP=true` path is restricted to non-production test environments.
- Email verification, verification-link resend, and password recovery endpoints are implemented.
- Bearer tokens are held in browser memory only. Email tokens are passed in URL fragments and submitted to the API; they are not placed in query strings or browser storage.

## One-time token storage and lifecycle

- Tokens use cryptographically secure random values with at least 32 bytes of entropy.
- The database stores SHA-256 digests only; raw tokens are not persisted.
- Tokens are purpose-scoped, expire, and can be consumed once.
- Issuing a replacement token invalidates older outstanding tokens for the same user and purpose.
- Verification and reset operations lock the relevant rows and commit token consumption with the account change.
- Password reset increments `token_version` to revoke existing sessions.

## Endpoint behavior

- `POST /v1/auth/register`: verified signup is closed by default. When explicitly enabled, create an unverified account, issue a verification token, and send the email; do not return an access token.
- `POST /v1/auth/verify-email`: consume a valid one-time verification token.
- `POST /v1/auth/verify-email/request`: return a generic `202` response for unknown, already-verified, and eligible accounts. Only an active unverified account receives a replacement token.
- `POST /v1/auth/password-reset/request`: return a generic `202` response regardless of account existence.
- `POST /v1/auth/password-reset/confirm`: validate the token and new password, update the password hash, consume the token, and revoke existing sessions.
- Login rejects unverified accounts with the same public response used for other credential failures.
- Account-token requests are limited to five per email/purpose and twenty per source IP per fifteen-minute window. HMAC-derived identifiers are stored instead of raw email/IP values. Login attempts also use persistent database-backed throttles.

## Mail delivery configuration

Verified signup and account email require explicit server-side configuration:

- `COMMUNITY_ALLOW_VERIFIED_SIGNUP=true`
- `COMMUNITY_MAIL_ENABLED=true`
- `COMMUNITY_SMTP_HOST`
- `COMMUNITY_SMTP_PORT` (optional; defaults to 587)
- `COMMUNITY_SMTP_USERNAME`
- `COMMUNITY_SMTP_PASSWORD`
- `COMMUNITY_SMTP_SENDER`
- `COMMUNITY_PUBLIC_APP_URL` (HTTPS)
- `COMMUNITY_SMTP_TLS=starttls|ssl` (optional; defaults to starttls)

No SMTP credentials are committed and CI uses fake mail senders. Live delivery has not been verified. If delivery fails during registration, the newly created unverified account is removed. If resend or reset delivery fails, the newly issued token is invalidated while the public response remains generic.

## Automated test coverage

The feature branch includes tests for token expiry, single use, purpose separation, replacement/invalidation, verification-required login, generic request responses, rate limiting, password-reset session revocation, SMTP configuration failures, and mail-delivery failure behavior. PostgreSQL-specific tests exercise database locking and concurrency. These automated tests do not prove that a real SMTP provider, deployed API, public frontend, DNS, or browser CORS configuration works end to end.

## Release gates

1. Choose and explicitly authorize a mail provider; configure its credentials only in server-side secrets.
2. Provision and approve a dedicated PostgreSQL database; apply and verify the current schema there.
3. Deploy a separately named community API only after explicit approval; do not change the critic service or its database.
4. Configure the frontend origin in `COMMUNITY_CORS_ORIGINS` and the correct HTTPS frontend in `COMMUNITY_PUBLIC_APP_URL`.
5. Run real SMTP delivery and browser-to-API end-to-end tests in an isolated environment.
6. Complete the remaining security, privacy, backup/restore, moderation, and account-deletion reviews.
7. Keep production registration closed until all release gates pass. No deployment or merge is implied by this document.

## Verification-link resend

`POST /v1/auth/verify-email/request` accepts an email address and returns a generic `202` response. It issues a replacement only for an active unverified account, invalidates any older unused verification token, and invalidates the new token if mail delivery fails. The emailed link opens API mode in the frontend. The user must connect to the correct API base URL before submitting the token; the token is not stored in localStorage or sessionStorage.
