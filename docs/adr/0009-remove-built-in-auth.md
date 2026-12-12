# ADR 0009: Remove Built-in Authentication

## Status

Accepted

## Context

MetaShelf originally shipped a first-run admin account with Argon2 password
hashing, session cookies, CSRF tokens, and login rate limiting (ADR 0001 and the
Phase 0 plan). The intended deployment is a trusted LAN or a reverse proxy that
already terminates authentication (Caddy, Traefik, Authelia, and similar).

Maintaining the auth subsystem added a user table, session/CSRF dependencies,
login templates, and a large test surface that duplicated the proxy's job. A
migration (`0002_drop_auth_and_scanned_at`) dropped the unused `user` table.

## Decision

- Remove the `metashelf.auth` package, the `/auth/*` routes, CSRF dependencies,
  and login/setup templates.
- Treat every web request as an authenticated operator; document that the app
  must not be exposed directly to an untrusted network.
- Keep authorization decisions out of scope until a real multi-user requirement
  exists; a reverse proxy is the supported boundary.

## Consequences

- Deployments must supply authentication at the network or proxy layer.
- State-changing routes have no CSRF protection, which is acceptable only under
  the documented trust boundary.
- Historical phase plans that describe the removed subsystem are superseded by
  this ADR.
