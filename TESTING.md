# Testing

```powershell
python -m unittest
python backend/tests/e2e.py
docker compose exec -T web python - < backend/tests/migration_test.py
```

The third line needs a POSIX shell (Git Bash). `e2e.py` leaves test organizations behind (`e2e …`).

All tests use simulators or fabricated responses. None proves behaviour against a real Veeam or Commvault
server. There are no automated browser tests; screens are checked by hand.

## Identity and access

    docker compose exec -T web python - < backend/tests/iam_test.py

Covers escalation, cross-organization and cross-site access, policy conflicts, unknown attributes, delegation,
expiry, revocation of queued work, approvals, service accounts, sessions, audit protection, and calls every
signed-in route without a session and without a role. Site agent limits are in `tests/test_agent_limits.py`.

## Protection rules and server onboarding

    docker compose exec -T web python - < backend/tests/protection_test.py
    docker compose exec -T web python - < backend/tests/migration_test.py
    docker compose exec -T agent python - < backend/tests/connections_test.py

The last one needs the simulators (`docker compose --profile agent up -d --build`). It creates "e2e …"
organizations; delete them as described for `e2e.py`.
