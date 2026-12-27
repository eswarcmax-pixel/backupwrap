# Public API, version 1

Create a service account under **Access → Service Accounts**, give it a role, and send its token as
`Authorization: Bearer bwsa_…`. Scope limits, approval rules, audit and a limit of 120 requests a minute apply.

| Request | Permission | Returns |
|---|---|---|
| `GET /api/v1/jobs` | `jobs.view` | jobs and the actions each offers |
| `GET /api/v1/workloads` | `workloads.view` | workloads and protection state |
| `GET /api/v1/incidents` | `incidents.view` | open incidents |
| `GET /api/v1/infrastructure` | `infrastructure.view` | components and capacity |
| `POST /api/v1/jobs/actions` | the action's own, such as `jobs.start` | `202` with `operation_id` |
| `GET /api/v1/operations/{id}` | `jobs.view` | status and detail |
| `GET /api/v1/openapi.json` | `dashboard.view` | OpenAPI description |

Lists take `limit` (at most 500) and `offset`, and return `data` and `total`. `202` means queued, not done: read the
operation until it ends. Errors are `{"error": "..."}`. There are no endpoints for configuration, recovery or
failover, and no webhooks.
