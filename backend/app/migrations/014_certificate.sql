-- The certificate each backup server presented on its last verified connection, to warn before it expires.
alter table bw.server add column if not exists certificate jsonb;
