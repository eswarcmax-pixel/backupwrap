-- One attempt to carry out a recovery plan, step by step, by people.
create table if not exists bw.dr_run (
  id text primary key, org_id text not null references bw.org(id) on delete cascade,
  plan_id text not null references bw.dr_plan(id) on delete cascade, version integer not null, steps jsonb not null,
  results jsonb not null default '[]', status text not null default 'running', started_by text not null,
  started_at timestamptz not null default now(), ended_at timestamptz);
create unique index if not exists dr_run_one_open on bw.dr_run (plan_id) where status = 'running';

alter table bw.dr_run enable row level security;
alter table bw.dr_run force row level security;
drop policy if exists migrations on bw.dr_run;
create policy migrations on bw.dr_run to bw_migrator using (true);
drop policy if exists app on bw.dr_run;
create policy app on bw.dr_run to bw_app, bw_worker, bw_report using (true);
drop policy if exists one_org on bw.dr_run;
create policy one_org on bw.dr_run as restrictive to bw_app, bw_worker
  using (bw.system_work() or org_id = bw.current_org());
drop policy if exists only_org on bw.dr_run;
create policy only_org on bw.dr_run as restrictive to bw_scoped, bw_report using (org_id = bw.current_org());
drop policy if exists scoped on bw.dr_run;
create policy scoped on bw.dr_run to bw_scoped using (true);
