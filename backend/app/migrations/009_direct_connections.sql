-- Direct connections: an organization's own collector, and credentials encrypted with a key kept outside
-- the database.
alter table agent add column if not exists direct boolean not null default false;
create unique index if not exists agent_direct on agent (org_id) where direct;
alter table connection add column if not exists console_url text not null default '';
alter table connection add column if not exists sync_requested timestamptz;
create table if not exists connection_credential (
  connection_id text primary key references connection(id) on delete cascade,
  origin text not null, method text not null, username text not null default '', ca_pem text not null default '',
  sealed bytea not null, updated_at timestamptz not null default now());
-- Restricted users' queries run as this role; they never need to read a credential.
revoke all on connection_credential from bw_scoped;
