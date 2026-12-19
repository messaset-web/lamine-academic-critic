# Literary community — pre-launch checklist

Status: **blocked / not approved for public launch**. The authentication implementation and automated test coverage have advanced, but no SMTP provider, dedicated production database, or hosted community API is configured. A checked implementation item does not imply operational or end-to-end launch readiness.

## 1. Account access and abuse controls

- [x] Implement email verification, verification-link resend, and password recovery with expiring, single-use tokens, generic request responses, and session revocation after password reset. Automated API and PostgreSQL tests pass on the current feature-branch commit; real mail and hosted browser flows remain unverified.
- [x] Add persistent database-backed throttles for login, registration, password recovery, and verification requests.
- [x] Add persistent general API rate limits (600 total and 180 write requests per IP per 15-minute window by default), using HMAC-derived bucket identifiers and PostgreSQL advisory locks; health/readiness probes and CORS `OPTIONS` preflight requests are excluded. API and PostgreSQL concurrency CI passed on commit `850f070`.
- [ ] Verify the hosting proxy/client-IP trust configuration before launch. The limiter currently uses the direct client address; do not trust arbitrary forwarded-IP headers or change proxy handling without an explicit trusted-proxy configuration.
- [ ] Complete real SMTP delivery and browser-to-hosted-API end-to-end verification in an isolated environment before enabling public registration.
- [ ] Verify the hosting proxy/client-IP trust configuration before using IP-based limits; never trust arbitrary forwarded-IP headers from the public internet.
- [ ] Define trusted moderator onboarding, identity verification, least privilege, emergency access revocation, and an auditable operator process.
- [x] Implement the password-reconfirmed tombstone workflow; API rollback/retention tests and PostgreSQL concurrent-delete CI pass on the current feature branch. Remaining release gates: expanded failure injection, report/audit free-text retention policy, backup expiry, restore-time tombstone replay, and isolated hosted E2E. The account export endpoint is separate from deletion.

## 2. Database and migration safety

- [ ] Provision a dedicated PostgreSQL database for the community only, after explicit approval and confirmation that the selected plan has no unapproved cost.
- [ ] Confirm the community database credentials and schema are not shared with the critic application.
- [ ] Apply the current schema to a clean isolated database and to a representative existing community database; verify repeat application and migration ordering.
- [ ] Document migration backup, execution, verification, rollback/forward-fix, and ownership for each release.
- [ ] Run the PostgreSQL concurrency suite against PostgreSQL, not only SQLite or mocked sessions.
- [ ] Configure encrypted backups, access restrictions, retention/expiry, and perform a restore drill. Confirm deletion tombstones are replayed before restored data becomes accessible.

## 3. Hosting, secrets, and browser boundary

- [ ] Deploy only a separately named community API service after approval. Do not change the existing critic service, its database, URL, or secrets.
- [ ] Store database credentials, JWT signing secret, moderator IDs, and any email-provider credentials only in server-side secret configuration; never in Git, browser bundles, or logs.
- [ ] Use a high-entropy JWT secret, document rotation and incident revocation, and verify that rotation invalidates sessions as intended.
- [ ] Configure HTTPS and exact approved CORS origins only after the final browser origin is known. CORS is not a substitute for authentication or authorization.
- [ ] Disable or protect interactive API documentation in public production.
- [ ] Verify liveness and database-backed readiness behavior separately; a successful liveness response does not establish database readiness.
- [ ] Confirm the selected hosting and database plans, sleeping/retention behavior, capacity, and limits. Do not provision paid resources without explicit user approval.

## 4. Security, privacy, and moderation

- [ ] Complete an independent security review covering authentication, authorization, object-level access, privacy filters, messaging, blocking, exports, moderation, and abuse controls.
- [ ] Run dependency and vulnerability scanning; triage and resolve or explicitly accept findings before launch.
- [ ] Review data minimization, retention, privacy notices, report handling, moderator access, and jurisdiction-appropriate legal obligations.
- [ ] Test account export scoping and deletion effects on both participants in shared conversations, reports, audit trails, and backups.
- [x] Implement and test the retained tombstone transaction and read-only surviving-conversation history in API regression tests; hosted isolated E2E remains open.
- [x] Add synchronous export safety bounds: 500 records, 2 MiB source text, 8 MiB serialized response, and race detection; API tests verify over-limit exports fail without truncation.
- [ ] Design and load-test a background export workflow for accounts exceeding the interim limits, with short-lived private download access. Never silently truncate exported records.
- [ ] Approve and implement a retention/redaction policy for reporter-supplied `Report.details` and moderator-authored `ReportAudit.note`; both can contain personal data and are currently retained without automatic expiry.
- [ ] Define an abuse-response process for reports, urgent safety issues, moderator misuse, account compromise, and security incidents.
- [ ] Ensure audit logs do not expose passwords, bearer tokens, reset/verification tokens, or unnecessary private message contents.

## 5. Release verification and approval

- [ ] Run the complete API and demo regression workflows on the exact release commit.
- [ ] Run PostgreSQL concurrency and migration tests against the isolated release database.
- [ ] Complete browser-to-API end-to-end tests against an isolated environment; do not use the critic service or production user data as test fixtures.
- [ ] Verify production registration remains closed until real SMTP delivery, hosted browser/API integration, migration, security, privacy, backup, moderation, and operational gates above pass.
- [ ] Record service owner, incident contact, monitoring/alert thresholds, backup owner, and rollback decision-maker.
- [ ] Obtain explicit approval for provisioning, deployment, DNS/CORS changes, and any production data migration.

## Current decision

The backend remains an isolated development foundation. Public registration must remain closed. No production database or community API service is authorized by this checklist. Do not merge this branch, deploy it, or connect it to the critic service as part of routine development work.

Related policies:
- [Account export and deletion policy](community-account-data-lifecycle.md)
- [Backend implementation and isolation plan](community-real-backend-plan.md)
- [Community API setup and configuration](../community-api/README.md)
