"""Rules that ask for one operation when a job fails, through the same authorization as a person.

A rule is off until turned on, acts as whoever created it, tries each failed run once, rests between attempts and
never does anything but start or retry. Where an approval is required, the request is filed and nothing runs.
"""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from . import db
from .audit import audit
from .iam import access
from .routers.jobs import Target, request_action

ACTIONS = ("retry", "start")
PER_HOUR = 20  # a circuit breaker across one organization


def matches(rule):
    """Jobs the rule would act on now, each with why it would be skipped, if it would."""
    org = rule["org_id"]
    jobs = db.all_rows(
        "select j.agent_id, j.source, j.job_id, j.name, j.actions, j.state, (select run_id from execution e where "
        "e.agent_id = j.agent_id and e.source = j.source and e.job_id = j.job_id order by e.started desc nulls last "
        "limit 1) as run_id from job j where j.org_id = %s and j.state = %s and (%s = '' or j.source = %s) "
        "order by j.name limit 200", org, rule["trigger_state"], rule["vendor"], rule["vendor"])
    for job in jobs:
        key = (rule["id"], job["agent_id"], job["source"], job["job_id"])
        last = db.one("select max(at) as at from automation_run where rule_id = %s and agent_id = %s and source = %s "
                      "and job_id = %s", *key)["at"]
        job["skip"] = (
            "Excluded by name." if rule["exclude"] and rule["exclude"].lower() in job["name"].lower() else
            "The backup server does not offer this operation for the job now." if rule["action"] not in job["actions"] else
            "Already tried for this run." if db.one(
                "select 1 from automation_run where rule_id = %s and agent_id = %s and source = %s and job_id = %s "
                "and run_id = %s", *key, job["run_id"] or "") else
            "Resting after the last attempt." if last and datetime.now(timezone.utc) - last
            < timedelta(minutes=rule["cooldown_minutes"]) else "")
    return jobs


def evaluate(org):
    """Run the organization's enabled rules once."""
    for rule in db.all_rows("select * from automation_rule where org_id = %s and enabled", org):
        owner = {"org_id": org, "kind": "user", "user": {"id": rule["owner_id"], "email": rule["owner"]},
                 "context": {}, "is_admin": False}
        owner["principal"] = access.Principal(org, "user", rule["owner_id"], {})
        for job in matches(rule):
            if job["skip"]:
                continue
            if db.one("select count(*) as n from automation_run where org_id = %s and at > now() - interval '1 hour'",
                      org)["n"] >= PER_HOUR:
                audit(org, "system", "automation.paused", rule["name"], "denied", "hourly limit reached")
                return
            try:
                request_action(owner, Target(agent_id=job["agent_id"], source=job["source"], job_id=job["job_id"]),
                               rule["action"])
                outcome = "Queued."
            except HTTPException as err:
                outcome = str(err.detail)
            db.run("insert into automation_run (org_id, rule_id, agent_id, source, job_id, job_name, run_id, outcome) "
                   "values (%s, %s, %s, %s, %s, %s, %s, %s) on conflict do nothing", org, rule["id"], job["agent_id"],
                   job["source"], job["job_id"], job["name"], job["run_id"] or "", outcome[:500])
            audit(org, rule["owner"], "automation.run", rule["name"], "ok", f"{job['name']}: {outcome}"[:500])
