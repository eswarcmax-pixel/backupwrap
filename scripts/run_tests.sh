#!/usr/bin/env bash
# Every suite, against the local Docker stack and simulators. Sign-up is opened only while the older
# suites need it, and closed again afterwards. Needs a POSIX shell (Git Bash on Windows).
set -uo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
failed=()
up() { docker compose --profile agent up -d --wait "$@" >/dev/null 2>&1 || { echo "the stack did not start"; exit 1; }; }
run() { echo "== $1"; shift; forget_attempts; "$@" > /tmp/bw-test.log 2>&1 || { failed+=("$1 ${*: -1}"); cat /tmp/bw-test.log; }; tail -3 /tmp/bw-test.log; }
# the suites sign up many accounts from one address; a test machine starts each with a clean count
forget_attempts() { docker compose exec -T db psql -U backupwrap -qc "delete from bw.rate_limit" >/dev/null 2>&1; }
inside() { docker compose exec -T "$1" python - < "backend/tests/$2.py"; }
clean() { docker compose exec -T db psql -U backupwrap -qc "delete from bw.org where name like 'e2e %'; delete from bw.users where email like '%@e2e.test'" >/dev/null; }

# in containers, with no network; the images are the ones the stack builds and its build uses
contained() { docker run --rm --network none -v "$(pwd -W 2>/dev/null || pwd):/src:ro" -w /src -e PYTHONDONTWRITEBYTECODE=1 --entrypoint "$1" "$2" "${@:3}"; }
run "unit" contained python backupwrap-python -m unittest
run "frontend unit" contained node node:24-slim --test frontend/tests/technologyResolver.test.mjs
up --build
run "security (sign-up closed)" inside web security_test
migration() { docker compose run --rm -T setup python - < backend/tests/migration_test.py; }
run "migration_test" migration
BACKUPWRAP_OPEN_SIGNUP=true BACKUPWRAP_PLATFORM_ADMINS='*@e2e.test' BACKUPWRAP_DIRECT_OPERATIONS=true up
for suite in isolation_test secrets_test soc_test auth_test iam_test protection_test oidc_test; do [ -f "backend/tests/$suite.py" ] && run "$suite" inside web "$suite"; done
run "direct_test" inside agent direct_test
run "connections_test" inside agent connections_test
run "e2e" python backend/tests/e2e.py
clean
up
if [ ${#failed[@]} -eq 0 ]; then echo "ALL SUITES PASSED"; else echo "FAILED: ${failed[*]}"; exit 1; fi
