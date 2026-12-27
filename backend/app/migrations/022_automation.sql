-- Rules that retry or start a job after it fails. Off until the creator turns one on.
create table if not exists bw.automation_rule (
  id text primary key, org_id text not null references bw.org(id) on delete cascade, name text not null,
  trigger_state text not null, action text not null, vendor text not null default '', exclude text not null default '',
  cooldown_minutes integer not null, enabled boolean not null default false, owner_id text not null, owner text not null,
  created_at timestamptz not null default now());
create table if not exists bw.automation_run (
  rule_id text not null references bw.automation_rule(id) on delete cascade, org_id text not null,
  agent_id text not null, source text not null, job_id text not null, job_name text not null, run_id text not null,
  outcome text not null, at timestamptz not null default now(), primary key (rule_id, agent_id, source, job_id, run_id));

do $$
declare t text;
begin
  foreach t in array array['automation_rule', 'automation_run'] loop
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
