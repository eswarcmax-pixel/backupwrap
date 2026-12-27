-- Changing what a backup server is configured to do is allowed separately from running its jobs.
alter table bw.connection add column if not exists allow_configuration boolean not null default false;
