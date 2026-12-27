-- Guest file restore sessions opened through BackupWrap.
create table if not exists bw.file_restore (
  id text primary key, org_id text not null references bw.org(id) on delete cascade,
  agent_id text not null references bw.agent(id) on delete cascade, point_id text not null, machine text not null,
  session_id text not null, opened_by text not null, opened_at timestamptz not null default now(), closed_at timestamptz);

alter table bw.file_restore enable row level security;
alter table bw.file_restore force row level security;
drop policy if exists migrations on bw.file_restore;
create policy migrations on bw.file_restore to bw_migrator using (true);
drop policy if exists app on bw.file_restore;
create policy app on bw.file_restore to bw_app, bw_worker, bw_report using (true);
drop policy if exists one_org on bw.file_restore;
create policy one_org on bw.file_restore as restrictive to bw_app, bw_worker
  using (bw.system_work() or org_id = bw.current_org());
drop policy if exists only_org on bw.file_restore;
create policy only_org on bw.file_restore as restrictive to bw_scoped, bw_report using (org_id = bw.current_org());
drop policy if exists scoped on bw.file_restore;
create policy scoped on bw.file_restore to bw_scoped using (true);
