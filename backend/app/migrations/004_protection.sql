-- Workloads, what protects them, their recovery points, objectives and reports.
create table if not exists asset (
  id text primary key, org_id text not null references org(id) on delete cascade,
  key text not null,                       -- agent:source:native id, or import:csv:row identity
  agent_id text references agent(id) on delete cascade, source text not null, native_id text not null,
  name text not null, kind text not null default '', platform text not null default '',
  site_id text references site(id) on delete set null, meta jsonb not null default '{}',
  criticality text not null default 'standard', owner text not null default '', expected_vendor text,
  linked_to text references asset(id) on delete set null, points_collected boolean not null default false,
  present boolean not null default true,
  first_seen timestamptz not null default now(), last_seen timestamptz not null default now(),
  -- the result of the last classification
  state text not null default 'unknown', reason text not null default '', latest_point timestamptz,
  rpo_hours integer, rto_hours integer, objective text, rpo_met boolean, evaluated_at timestamptz,
  unique (org_id, key));
create index if not exists asset_org on asset (org_id);
create table if not exists assignment (
  asset_id text not null references asset(id) on delete cascade, job_id text not null,
  primary key (asset_id, job_id));
create table if not exists recovery_point (
  asset_id text not null references asset(id) on delete cascade, point_id text not null,
  org_id text not null, created timestamptz not null, type text not null default '',
  backup_id text, backup_name text not null default '', job_id text, repository_id text,
  repository_name text not null default '', malware text, operations text[] not null default '{}',
  first_seen timestamptz not null default now(), primary key (asset_id, point_id));
create index if not exists recovery_point_org on recovery_point (org_id, created desc);
create table if not exists objective (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  rpo_hours integer not null check (rpo_hours > 0), rto_hours integer check (rto_hours > 0),
  unique (org_id, name));
create table if not exists objective_rule (
  org_id text not null references org(id) on delete cascade, scope text not null, value text not null default '',
  objective_id text not null references objective(id) on delete cascade, primary key (org_id, scope, value));
create table if not exists protection_day (
  asset_id text not null references asset(id) on delete cascade, org_id text not null, day date not null,
  state text not null, rpo_met boolean, primary key (asset_id, day));
create index if not exists protection_day_org on protection_day (org_id, day);
create table if not exists violation (
  id bigserial primary key, asset_id text not null references asset(id) on delete cascade, org_id text not null,
  started timestamptz not null default now(), ended timestamptz);
create unique index if not exists violation_open on violation (asset_id) where ended is null;
create table if not exists report_config (
  id text primary key, org_id text not null references org(id) on delete cascade, user_id text not null,
  name text not null, settings jsonb not null, unique (org_id, user_id, name));
create table if not exists report_schedule (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  template text not null, filters jsonb not null default '{}', frequency text not null, hour integer not null,
  day integer not null default 0, timezone text not null, format text not null, recipients text[] not null,
  enabled boolean not null default true, next_run timestamptz not null, created_by text not null);
create table if not exists report_delivery (
  id text primary key, schedule_id text not null references report_schedule(id) on delete cascade,
  org_id text not null, period text not null, status text not null, attempts integer not null default 0,
  error text, created_at timestamptz not null default now(), next_try timestamptz, sent_at timestamptz,
  unique (schedule_id, period));
create table if not exists discovery (
  agent_id text not null references agent(id) on delete cascade, org_id text not null, source text not null,
  complete boolean not null, problems jsonb not null default '[]', at timestamptz not null,
  primary key (agent_id, source));
