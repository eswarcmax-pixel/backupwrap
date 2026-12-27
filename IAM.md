# Identity and access management

How BackupWrap decides who may do what. The code is in `backend/app/iam/` and `backend/app/deps.py`.

## A request, step by step

1. **Who is calling.** A signed-in person (session cookie) or a service account (`Authorization: Bearer bwsa_…`).
   Suspended members, expired sessions and revoked or expired service accounts are refused.
2. **Route.** `iam/routes.py` names the permission every signed-in route needs. A route missing from that table
   is refused.
3. **Decision.** Roles, scopes and policies are evaluated (below).
4. **Data.** When the permission only covers part of the organization, the database session is restricted with
   row-level security, so lists, counts, searches, reports and exports contain only that part.
5. **Operations.** Job actions are decided per job, may wait for approval, and are decided again when the site
   agent collects them.
6. **The site.** The agent applies its own limits, and the backup server applies the permissions of the account
   the agent signs in with. A BackupWrap permission never overrides either.

## Permissions, roles and scope

Permissions are fixed, action-level names such as `jobs.retry` or `connections.delete` (the full list and the
role matrix are under **Roles & Permissions**). A **role** is a set of them. It takes effect when assigned to a
person, a group or a service account, over one scope:

| Scope | Covers |
|---|---|
| Organization | Everything in this organization |
| Site | Servers and workloads of the site |
| Backup server | One server and what is read from it |
| Workload | One protected machine and its recovery points |

Assignments can expire. There is no platform-wide role: no account can read another organization's data.
Organization-wide actions (users, agents, objectives, schedules) need the permission for the whole organization.

Reserved names (`restore.execute`, `restore.overwrite`, `backup_data.delete`, `failover.execute`,
`decommission.execute`, `onboarding.provision`, `automation.manage`) have no operation behind them and are granted
to no role.

### Accounts that existed before

| Before | Now | Change in what they can do |
|---|---|---|
| Owner | Organization Owner | Also manages access policies |
| Admin | Administrator | None; cannot write or activate access policies |
| Member | Viewer | None |

"No base role" is for people who only get scoped assignments.

## Policy semantics

A policy has an effect, permissions (with `module.*`), optional principals (roles, groups, users; none means
everyone) and conditions that must all be true.

1. **Default deny.** Without a role assignment covering the permission and resource, the answer is no.
2. **Deny wins** over any role.
3. **Allow means "only when".** It restricts the permissions it names to the cases where its conditions hold. It
   never grants anything.
4. **Require approval** holds the operation until one or two other people agree.
5. **Unknown values fail closed.** If an attribute a condition needs is missing, a deny or approval policy
   applies and an allow condition is not met.
6. Owners are exempt from policies on `access.*`, so a bad policy cannot lock the organization out.

Conditions compare one attribute with a value using a fixed set of operators. No code is evaluated. Attributes
cover the subject (user, roles, groups, department, team, clearance), the resource (type, site, server, vendor,
workload, owner, criticality, environment, tags) and the context (time, network, two-factor, age of the last
sign-in, maintenance window). Environment and tags are set under **Access Policies**.

Policies are saved as drafts, versioned, and enforced only after activation. An active policy must be disabled
before it can be edited. The simulator shows the decision and the matching rules and changes nothing.

`context.network` is the address the application sees. Behind Docker or a reverse proxy that is the proxy's
address, so do not rely on network conditions until the proxy passes the real client address and is trusted.

## Delegation

- Nobody can grant, create or remove a role holding permissions they do not hold for the whole organization.
- Nobody can change their own access. Only an owner can make or change an owner.
- Service accounts cannot hold administrative permissions.

## Approvals

The server stores the exact operation and a fingerprint of it. The requester adds a justification; someone else
with `approvals.decide` over the resource, who confirmed their identity in the last 10 minutes, approves. The
operation then runs once, as the requester, and only if the requester may still do it. Requests expire after 24
hours. Job actions, connection removal and role assignments can be held this way.

## Sign-in and sessions

Local accounts, optional authenticator codes, one-time backup codes. An organization can require two-factor
sign-in and shorten session lifetime. Activating policies, deciding approvals, issuing service credentials and
changing sign-in settings ask for the code (or password) again. Suspending or removing someone ends their
sessions and cancels their pending and queued operations. Their name stays on the audit history, which the
database refuses to edit or delete while the organization exists.

## Site agent limits

On the machine holding the credential:

```
python -m backupwrap.agent credential set <connection-id> --only-actions start,retry --only-jobs <id>,<id>
```

The app cannot widen these. Each operation's result names the vendor account that carried it out; the request
records who asked, who approved, and which agent ran it. For least privilege, give that account only the vendor
roles the allowed operations need.

## Not built

- Single sign-on (Entra ID, OpenID Connect, SAML), SCIM and identity-provider group mapping.
- A separate break-glass account. Keep a second owner with two-factor and stored backup codes.
- Separate vendor identities for monitoring, operations and recovery on one connection.
- Per-account rate limits for people beyond sign-in; service accounts are limited to 120 requests a minute.
- Local `--only-*` limits apply to connections added in the app, not to sources in the agent's configuration file.
- The database account the application uses is a superuser in the Docker setup, so row-level security limits
  requests but is not a defence against a compromised application. Use a non-superuser owner in production.
