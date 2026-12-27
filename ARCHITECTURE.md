# Architecture

`backupwrap/` (site agent, Python standard library) → HTTPS, outbound only → `backend/` (FastAPI) → PostgreSQL.
`frontend/` (React, Vite, Tailwind) is built into the web image and served by the backend.

- Vendor passwords and tokens stay in the agent. The app receives job, run and component records.
- Every row belongs to an agent, every agent to one organization; queries are scoped by organization.
- Identity: jobs `(agent, source, job_id)`, runs add `run_id`, components `(agent, source, component_id)`.
- Operations are requests the agent picks up. Completion comes from a later read of the run, never from the HTTP reply.
- The schema is a baseline in `app/db.py` plus numbered files in `app/migrations`, applied at startup.
- A one-minute background pass expires operations and evaluates incidents.
