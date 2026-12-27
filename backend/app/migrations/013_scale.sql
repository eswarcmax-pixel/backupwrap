-- Audit entries name what they are about by id, so a renamed or duplicated job cannot mix histories.
alter table bw.audit_event add column if not exists resource text not null default '';
create index if not exists audit_event_resource on bw.audit_event (org_id, resource, id desc) where resource <> '';
create index if not exists execution_job on bw.execution (org_id, agent_id, source, job_id, started desc);
create index if not exists job_event_job on bw.job_event (org_id, agent_id, source, job_id, at desc);
