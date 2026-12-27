-- Phase 2: infrastructure inventory, capacity history, incidents, maintenance windows.
create table if not exists component (
  agent_id text not null references agent(id) on delete cascade, org_id text not null, source text not null,
  component_id text not null, type text not null, name text not null, status text not null,
  raw_status text not null default '', meta jsonb not null default '{}', links jsonb not null default '[]',
  total_bytes bigint, free_bytes bigint, backup_bytes bigint, vendor_capacity jsonb,
  present boolean not null default true, first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(), primary key (agent_id, source, component_id));
create index if not exists component_org on component (org_id);

create table if not exists health_event (
  id bigserial primary key, org_id text not null references org(id) on delete cascade, agent_id text not null,
  source text not null, component_id text not null, status text not null, raw_status text not null default '',
  at timestamptz not null default now());
create index if not exists health_event_component on health_event (agent_id, source, component_id, at);

-- At most one observation an hour per resource.
create table if not exists capacity_snapshot (
  agent_id text not null references agent(id) on delete cascade, org_id text not null, source text not null,
  component_id text not null, hour timestamptz not null, total_bytes bigint not null, free_bytes bigint not null,
  backup_bytes bigint, primary key (agent_id, source, component_id, hour));
create index if not exists capacity_snapshot_org on capacity_snapshot (org_id, hour);

create table if not exists inventory_sync (
  id bigserial primary key, agent_id text not null references agent(id) on delete cascade, org_id text not null,
  source text not null, ok boolean not null, components integer not null default 0,
  problems jsonb not null default '[]', at timestamptz not null default now());
create index if not exists inventory_sync_agent on inventory_sync (agent_id, source, at);

create table if not exists incident (
  id text primary key, org_id text not null references org(id) on delete cascade, key text not null,
  kind text not null, severity text not null, title text not null, detail text not null default '',
  agent_id text, source text, component_id text,
  opened_at timestamptz not null default now(), last_seen timestamptz not null default now(),
  acknowledged_at timestamptz, acknowledged_by text, resolved_at timestamptz, resolved_by text,
  notified_at timestamptz, escalated_at timestamptz);
create unique index if not exists incident_open on incident (org_id, key) where resolved_at is null;

create table if not exists maintenance_window (
  id text primary key, org_id text not null references org(id) on delete cascade, agent_id text,
  component_id text, starts_at timestamptz not null, ends_at timestamptz not null, reason text not null,
  created_by text not null);

create table if not exists storage_setting (
  org_id text primary key references org(id) on delete cascade, warning_percent integer not null default 80,
  critical_percent integer not null default 90, forecast_days integer not null default 30,
  escalate_hours integer not null default 4);
