-- What each job is set to do, as last read, and every change seen between two reads.
create table if not exists bw.job_config (
  agent_id text not null references bw.agent(id) on delete cascade, org_id text not null, source text not null,
  job_id text not null, name text not null, type text not null, config jsonb not null,
  seen timestamptz not null default now(), primary key (agent_id, source, job_id));

-- origin: 'backupwrap' when an operation of ours changed this job shortly before, otherwise 'unknown'. A change is
-- never attributed to a person: the backup server's own audit is not read.
create table if not exists bw.job_config_change (
  id bigserial primary key, agent_id text not null references bw.agent(id) on delete cascade, org_id text not null,
  source text not null, job_id text not null, name text not null, noticed timestamptz not null default now(),
  origin text not null, fields jsonb not null);
create index if not exists job_config_change_job on bw.job_config_change (agent_id, source, job_id, noticed desc);

do $$
declare t text;
begin
  foreach t in array array['job_config', 'job_config_change'] loop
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
    execute format('create policy scoped on bw.%I to bw_scoped using (bw.scope_has(''bw.servers'', agent_id || '':'' || source))', t);
  end loop;
end $$;

grant usage on sequence bw.job_config_change_id_seq to bw_app, bw_worker, bw_scoped;
