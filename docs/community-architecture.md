# Community feature: architecture and release safety

Status: design baseline only. This document does not enable community features or change the production service.

## Existing application constraints

- The application is a Flask service with a single Gunicorn worker and four threads on Render Free.
- The current repository has no user authentication, persistent application database, user-owned library, or messaging system.
- Existing rate limiting is process-local; it is not a distributed limiter and must not be treated as sufficient protection for a multi-instance social application.
- The current production service must remain operational while the community feature is developed independently.

## Product boundary

The community area is an optional subsystem alongside the literary critic. A failure in community authentication, feeds, storage, or messaging must not break the critique routes or the existing Arabic research tools.

## Data ownership

Every user-created record must be scoped to an authenticated owner. The platform stores and serves the data but does not acquire ownership of the user's literary work.

- Drafts are private by default.
- A post becomes publicly readable only after its owner explicitly publishes it.
- Only the owner may edit or delete their work, subject to a clearly documented moderation process and applicable law.
- Users must be able to export their own works and request account deletion.
- Private messages must only be readable by their conversation participants.
- No user content may be used for model training without a separate, explicit opt-in.

## Proposed storage boundary

- Supabase Auth: authentication and identity.
- PostgreSQL: profiles, posts, follows, comments, reactions, conversations, and message metadata/content.
- Supabase Storage: user-uploaded images and attachments, with private-by-default object policies.
- Render: existing Flask application and community API integration.
- The browser must never receive a service-role key or database password. Only the public anon/publishable key may be exposed, and only with strict Row Level Security (RLS) policies.

The first release should store text-only posts. File uploads and direct messaging should be enabled only after their authorization policies and abuse controls have been tested.

## Security invariants

1. Deny by default: no table or storage object is accessible until an explicit policy permits it.
2. Every owner-scoped query is enforced by the database, not only by UI filtering.
3. Public feed queries return published posts only.
4. Drafts and private messages never appear in public feed, search, previews, logs, or cache.
5. Users cannot set another user's owner ID, impersonate another user, or grant themselves moderator privileges.
6. Validate payload types, lengths, encoding, and content size on the server and at the database boundary.
7. Rate limits for sign-up, posting, comments, follows, and messaging must be shared across instances; the existing in-memory limiter is not sufficient.
8. Do not log passwords, tokens, private message bodies, API keys, or sensitive profile data.
9. Use migrations with explicit constraints and indexes; never edit production data manually.
10. Provide tested backup and restore procedures before accepting irreplaceable user work.

## Release sequence

### Phase 0 — baseline and isolation
- Preserve main and production unchanged.
- Develop only on a feature branch.
- Record the current main commit and production deploy.
- Run the existing regression suite before and after each meaningful change.

### Phase 1 — data and identity foundation
- Select and configure a dedicated Supabase project only after owner approval.
- Add reviewed, versioned SQL migrations for profiles and posts.
- Add RLS tests for anonymous users, owner, and a different authenticated user.
- Keep the first release text-only and drafts private by default.
- Do not connect production until migration and policy tests pass.

### Phase 2 — public literary feed
- Add pagination, deterministic ordering, bounded page sizes, and indexes.
- Add follows, comments, and reactions with ownership and abuse controls.
- Keep community routes isolated from existing critic routes.

### Phase 3 — private library and messaging
- Add private library views, exports, and deletion workflows.
- Add conversations only after participant-only access tests, anti-spam controls, and message retention/deletion rules are defined.
- Add file uploads only after storage policies, file type validation, size limits, and malware/content handling are reviewed.

### Phase 4 — production readiness
- Test backup restoration, rate limiting across instances, load behavior, failure isolation, and monitoring.
- Review privacy policy, terms, moderation/reporting, and data deletion.
- Deploy behind a disabled-by-default feature flag; enable gradually only after health checks and rollback are verified.

## Acceptance gates

No release is considered complete unless:
- Existing application tests pass.
- New tests cover allowed and denied access paths.
- RLS is tested against at least anonymous, owner, and non-owner identities.
- A user cannot read or mutate another user's drafts, private files, or messages.
- Migration and rollback behavior is verified in a non-production project.
- No secret is committed to Git or exposed in browser assets.
- Production health and criticality routes remain healthy after deployment.

## Explicit non-goals for the first release

- No claim of support for millions of active users on a free plan.
- No automatic import of existing critique submissions into public posts.
- No automatic publishing or public exposure of saved drafts.
- No paid service, plan upgrade, or production database provisioning without explicit approval.
