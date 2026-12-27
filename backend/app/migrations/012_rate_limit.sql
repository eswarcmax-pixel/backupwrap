-- Attempts counted in the database, so limits survive restarts and are shared by every process.
-- Not organization data: most attempts happen before anyone is signed in.
create table if not exists bw.rate_limit (key text not null, at timestamptz not null default now());
create index if not exists rate_limit_key on bw.rate_limit (key, at);
