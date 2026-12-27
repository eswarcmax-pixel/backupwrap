# Testing

```powershell
python -m unittest
python backend/tests/e2e.py
docker compose exec -T web python - < backend/tests/migration_test.py
```

The third line needs a POSIX shell (Git Bash). `e2e.py` leaves test organizations behind (`e2e …`).

All tests use simulators or fabricated responses. None proves behaviour against a real Veeam or Commvault
server. There are no automated browser tests; screens are checked by hand.
