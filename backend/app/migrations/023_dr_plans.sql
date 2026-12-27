-- Recovery plans (versioned runbooks of typed steps, never scripts), their drills, and the worker's heartbeat.
create table if not exists bw.dr_plan (
  id text primary key, org_id text not null references bw.org(id) on delete cascade, name text not null,
  description text not null default '', rpo_hours integer not null, rto_hours integer not null,
  version integer not null default 1, updated_at timestamptz not null default now(), unique (org_id, name));
create table if not exists bw.dr_plan_version (
  plan_id text not null references bw.dr_plan(id) on delete cascade, org_id text not null, version integer not null,
  steps jsonb not null, by_email text not null, at timestamptz not null default now(), primary key (plan_id, version));
create table if not exists bw.dr_drill (
  id bigserial primary key, plan_id text not null references bw.dr_plan(id) on delete cascade, org_id text not null,
  version integer not null, kind text not null, result text not null, minutes integer, note text not null default '',
  findings jsonb not null default '[]', by_email text not null, at timestamptz not null default now());

do $$
declare t text;
begin
  foreach t in array array['dr_plan', 'dr_plan_version', 'dr_drill'] loop
    execute format('alter table bw.%I enable row level security', t);
    execute format('alter table bw.%I force row level security', t);
    execute format('drop policy if exists migrations on bw.%I', t);
    execute format('create policy migrations on bw.%I to bw_migrator using (true)', t);
    execute format('drop policy if exists app on bw.%I', t);
    execute format('create policy app on bw.%I to bw_app, bw_worker, bw_report using (true)', t);
    execute format('drop policy if exists one_org on bw.%I', t);
    execute format('create policy one_org on bw.%I as restrictive to bw_app, bw_worker '
                   'using (bw.system_work() or org_id = bw.current_org())', t);
    execute format('drop policy if exists only_org on bw.%I', t);
    execute format('create policy only_org on bw.%I as restrictive to bw_scoped, bw_report '
                   'using (org_id = bw.current_org())', t);
    execute format('drop policy if exists scoped on bw.%I', t);
    execute format('create policy scoped on bw.%I to bw_scoped using (true)', t);
  end loop;
end $$;

grant usage on sequence bw.dr_drill_id_seq to bw_app, bw_worker, bw_scoped;

-- Holds no organization's data: only when a background process last went round its loop.
create table if not exists bw.heartbeat (name text primary key, at timestamptz not null);
