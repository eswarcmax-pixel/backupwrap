-- Organization isolation, denied by default.
--
-- Nothing in an organization's tables is visible to a running program until it says which organization it
-- works for (bw.org), or that it is doing named work that spans them (bw.system). The programs sign in as
-- bw_app or bw_worker, which own nothing and cannot bypass these rules. The tables belong to bw_migrator, and
-- the rules are forced on it too, with an explicit policy letting migrations through.
create or replace function bw.current_org() returns text language sql stable as
  $$ select coalesce(current_setting('bw.org', true), '') $$;
create or replace function bw.system_work() returns boolean language sql stable as
  $$ select coalesce(current_setting('bw.system', true), '') = 'on' $$;

grant usage on schema bw to bw_app, bw_worker, bw_scoped, bw_report;
grant select, insert, update, delete on all tables in schema bw to bw_app, bw_worker;
grant usage, select on all sequences in schema bw to bw_app, bw_worker;
alter default privileges in schema bw grant select, insert, update, delete on tables to bw_app, bw_worker, bw_scoped;
alter default privileges in schema bw grant usage, select on sequences to bw_app, bw_worker, bw_scoped;
revoke update, delete on bw.audit_event from bw_app, bw_worker, bw_scoped;
-- The worker never needs a password hash, a second-factor secret or a session token.
revoke all on bw.users, bw.session from bw_worker;
grant select (id, email, name) on bw.users to bw_worker;
revoke all on bw.migration from bw_app, bw_worker, bw_scoped;
-- Restricted reporting: read-only, a few tables, one organization at a time.
grant select on bw.job, bw.job_event, bw.execution, bw.asset, bw.component, bw.incident to bw_report;

-- The organization of a parent row, read past the row rules so that they cannot depend on each other.
do $$
declare t text;
begin
  foreach t in array array['access_policy', 'access_review', 'action_request', 'agent', 'approval', 'asset',
                           'connection', 'user_group'] loop
    execute format('create or replace function bw.org_of_%s(text) returns text language sql stable '
                   'security definer set search_path = bw as ''select org_id from bw.%I where id = $1''', t, t);
  end loop;
end $$;

do $$
declare t text; rule text;
begin
  for t, rule in
    select c.table_name, 'org_id = bw.current_org()' from information_schema.columns c
      where c.table_schema = 'bw' and c.column_name = 'org_id' and c.table_name <> 'session'  -- a session is a person's
    union all select * from (values
      ('org', 'id = bw.current_org()'),
      ('access_policy_version', 'bw.org_of_access_policy(policy_id) = bw.current_org()'),
      ('access_review_item', 'bw.org_of_access_review(review_id) = bw.current_org()'),
      ('approval_decision', 'bw.org_of_approval(approval_id) = bw.current_org()'),
      ('assignment', 'bw.org_of_asset(asset_id) = bw.current_org()'),
      ('connection_credential', 'bw.org_of_connection(connection_id) = bw.current_org()'),
      ('sync_log', 'bw.org_of_connection(connection_id) = bw.current_org()'),
      ('group_member', 'bw.org_of_user_group(group_id) = bw.current_org()'),
      ('operation_event', 'bw.org_of_action_request(request_id) = bw.current_org()'),
      ('source_status', 'bw.org_of_agent(agent_id) = bw.current_org()')) as other(a, b)
  loop
    execute format('alter table bw.%I enable row level security', t);
    execute format('alter table bw.%I force row level security', t);
    execute format('drop policy if exists migrations on bw.%I', t);
    execute format('create policy migrations on bw.%I to bw_migrator using (true)', t);
    execute format('drop policy if exists app on bw.%I', t);
    execute format('create policy app on bw.%I to bw_app, bw_worker, bw_report using (true)', t);
    -- Tables without a narrower rule for restricted users stay open to them, within their organization.
    if not exists (select 1 from pg_policies where schemaname = 'bw' and tablename = t and policyname = 'scoped') then
      execute format('drop policy if exists scoped_all on bw.%I', t);
      execute format('create policy scoped_all on bw.%I to bw_scoped using (true)', t);
    end if;
    execute format('drop policy if exists one_org on bw.%I', t);
    execute format('create policy one_org on bw.%I as restrictive to bw_app, bw_worker '
                   'using (bw.system_work() or %s)', t, rule);
    -- A restricted user and reporting have no way to widen themselves.
    execute format('drop policy if exists only_org on bw.%I', t);
    execute format('create policy only_org on bw.%I as restrictive to bw_scoped, bw_report using (%s)', t, rule);
  end loop;
end $$;
