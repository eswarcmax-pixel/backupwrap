-- Backup server connections added in the app. No secret is ever stored here.
-- Each one keeps its data under its own "agent" row (a child of the site agent that reads it), so several
-- servers of one vendor at a site do not collide. An adopted, previously file-configured server keeps the
-- site agent's own row, and with it its history.
alter table agent add column if not exists parent_id text references agent(id) on delete cascade;
create table if not exists connection (
  id text primary key, org_id text not null references org(id) on delete cascade,
  agent_id text not null references agent(id) on delete cascade,
  data_agent_id text not null references agent(id) on delete cascade,
  vendor text not null check (vendor in ('veeam', 'commvault')), name text not null,
  host text not null, port integer not null, path text not null default '',
  auth_method text not null, access_mode text not null default 'monitor', verify_tls boolean not null default true,
  paused boolean not null default false, adopted boolean not null default false, revision integer not null default 0,
  credential text not null default 'missing', simulator boolean not null default false,
  test_requested timestamptz, test_result jsonb, tested_at timestamptz,
  created_at timestamptz not null default now(), unique (org_id, name));
create index if not exists connection_agent on connection (agent_id);
create table if not exists sync_log (
  id bigserial primary key, connection_id text not null references connection(id) on delete cascade,
  at timestamptz not null default now(), ok boolean not null, detail text not null default '');
create index if not exists sync_log_connection on sync_log (connection_id, at desc);
