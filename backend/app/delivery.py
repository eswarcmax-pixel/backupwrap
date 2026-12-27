"""Scheduled reports by email: one delivery per schedule and period, retried a few times."""

import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from .iam.access import org_members_with
from . import db, export
from .audit import audit
from .config import SMTP_FROM, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_SECURITY, SMTP_USER
from .periods import next_run, previous, today_in
from .reports import build
from .security import new_id

RETRY_MINUTES = (5, 30)  # after the first and second failure; the third is final


def configured():
    return bool(SMTP_HOST and SMTP_FROM)


def send_mail(recipients, subject, body, filename, content, kind):
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = SMTP_FROM, ", ".join(recipients), subject
    message.set_content(body)
    main, sub = kind.split("/", 1)
    message.add_attachment(content, maintype=main, subtype=sub, filename=filename)
    context = ssl.create_default_context()
    server = (smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=30, context=context) if SMTP_SECURITY == "tls"
              else smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30))
    with server:
        if SMTP_SECURITY != "tls":
            server.starttls(context=context)
        if SMTP_USER:
            server.login(SMTP_USER, SMTP_PASSWORD)
        server.send_message(message)


def members(org_id):
    """Who may receive a report now: active members who can see reports for the whole organization."""
    return org_members_with(org_id, "reports.view")


def queue(now):
    """Create a delivery for every schedule that is due and move the schedule on."""
    for s in db.all_rows("select * from report_schedule where enabled and next_run <= %s", now):
        today = today_in(s["timezone"], s["next_run"])
        span = s["day"] if s["frequency"] == "custom" else s["frequency"]
        first, last = previous(span, today)
        db.run("insert into report_delivery (id, schedule_id, org_id, period, status, next_try) "
               "values (%s, %s, %s, %s, 'pending', now()) on conflict (schedule_id, period) do nothing",
               new_id(), s["id"], s["org_id"], f"{first}/{last}")
        db.run("update report_schedule set next_run = %s where id = %s",
               next_run(max(now, s["next_run"]), s["frequency"], s["hour"], s["day"], s["timezone"]), s["id"])


def deliver(row, send=send_mail):
    """Send one delivery. Returns (status, error)."""
    s = db.one("select s.*, o.name as org from report_schedule s join org o on o.id = s.org_id where s.id = %s",
               row["schedule_id"])
    # Checked again at send time: someone removed from the organization stops receiving.
    allowed = members(s["org_id"])
    recipients = [r for r in s["recipients"] if r.lower() in allowed]
    if not recipients:
        return "failed", "No recipient is still a member of the organization."
    first, last = (datetime.fromisoformat(d).date() for d in row["period"].split("/"))
    report = build(s["org_id"], s["org"], s["template"], first, last, s["timezone"], s["filters"])
    send(recipients, f"{report['title']} · {s['org']} · {report['period']}",
         f"Attached: {report['title']} for {report['period']}.\nSent by the BackupWrap schedule “{s['name']}”.",
         f"backupwrap-{s['template']}-{first}.{s['format']}", export.render(report, s["format"]),
         export.TYPES[s["format"]])
    return "sent", None


def run(now=None, send=send_mail, ready=None):
    now = now or datetime.now(timezone.utc)
    queue(now)
    ready = configured() if ready is None else ready
    for row in db.all_rows("select * from report_delivery where status in ('pending', 'retrying') and next_try <= %s", now):
        # Claim it first: the worker and "send now" can both be here, and a report must not go out twice.
        if not db.run("update report_delivery set next_try = %s where id = %s and status in ('pending', 'retrying') "
                      "and next_try <= %s", now + timedelta(minutes=10), row["id"], now):
            continue
        attempts = row["attempts"] + 1
        if not ready:
            status, error = "not_sent", "Email is not configured on this server (SMTP_HOST and SMTP_FROM)."
        else:
            try:
                status, error = deliver(row, send)
            except Exception as err:  # the reason is shown to administrators; it never includes credentials
                status, error = "retrying", f"{type(err).__name__}: {str(err)[:200]}"
                if attempts > len(RETRY_MINUTES):
                    status = "failed"
        later = now + timedelta(minutes=RETRY_MINUTES[attempts - 1]) if status == "retrying" else None
        db.run("update report_delivery set status = %s, error = %s, attempts = %s, next_try = %s, "
               "sent_at = case when %s = 'sent' then now() end where id = %s",
               status, error, attempts, later, status, row["id"])
        audit(row["org_id"], "system", f"report.delivery.{status}", row["period"], detail=error or "")
