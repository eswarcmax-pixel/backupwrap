# Security

**Before real credentials are entered, an independent security review is required. None has taken place.**

In place: encrypted or collector-held vendor credentials; verified TLS by default; hashed, revocable agent keys; role checks
for operations; audit log; Origin check on writes; Content Security Policy; parameterized queries;
optional two-factor sign-in.

In the database: the app and worker sign in as ordinary roles; every organization table has forced row
security that shows nothing until an organization is named ([DEPLOYMENT.md](DEPLOYMENT.md#database-accounts)).
Second-factor secrets and webhook addresses are encrypted. Accounts are by invitation; only platform
administrators decide what the server connects to.

Before anyone but you uses it:
- Serve over HTTPS with `compose.https.yaml`; the plain compose file publishes on 127.0.0.1 only.
- Change the local sample password; an earlier one is still in the repository's history.
- Schedule the database backups and keep their key elsewhere ([BACKUP-AND-RECOVERY.md](BACKUP-AND-RECOVERY.md)).
- `verify_tls: false` must stay out of production.
- Have someone independent review it. See [AUDIT-REMEDIATION.md](AUDIT-REMEDIATION.md) for what is open.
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
* Destinations must be inside `BACKUPWRAP_ALLOWED_NETWORKS` and on an approved port, or nothing is sent. The
  same applies to servers a site agent is told to manage. Loopback, link-local, multicast, this server and its
  database are always refused, checked on the address actually connected to.
* New connections are read only, enforced in the HTTP layer. Operations also need the server-wide switch.

Remote collectors keep credentials on their own machine (ONBOARDING.md).

Not done: an external security review, a hardware or managed key store, multi-factor enforcement for
connection changes.
