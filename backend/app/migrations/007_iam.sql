-- Identity and access management. Existing owner/admin/member rows keep their meaning (member.role).
alter table member add column if not exists status text not null default 'active';
alter table member add column if not exists department text not null default '';
alter table member add column if not exists team text not null default '';
alter table member add column if not exists clearance integer not null default 0;

alter table session add column if not exists id text not null default substr(md5(random()::text || clock_timestamp()::text), 1, 24);
alter table session add column if not exists created_at timestamptz not null default now();
alter table session add column if not exists auth_at timestamptz not null default now();
alter table session add column if not exists mfa boolean not null default false;
alter table session add column if not exists ip text not null default '';
alter table session add column if not exists agent text not null default '';
alter table session add column if not exists last_seen timestamptz not null default now();

create table if not exists org_security (
  org_id text primary key references org(id) on delete cascade,
  require_mfa boolean not null default false,
  session_hours integer not null default 168 check (session_hours between 1 and 168));

create table if not exists user_group (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  description text not null default '', unique (org_id, name));
create table if not exists group_member (
  group_id text not null references user_group(id) on delete cascade,
  member_id text not null references member(id) on delete cascade, primary key (group_id, member_id));
create table if not exists custom_role (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  description text not null default '', permissions text[] not null, unique (org_id, name));
create table if not exists role_assignment (
  id text primary key, org_id text not null references org(id) on delete cascade,
  principal_type text not null check (principal_type in ('user', 'group', 'service')), principal_id text not null,
  role text not null, scope_type text not null check (scope_type in ('org', 'site', 'server', 'workload')),
  scope_id text not null default '', expires_at timestamptz, created_by text not null,
  created_at timestamptz not null default now(), unique (org_id, principal_type, principal_id, role, scope_type, scope_id));
create table if not exists resource_attribute (
  org_id text not null references org(id) on delete cascade, resource_type text not null, resource_id text not null,
  environment text not null default '', tags text[] not null default '{}',
  primary key (org_id, resource_type, resource_id));
create table if not exists access_policy (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  status text not null default 'draft', version integer not null default 1, document jsonb not null,
  updated_at timestamptz not null default now(), unique (org_id, name));
create table if not exists access_policy_version (
  policy_id text not null references access_policy(id) on delete cascade, version integer not null,
  name text not null, document jsonb not null, author text not null, at timestamptz not null default now(),
  activated_by text, activated_at timestamptz, primary key (policy_id, version));
create table if not exists approval (
  id text primary key, org_id text not null references org(id) on delete cascade, kind text not null,
  permission text not null, payload jsonb not null, digest text not null, summary text not null,
  requester_type text not null, requester_id text not null, requester text not null,
  context jsonb not null default '{}', justification text not null default '', ticket text not null default '', steps integer not null,
  status text not null default 'pending', result text not null default '',
  created_at timestamptz not null default now(), expires_at timestamptz not null);
create unique index if not exists approval_open on approval (org_id, digest, requester_id) where status = 'pending';
create table if not exists approval_decision (
  approval_id text not null references approval(id) on delete cascade, approver_id text not null,
  approver text not null, approved boolean not null, comment text not null default '',
  at timestamptz not null default now(), primary key (approval_id, approver_id));
create table if not exists service_account (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  token_hash text unique, expires_at timestamptz, revoked_at timestamptz, last_used timestamptz,
  last_ip text not null default '', created_by text not null, created_at timestamptz not null default now(),
  unique (org_id, name));
create table if not exists access_review (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  created_by text not null, created_at timestamptz not null default now(), completed_at timestamptz);
create table if not exists access_review_item (
  id text primary key, review_id text not null references access_review(id) on delete cascade,
  kind text not null, reference text not null, principal text not null, detail text not null,
  decision text, decided_by text, decided_at timestamptz);
alter table action_request add column if not exists requester_type text not null default 'user';
alter table action_request add column if not exists requester_id text not null default '';
alter table action_request add column if not exists approved_by text not null default '';
alter table action_request add column if not exists requester_context jsonb not null default '{}';

-- Audit history can be added to, never changed. (Deleting a whole organization still removes its history.)
create or replace function audit_is_append_only() returns trigger language plpgsql as $$
begin
  if tg_op = 'DELETE' and not exists (select 1 from bw.org where id = old.org_id) then return old; end if;
  raise exception 'audit history cannot be changed';
end $$;
drop trigger if exists audit_append_only on audit_event;
create trigger audit_append_only before update or delete on audit_event
  for each row execute function audit_is_append_only();

-- Rows a restricted user may touch. The application switches to this role for their requests, so every
-- query (lists, counts, reports, exports) is filtered by the database itself.
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'bw_scoped') then create role bw_scoped nologin; end if;
  execute format('grant bw_scoped to %I', current_user);
end $$;
grant usage on schema bw to bw_scoped;
grant select, insert, update, delete on all tables in schema bw to bw_scoped;
grant usage, select on all sequences in schema bw to bw_scoped;
alter default privileges in schema bw grant select, insert, update, delete on tables to bw_scoped;
alter default privileges in schema bw grant usage, select on sequences to bw_scoped;

create or replace function scope_has(setting text, value text) returns boolean language sql stable as
  $$ select value = any(string_to_array(coalesce(current_setting(setting, true), ''), ',')) $$;

do $$
declare t text; rule text;
begin
  for t, rule in values
    ('agent', $r$bw.scope_has('bw.agents', id)$r$),
    ('server', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('source_status', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('component', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('health_event', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('capacity_snapshot', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('inventory_sync', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('discovery', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('workload', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('job_event', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('job', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('execution', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('action_request', $r$bw.scope_has('bw.servers', agent_id || ':' || source)$r$),
    ('incident', $r$bw.scope_has('bw.servers', agent_id || ':' || source)
                    or (source is null and bw.scope_has('bw.agents', agent_id))
                    or bw.scope_has('bw.assets', substr(component_id, 7))$r$),
    ('maintenance_window', $r$agent_id is null or bw.scope_has('bw.agents', agent_id)$r$),
    ('connection', $r$bw.scope_has('bw.servers', data_agent_id || ':' || vendor)$r$),
    ('asset', $r$bw.scope_has('bw.assets', id)$r$),
    ('assignment', $r$bw.scope_has('bw.assets', asset_id)$r$),
    ('recovery_point', $r$bw.scope_has('bw.assets', asset_id)$r$),
    ('protection_day', $r$bw.scope_has('bw.assets', asset_id)$r$),
    ('violation', $r$bw.scope_has('bw.assets', asset_id)$r$)
  loop
    execute format('alter table bw.%I enable row level security', t);
    execute format('drop policy if exists scoped on bw.%I', t);
    execute format('create policy scoped on bw.%I to bw_scoped using (%s)', t, rule);
  end loop;
end $$;
