"""Fill the local demo organization with two weeks of MADE-UP job results, so the charts can be judged.

    python backend/seed_history.py

Replaces the history of the organization behind the local admin@backup.local login only.
"""

import subprocess
from pathlib import Path

SQL = """
set search_path = bw;
begin;
select setseed(0.42);
delete from job_event where org_id in (select m.org_id from member m join users u on u.id = m.user_id where u.email = 'admin@backup.local');
insert into job_event (org_id, agent_id, source, job_id, name, state, last_run, at)
select org_id, agent_id, source, job_id, name,
       case when roll < 0.08 then 'failed' when roll < 0.18 then 'warning' else 'success' end, ran, ran
from (
  select j.org_id, j.agent_id, j.source, j.job_id, j.name, random() as roll,
         now() - make_interval(days => d, mins => (random() * 90)::int) as ran
  from job j
  cross join generate_series(13, 1, -1) as d
  where j.org_id in (select m.org_id from member m join users u on u.id = m.user_id where u.email = 'admin@backup.local')
  order by ran
) past;
-- Today matches what the job list shows right now.
insert into job_event (org_id, agent_id, source, job_id, name, state, last_run)
select j.org_id, j.agent_id, j.source, j.job_id, j.name, j.state, j.last_run
from job j where j.org_id in (select m.org_id from member m join users u on u.id = m.user_id where u.email = 'admin@backup.local');
commit;
select count(*) as entries from job_event where org_id in (select m.org_id from member m join users u on u.id = m.user_id where u.email = 'admin@backup.local');
"""

subprocess.run(["docker", "compose", "exec", "-T", "db", "psql", "-U", "backupwrap", "-v", "ON_ERROR_STOP=1"],
               input=SQL, text=True, check=True, cwd=Path(__file__).resolve().parents[1])
