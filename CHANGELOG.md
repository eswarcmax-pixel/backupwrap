# Changelog

## 27 December 2026: audit, coverage and resource pages

- A page with its own address for jobs, runs, components, workloads, restore points and connected servers.
- Feature Coverage screen and vendor feature parity matrix.
- Application audit (AUDIT.md) and documentation (DOCUMENTATION.md).

## 2026-12-27 — Direct connections

- The server connects to Veeam and Commvault itself. **Add Server** wizard with read-only checks before saving,
  encrypted credential storage, rotation, Synchronize Now, datacenter, environment, tags, native console link.
- Site agents are now optional remote collectors. "Backup Servers" is renamed to Connected Servers.
- Read only is the default. Operations also need `BACKUPWRAP_DIRECT_OPERATIONS=true`.
- Commvault Resubmit is no longer offered on real servers, because its request is unconfirmed.

## 2026-12-27 — Vendor-native terminology

- Screens renamed to familiar names (Backup Jobs, Running Jobs, Alerts, Protected Workloads, Restore Points,
  Backup Infrastructure, Backup Storage, Backup Servers). Addresses and the API are unchanged.
- Commvault jobs show Backup Now, Kill and Resubmit, Job IDs, and the client, agent, backup set and subclient.
  Veeam jobs show Job Sessions and Session IDs.
- One terminology registry for the screens and the server. See TERMINOLOGY.md.

## 2026-12-27 — Identity and access management

- Central server-side authorization: roles scoped to organization, site, server or workload; groups; custom
  roles; temporary access; restrict-only access policies with versions and a simulator. See IAM.md.
- Approval requests, service accounts, session management, access reviews, two-factor requirement, identity
  confirmation for sensitive changes, append-only audit history.
- Site agent limits on operations and jobs; results name the vendor account used.
- Existing Owner, Admin and Member accounts keep what they could do (Member is now shown as Viewer).

## 2026-12-27 — Server onboarding

- Connected Servers: add, test, edit, pause, reconnect and disconnect Veeam and Commvault servers, several
  per site. See ONBOARDING.md.
- Credentials are entered on the site agent and bound to one destination; the app never receives them.
- Seven preflight checks, health states, synchronization history, simulator marking, audit entries.
- Veeam refresh tokens; Commvault access-token sign-in and renewal.

## 2026-12-27 — Protection, recovery points, compliance and reporting

- Protection Center, Recovery Points (read only) and Compliance screens; details in PROTECTION.md.
- Veeam objects and restore points; Commvault clients from recent jobs; CSV machine import.
- Objectives, violation history and protection incidents.
- Report center with CSV, Excel and PDF exports, saved setups and scheduled email delivery.

## 2026-12-27 — BackupWrap Obsidian

- New design system (DESIGN-SYSTEM.md) with dark, light and system themes and table density.
- New shell: grouped navigation, breadcrumb, organization and site switchers, command palette,
  notifications, data freshness. The permanent footer is gone.
- Command Center, tabbed job investigation, Live Activity, Connected Servers, Audit Log, Settings.
- Screens load on demand.

## 2026-12-27 — Job Center, Infrastructure Center, Storage

- Connectors: API version negotiation (Veeam), token renewal, structured errors, read-only mode, run history,
  logs, per-object results, documented infrastructure endpoints (Veeam). `python -m backupwrap probe`.
- Commvault jobs identified by subclient id and job type instead of names.
- Numbered database migrations (`backend/app/migrations`). Legacy action results are marked `unknown`,
  because earlier releases never checked them.
- Operation lifecycle: requested → authorized → queued → dispatched → accepted → running →
  completed / failed / unknown / expired, with duplicate protection, timeouts and audit.
- Job Center, Infrastructure, Storage and Incidents screens; sites; agent and server health; stale data.
