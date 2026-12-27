# Automation

**Protection → Automation** (organization settings permission). A rule retries or starts a job that failed or ended
with warnings. Off when created; only its creator can turn it on, and it acts with that person's permissions through
the same authorization and approval as a click. Each failed run is tried once, a job rests 15 minutes to a day between
attempts, an organization is limited to 20 operations an hour, a dry run shows matches, and **Turn all rules off**
stops everything. The worker evaluates rules once a minute.

Not built: a workflow designer, scripts, other triggers or actions, scheduled tasks, ServiceNow/Jira/Teams/Slack/SIEM
integrations, incident workflows, delegation and multi-stage approvals, a public API with scoped tokens.
