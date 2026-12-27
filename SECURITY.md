# Security

In place: site-local vendor credentials; verified TLS by default; hashed, revocable agent keys; role checks
for operations; audit log; Origin check on writes; Content Security Policy; parameterized queries;
optional two-factor sign-in.

Before anyone but you uses it:
- Serve over HTTPS; it is published on 127.0.0.1 only.
- **Change the local password and remove it from `backend/seed_demo.py` before pushing the repository.**
- Set up database backups; none exist.
- `verify_tls: false` must stay out of production.
- Review rate limiting and session settings; no security review has been done.
- Use a Viewer-level vendor account for agents that only monitor.

## Authorization

Every signed-in route is checked on the server against the permission it needs, and refused if unclassified.
Policy semantics, approvals and known limits are in IAM.md.

## Server connections

Vendor credentials are held by the site agent only, bound to one destination. Details: ONBOARDING.md,
"How secrets are protected". An owner or admin of the app can change a connection's address, but the agent
will not send a stored credential there.
