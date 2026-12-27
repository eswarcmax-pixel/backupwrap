# Test report

27 December 2026, branch `remediation`, Windows 11 with Docker Desktop, simulators only.

`bash scripts/run_tests.sh` runs: unit tests; sign-up and outbound limits; migration from the first release;
database isolation; secret encryption and rotation; SOC 2 controls; sign-in limits and recovery; permissions;
protection; direct connections; connection management; end to end. Result of the last run: all passed.

Run separately: `backend/tests/scale_test.py` (results in [ARCHITECTURE.md](ARCHITECTURE.md)), the restore drill
(`scripts/backup.py drill`), manual HTTPS checks ([DEPLOYMENT.md](DEPLOYMENT.md)), `scripts/secret_scan.py`,
`npm audit`, `backend/tests/load_test.py`, and a clean install, upgrade and rollback of the HTTPS stack.

**Not tested:** any real Veeam or Commvault server; automated browser tests; accessibility; small screens and
other browsers; a production operating system; load on collection; the CI workflow; dependency scanning of
Python packages or images.
