"""Get a locked-out person back in. For whoever runs the server; there is no web route for this.

    docker compose exec web python -m app.reset_access person@example.com --password
    docker compose exec web python -m app.reset_access person@example.com --two-factor

--password prints a temporary password once; --two-factor removes the second factor and backup codes.
Either ends all their sign-ins and is written to the audit log. Confirm who you are talking to first.
"""

import argparse
import secrets

from . import db, security_log
from .audit import audit
from .deps import memberships
from .security import hash_password


def reset(email, password=False, two_factor=False):
    user = db.one("select id, email from users where email = %s", email.strip().lower())
    if not user:
        raise SystemExit("There is no account with that address.")
    temporary = secrets.token_urlsafe(15) if password else None
    if temporary:
        db.run("update users set password_hash = %s where id = %s", hash_password(temporary), user["id"])
    if two_factor:
        db.run("update users set totp_secret = null, totp_pending = null, backup_codes = '{}' where id = %s",
               user["id"])
    db.run("delete from session where user_id = %s", user["id"])
    what = " and ".join(name for name, chosen in (("password", password), ("second factor", two_factor)) if chosen)
    security_log.event("access_reset", email=user["email"], what=what)
    for member in memberships(user["id"]):
        with db.for_org(member["org_id"]):
            audit(member["org_id"], "server administrator", "auth.access_reset", user["email"], detail=what)
    return temporary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Restore access for a locked-out account.")
    parser.add_argument("email")
    parser.add_argument("--password", action="store_true")
    parser.add_argument("--two-factor", action="store_true")
    args = parser.parse_args()
    if not (args.password or args.two_factor):
        parser.error("choose --password, --two-factor or both")
    db.start()
    temporary = reset(args.email, args.password, args.two_factor)
    db.pool.close()
    print("Done. All their sign-ins were ended.")
    if temporary:
        print(f"Temporary password (shown once; have them change it under Settings): {temporary}")
