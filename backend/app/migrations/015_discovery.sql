-- How the last collection of each category of each server went, so one that fails is not hidden by those that work.
create table if not exists bw.resource_sync (
  agent_id text not null references bw.agent(id) on delete cascade, org_id text not null, source text not null,
  category text not null, ok boolean not null, complete boolean not null default true,
  found integer not null default 0, added integer not null default 0, removed integer not null default 0,
  seconds real, requests integer, error text, error_kind text,
  at timestamptz not null default now(), last_success timestamptz,
  primary key (agent_id, source, category));

-- The same rules as every organization table (011_isolation), and the restricted-user rule of inventory_sync.
alter table bw.resource_sync enable row level security;
alter table bw.resource_sync force row level security;
drop policy if exists migrations on bw.resource_sync;
create policy migrations on bw.resource_sync to bw_migrator using (true);
drop policy if exists app on bw.resource_sync;
create policy app on bw.resource_sync to bw_app, bw_worker, bw_report using (true);
drop policy if exists scoped on bw.resource_sync;
create policy scoped on bw.resource_sync to bw_scoped using (bw.scope_has('bw.servers', agent_id || ':' || source));
drop policy if exists one_org on bw.resource_sync;
create policy one_org on bw.resource_sync as restrictive to bw_app, bw_worker
  using (bw.system_work() or org_id = bw.current_org());
drop policy if exists only_org on bw.resource_sync;
create policy only_org on bw.resource_sync as restrictive to bw_scoped, bw_report using (org_id = bw.current_org());
