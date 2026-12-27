-- The vendor's own names for a job's parts (client, agent, backup set, subclient).
alter table job add column if not exists native jsonb not null default '{}';
