-- Phase 1: sites, backup servers, workloads, executions, operation lifecycle, audit.
create table if not exists site (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  created_at timestamptz not null default now(), unique (org_id, name));
alter table agent add column if not exists site_id text references site(id) on delete set null;

-- One per product an agent reports: its health, API revision and capabilities.
create table if not exists server (
  agent_id text not null references agent(id) on delete cascade, org_id text not null, source text not null,
  ok boolean not null default false, error text, error_kind text, api_version text,
  capabilities jsonb not null default '{}', last_attempt timestamptz, last_success timestamptz,
  primary key (agent_id, source));
insert into server (agent_id, org_id, source, ok, error, last_attempt, last_success)
  select s.agent_id, a.org_id, s.source, s.ok, s.error, a.last_seen, case when s.ok then a.last_seen end
  from source_status s join agent a on a.id = s.agent_id on conflict do nothing;

create table if not exists workload (
  agent_id text not null references agent(id) on delete cascade, org_id text not null, source text not null,
  workload_id text not null, name text not null, last_seen timestamptz not null default now(),
  primary key (agent_id, source, workload_id));

alter table job add column if not exists run_id text;
alter table job add column if not exists progress integer;
alter table job add column if not exists message text;
alter table job add column if not exists next_run timestamptz;
alter table job add column if not exists workload_id text;
alter table job add column if not exists repository_id text;
alter table job add column if not exists synced_at timestamptz;

create table if not exists execution (
  agent_id text not null references agent(id) on delete cascade, org_id text not null, source text not null,
  job_id text not null, run_id text not null, state text not null, raw_status text not null default '',
  started timestamptz, ended timestamptz, progress integer, message text,
  logs jsonb not null default '[]', items jsonb not null default '[]',
  first_seen timestamptz not null default now(), updated_at timestamptz not null default now(),
  primary key (agent_id, source, job_id, run_id));
create index if not exists execution_org on execution (org_id, started);

alter table action_request add column if not exists run_id text;
alter table action_request add column if not exists updated_at timestamptz not null default now();
alter table action_request add column if not exists dispatched_at timestamptz;
alter table action_request add column if not exists accepted_at timestamptz;
create table if not exists operation_event (
  id bigserial primary key, request_id text not null references action_request(id) on delete cascade,
  status text not null, detail text, at timestamptz not null default now());
create index if not exists operation_event_request on operation_event (request_id);
-- Earlier releases never watched what an action led to: "done" only meant the vendor accepted it.
update action_request set status = 'unknown',
  detail = 'Recorded by an earlier release, which did not check the result. ' || coalesce(detail, '')
  where status in ('sent', 'done');

create table if not exists audit_event (
  id bigserial primary key, org_id text not null references org(id) on delete cascade,
  at timestamptz not null default now(), actor text not null, action text not null,
  target text not null default '', outcome text not null default 'ok', detail text not null default '');
create index if not exists audit_event_org on audit_event (org_id, at);

create table if not exists saved_view (
  id text primary key, org_id text not null references org(id) on delete cascade,
  user_id text not null references users(id) on delete cascade, name text not null, settings jsonb not null,
  created_at timestamptz not null default now(), unique (org_id, user_id, name));
