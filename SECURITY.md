# Security

In place: encrypted or collector-held vendor credentials; verified TLS by default; hashed, revocable agent keys; role checks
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

**Changed on 27 December 2026:** the original rule was that vendor credentials never reach the central app.
Direct connections were then requested, so this server can now hold them. Whoever controls this server *and*
its credential key can use every stored account. Treat it like a backup server: restricted sign-in, patched,
its own firewall rules, and vendor accounts with the least privilege that works.

Direct connections:

* AES-256-GCM, with a key kept outside the database. A sealed value opens only for the connection, address and
  sign-in method it was entered for. No API returns it, and restricted users' database role cannot read it.
* Changing a connection's address or sign-in method stops the credential being used until it is entered again.
* Certificates are always verified (unless the laboratory switch is set). A private authority's certificate
  can be attached to a connection.
* Loopback, link-local, multicast, this server and its database are refused, checked on the address actually
  connected to. `BACKUPWRAP_ALLOWED_NETWORKS` limits destinations further. Set it in production: an
  administrator can otherwise make the server try any reachable private address.
* New connections are read only, enforced in the HTTP layer. Operations also need the server-wide switch.

Remote collectors keep credentials on their own machine (ONBOARDING.md).

Not done: an external security review, key rotation for the credential key, a hardware or OS key store,
multi-factor enforcement for connection changes.
