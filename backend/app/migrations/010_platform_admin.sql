-- Who may decide what this server connects to. On an existing install that is the first account made.
alter table users add column if not exists platform_admin boolean not null default false;
update users set platform_admin = true where id = (select id from users order by created_at, id limit 1)
  and not exists (select 1 from users where platform_admin);
