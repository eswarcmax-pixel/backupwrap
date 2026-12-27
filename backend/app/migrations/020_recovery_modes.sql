-- Recovery and failover are each their own mode.
alter table bw.connection add column if not exists allow_recovery boolean not null default false;
alter table bw.connection add column if not exists allow_failover boolean not null default false;
