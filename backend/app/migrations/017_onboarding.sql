-- Requests to protect workloads, their templates, and the virtual infrastructure they are chosen from.
alter table bw.action_request add column if not exists payload jsonb not null default '{}';

create table if not exists bw.inventory_object (
  agent_id text not null references bw.agent(id) on delete cascade, org_id text not null, source text not null,
  host text not null, name text not null, type text not null, object_id text not null default '',
  seen timestamptz not null default now(), primary key (agent_id, source, host, type, name, object_id));

create table if not exists bw.onboarding_request (
  id text primary key, org_id text not null references bw.org(id) on delete cascade,
  connection_id text not null references bw.connection(id) on delete cascade, settings jsonb not null,
  action_id text references bw.action_request(id) on delete set null, submitted boolean not null default false,
  created_by text not null, created_at timestamptz not null default now(), updated_at timestamptz not null default now());

-- Every saved version is kept: that is the template's history. A template never holds a credential.
create table if not exists bw.onboarding_template (
  org_id text not null references bw.org(id) on delete cascade, name text not null, version integer not null,
  settings jsonb not null, saved_by text not null, saved_at timestamptz not null default now(),
  primary key (org_id, name, version));

do $$
declare t text;
begin
  foreach t in array array['inventory_object', 'onboarding_request', 'onboarding_template'] loop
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
  end loop;
end $$;

-- A restricted user sees only what belongs to servers in their scope.
drop policy if exists scoped on bw.inventory_object;
create policy scoped on bw.inventory_object to bw_scoped using (bw.scope_has('bw.servers', agent_id || ':' || source));
drop policy if exists scoped on bw.onboarding_request;
create policy scoped on bw.onboarding_request to bw_scoped using (true);
drop policy if exists scoped on bw.onboarding_template;
create policy scoped on bw.onboarding_template to bw_scoped using (true);
