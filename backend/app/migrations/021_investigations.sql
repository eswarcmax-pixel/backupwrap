-- BackupWrap's investigation record beside a vendor security event. Notes are only ever added.
create table if not exists bw.investigation (
  agent_id text not null references bw.agent(id) on delete cascade, org_id text not null, component_id text not null,
  state text not null, assignee text not null default '', primary key (agent_id, component_id));
create table if not exists bw.investigation_note (
  id bigserial primary key, agent_id text not null references bw.agent(id) on delete cascade, org_id text not null,
  component_id text not null, state text not null, assignee text not null, note text not null,
  by_email text not null, at timestamptz not null default now());

do $$
declare t text;
begin
  foreach t in array array['investigation', 'investigation_note'] loop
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
    execute format('create policy scoped on bw.%I to bw_scoped using (exists (select 1 from bw.component c '
                   'where c.agent_id = %I.agent_id and c.component_id = %I.component_id))', t, t, t);
  end loop;
end $$;

grant usage on sequence bw.investigation_note_id_seq to bw_app, bw_worker, bw_scoped;
