import { useState } from "react";
import { Link } from "react-router-dom";
import { useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { Drawer, Facts, Heading, SearchBox, Section, Timeline, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Pill, when } from "../components/ui";
import { actionLabel, PAGES } from "../terms";

const TONE = { completed: "success", failed: "failed", unknown: "unknown", expired: "disabled", running: "running", queued: "pending", dispatched: "pending", accepted: "pending" };
const OPEN = ["queued", "dispatched", "accepted", "running"];
const LABEL = { completed: "Completed", accepted: "Accepted by vendor", queued: "Queued", dispatched: "Dispatched", expired: "Expired", unknown: "Unknown outcome" };
export const OperationStatus = ({ status }) => <Pill state={TONE[status]} label={LABEL[status]} />;

function Operation({ operation, jobs, onClose }) {
  const job = jobs.find((j) => j.name === operation.job_name);
  const detail = useResource(job ? `/jobs/detail?${new URLSearchParams({ agent_id: job.agent_id, source: job.source, job_id: job.job_id })}` : "/activity", 5);
  const full = detail.data?.operations?.find((o) => o.id === operation.id);
  return (
    <Drawer title={`${actionLabel(operation.action, operation.source)} · ${operation.job_name}`} onClose={onClose} subtitle={<><OperationStatus status={operation.status} /><span>{when(operation.created_at)}</span></>}>
      <Facts items={[["Requested by", operation.requested_by], ["Result", operation.detail]]} />
      <Section title="Timeline">{full ? <Timeline operation={full} /> : <p className="muted">{job ? "Loading…" : "The job no longer exists, so its timeline cannot be shown."}</p>}</Section>
      {job && <Link className="btn" to={`/app/jobs?open=${encodeURIComponent(`${job.agent_id}|${job.source}|${job.job_id}`)}`}>Open the job</Link>}
    </Drawer>
  );
}

export default function Live() {
  const resource = useResource("/jobs", 5);
  const activity = useResource("/activity", 5);
  const { site } = useSite();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(null);
  return (
    <View resource={resource}>{(data) => {
      const jobs = data.jobs.filter((j) => !site || j.site === site);
      const running = jobs.filter((j) => j.state === "running");
      const names = new Set(jobs.map((j) => j.name));
      const operations = (activity.data?.actions ?? []).filter((o) => (!site || names.has(o.job_name))
        && `${o.job_name} ${o.action} ${o.requested_by} ${o.status}`.toLowerCase().includes(query.toLowerCase()));
      return (
        <>
          <Heading title={PAGES.running} note="Updates every 5 seconds. An accepted request is not a finished backup: it completes only when the server shows the result." />
          <Panel title="Running jobs" hint={`${running.length} now`} flush>
            <ul className="divide-y divide-line">
              {running.map((j) => (
                <li key={j.agent_id + j.source + j.job_id} className="flex flex-wrap items-center gap-3 px-4 py-2.5">
                  <Pill state={j.stale ? "stale" : "running"} />
                  <Link className="min-w-0 flex-1 truncate font-medium hover:text-accent" to={`/app/jobs?open=${encodeURIComponent(`${j.agent_id}|${j.source}|${j.job_id}`)}`}>{j.name}</Link>
                  <span className="muted text-xs">{PRODUCTS[j.source].label} · {j.agent} · started {ago(j.last_run)}</span>
                  <span className="flex w-44 items-center gap-2">
                    {j.progress == null ? <span className="muted text-xs">Progress not reported</span> : (
                      <><span className="h-1.5 flex-1 overflow-hidden rounded-full bg-raised" role="progressbar" aria-valuenow={j.progress} aria-valuemin={0} aria-valuemax={100}><span className="block h-full bg-run" style={{ width: `${j.progress}%` }} /></span><span className="text-xs tabular-nums">{j.progress}%</span></>
                    )}
                  </span>
                </li>
              ))}
              {!running.length && <li className="muted px-4 py-6 text-center">No job is running.</li>}
            </ul>
          </Panel>
          <Panel title="Operations" hint={`${operations.filter((o) => OPEN.includes(o.status)).length} in progress`} aside={<SearchBox label="Search operations" value={query} onChange={setQuery} />} flush>
            <div className="max-h-[60vh] overflow-auto">
              <table className="table">
                <thead className="sticky top-0"><tr><th>Status</th><th>Operation</th><th>Requested by</th><th>Requested</th><th>Result</th></tr></thead>
                <tbody>
                  {operations.map((o) => (
                    <tr key={o.id}>
                      <td><OperationStatus status={o.status} /></td>
                      <td><button className="link cursor-pointer text-left" onClick={() => setOpen(o)}>{actionLabel(o.action, o.source)} · {o.job_name}</button></td>
                      <td>{o.requested_by}</td><td title={when(o.created_at)}>{ago(o.created_at)}</td><td className="muted">{o.detail}</td>
                    </tr>
                  ))}
                  {!operations.length && <tr><td colSpan={5} className="muted !py-10 text-center">{activity.error || "No operations yet."}</td></tr>}
                </tbody>
              </table>
            </div>
          </Panel>
          <p className="sr-only" aria-live="polite">{operations[0] && `${actionLabel(operations[0].action, operations[0].source)} ${operations[0].job_name}: ${operations[0].status}`}</p>
          {open && <Operation key={open.id} operation={(activity.data?.actions ?? []).find((o) => o.id === open.id) ?? open} jobs={data.jobs} onClose={() => setOpen(null)} />}
        </>
      );
    }}</View>
  );
}
