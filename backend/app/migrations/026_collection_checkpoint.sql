-- Where reading a large server's details stopped, so the next sync carries on, and how far each category has got.
alter table bw.connection add column if not exists checkpoint jsonb;
alter table bw.resource_sync add column if not exists parents_read integer;
alter table bw.resource_sync add column if not exists parents_total integer;
