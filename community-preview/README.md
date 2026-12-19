# Private literary community preview

This service serves the existing community demo UI behind HTTP Basic authentication.
It is intentionally isolated from the critic service and from the public demo service.

Required Render environment variables:
- PREVIEW_USERNAME
- PREVIEW_PASSWORD

The preview currently exercises the demo's browser-local mode. It does not connect to
the production community API: no production PostgreSQL database or SMTP provider has
been provisioned. Do not use real personal data or assume that demo posts persist
across browsers/devices.

Health check: /healthz
