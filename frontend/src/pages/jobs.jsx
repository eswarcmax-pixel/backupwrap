import { CirclePause, MoreHorizontal, Play, Power, RotateCcw, Square } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, useResource } from "../api";
import { ago, PRODUCTS } from "../components/blocks";
import { ColumnMenu, Grid, useGridSettings } from "../components/grid";
import { Drawer, Facts, Figures, Heading, SavedViews, SearchBox, Section, Select, unique, View } from "../components/kit";
import { Loading, Notice, Pill, STATE, useUi, when } from "../components/ui";

const ACTIONS = {
  retry: ["Retry", RotateCcw, "Runs the failed backup again."],
  start: ["Start", Play, "Starts a new backup (Commvault: an incremental)."],
  stop: ["Stop", Square, "Stops the run that is in progress."],
  enable: ["Enable", Power, "Lets the job run on its schedule again."],
  disable: ["Disable", CirclePause, "Stops the job running until it is enabled."],
};
const CAPABILITY = { suspend: "Suspend", resume: "Resume", logs: "Logs", stop: "Stop", retry: "Retry", enable: "Enable", disable: "Disable", history: "Run history", jobs: "Job list" };
const SEVERITY = Object.keys(STATE);
const NONE = { q: "", vendor: "", agent: "", site: "", state: "" };

export const humanize = (type) => type.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/^VSphere/, "vSphere");
export const Stale = () => <span className="rounded bg-orange-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-orange-700 dark:text-orange-300" title="The last read is too old to trust">Stale</span>;
const keyOf = (j) => `${j.agent_id}|${j.source}|${j.job_id}`;
const target = ({ agent_id, source, job_id }) => ({ agent_id, source, job_id });
const seconds = (run) => run.started && run.ended ? (new Date(run.ended) - new Date(run.started)) / 1000 : null;
const duration = (s) => s == null ? "—" : s < 60 ? `${Math.round(s)}s` : s < 3600 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s` : `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;

function Progress({ value }) {
  return (
    <span className="flex items-center gap-2">
      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
        <span className="block h-full bg-indigo-500" style={{ width: `${value}%` }} />
      </span>
      <span className="text-xs tabular-nums">{value}%</span>
    </span>
  );
}

const COLUMNS = [
  { key: "name", label: "Job", width: 240, fixed: true, value: (j) => j.name.toLowerCase(), render: (j) => <span className="block truncate font-medium" title={j.name}>{j.name}</span> },
  { key: "state", label: "Status", width: 150, value: (j) => SEVERITY.indexOf(j.state), render: (j) => <span className="flex items-center gap-1.5"><Pill state={j.state} />{j.stale && <Stale />}</span> },
  { key: "activity", label: "Progress / operation", width: 180, render: (j) => j.operation ? <span className="text-xs">{j.operation.action}: <b>{j.operation.status}</b></span> : j.progress != null ? <Progress value={j.progress} /> : <span className="muted">—</span> },
  { key: "vendor", label: "Vendor", width: 110, value: (j) => j.source, render: (j) => PRODUCTS[j.source].label },
  { key: "type", label: "Type", width: 150, value: (j) => j.type, render: (j) => humanize(j.type) },
  { key: "workload", label: "Protected client", width: 140, value: (j) => j.workload, render: (j) => j.workload || <span className="muted">—</span> },
  { key: "agent", label: "Server (agent)", width: 150, value: (j) => j.agent, render: (j) => j.agent },
  { key: "site", label: "Site", width: 120, value: (j) => j.site, render: (j) => j.site || <span className="muted">Not set</span> },
  { key: "last_run", label: "Last run", width: 130, value: (j) => new Date(j.last_run ?? 0).getTime(), render: (j) => <span title={when(j.last_run)}>{ago(j.last_run)}</span> },
  { key: "message", label: "Vendor message", width: 240, render: (j) => <span className="muted" title={j.message ?? ""}>{j.message || "—"}</span> },
];

function Menu({ job, onAct, onOpen }) {
  const [open, setOpen] = useState(null);
  return (
    <>
      <button className="btn btn-sm size-8 px-0" aria-label={`Actions for ${job.name}`} aria-expanded={!!open}
        onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setOpen({ top: Math.min(box.bottom + 4, innerHeight - 240), right: innerWidth - box.right }); }}>
        <MoreHorizontal className="size-4" />
      </button>
      {open && (
        <div onKeyDown={(e) => e.key === "Escape" && setOpen(null)}>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close menu" onClick={() => setOpen(null)} />
          <div role="menu" style={open} className="card fixed z-30 w-52 p-1 text-left shadow-xl">
            <button role="menuitem" autoFocus className="block w-full cursor-pointer rounded px-3 py-1.5 text-left hover:bg-slate-50 dark:hover:bg-slate-800" onClick={() => { setOpen(null); onOpen(job); }}>Details and history</button>
            {job.actions.map((action) => {
              const [label, Icon] = ACTIONS[action];
              return (
                <button key={action} role="menuitem" className="flex w-full cursor-pointer items-center gap-2 rounded px-3 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800"
                  onClick={() => { setOpen(null); onAct(job, action); }}><Icon className="size-3.5" />{label}</button>
              );
            })}
            {!job.actions.length && <p className="muted px-3 py-1.5 text-xs">{job.stale ? "No operations while data is stale." : "No operations available."}</p>}
          </div>
        </div>
      )}
    </>
  );
}

function Run({ run, open }) {
  return (
    <details className="rounded-lg border border-slate-200 dark:border-slate-800" open={open}>
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2">
        <Pill state={run.state} /><span>{when(run.started)}</span>
        <span className="muted ml-auto text-xs tabular-nums">{run.state === "running" && run.progress != null ? `${run.progress}%` : duration(seconds(run))}</span>
      </summary>
      <div className="space-y-3 border-t border-slate-200 p-3 text-xs dark:border-slate-800">
        <Facts items={[["Run id", <code key="id">{run.run_id}</code>], ["Vendor status", run.raw_status], ["Ended", run.ended && when(run.ended)], ["Message", run.message]]} />
        {run.items.length > 0 && (
          <div><p className="mb-1 font-semibold">Objects in this run</p>
            {run.items.map((item, i) => <p key={i} className="flex gap-2"><span className="min-w-32 font-medium">{item.name}</span><span>{item.result}</span><span className="muted">{item.message}</span></p>)}
          </div>
        )}
        {run.logs.length > 0 && (
          <div><p className="mb-1 font-semibold">Log</p>
            <ol className="space-y-0.5 font-mono">{run.logs.map((line, i) => <li key={i}><span className="muted">{line.at ? new Date(line.at).toLocaleTimeString() : ""}</span> {line.status} · {line.title} {line.description}</li>)}</ol>
          </div>
        )}
      </div>
    </details>
  );
}

function JobDrawer({ job, onClose, onAct }) {
  const resource = useResource(`/jobs/detail?${new URLSearchParams(target(job))}`, 5);
  const data = resource.data;
  const unavailable = Object.entries(data?.server?.capabilities ?? {}).filter(([key, c]) => c.status !== "available" && CAPABILITY[key]);
  return (
    <Drawer title={job.name} onClose={onClose}
      subtitle={<><Pill state={(data?.job ?? job).state} />{(data?.job ?? job).stale && <Stale />}<span>{PRODUCTS[job.source].label} · {job.agent}</span></>}>
      {!data ? (resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />) : (
        <>
          {data.job.stale && <Notice>This is the last known state, read {ago(data.job.synced_at)}. It may no longer be true.</Notice>}
          {data.job.actions.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {data.job.actions.map((action) => {
                const [label, Icon, help] = ACTIONS[action];
                return <button key={action} className="btn" title={help} onClick={() => onAct(data.job, action)}><Icon className="size-4" />{label}</button>;
              })}
            </div>
          )}
          <Section title="Job">
            <Facts items={[["Type", humanize(data.job.type)], ["Vendor status", data.job.raw_status], ["Protected client", data.job.workload], ["Site", data.job.site],
              ["Last run", when(data.job.last_run)], ["Next run", data.job.next_run && when(data.job.next_run)], ["Progress", data.job.progress != null && <Progress value={data.job.progress} />],
              ["Message", data.job.message], ["Vendor id", <code key="id" className="text-xs">{data.job.job_id}</code>], ["API revision", data.server?.api_version], ["Last read", when(data.job.synced_at)]]} />
          </Section>
          <Section title={`Run history (${data.runs.length})`}>
            <div className="space-y-2">{data.runs.map((run, i) => <Run key={run.run_id} run={run} open={i === 0 && run.state !== "success"} />)}</div>
            {!data.runs.length && <p className="muted">No runs have been read for this job.</p>}
          </Section>
          <Section title="Operations requested here">
            {data.operations.map((op) => (
              <div key={op.id} className="mb-3 rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800">
                <p className="font-semibold capitalize">{op.action} · {op.status} <span className="muted font-normal normal-case">by {op.requested_by}, {when(op.created_at)}</span></p>
                <ol className="mt-2 space-y-0.5">{op.events.map((e, i) => <li key={i} className="flex gap-2"><span className="muted w-20 shrink-0 tabular-nums">{new Date(e.at).toLocaleTimeString()}</span><span className="w-20 shrink-0 font-medium">{e.status}</span><span className="muted">{e.detail}</span></li>)}</ol>
              </div>
            ))}
            {!data.operations.length && <p className="muted">None.</p>}
          </Section>
          {unavailable.length > 0 && (
            <Section title={`What ${PRODUCTS[job.source].label} support does not cover`}>
              <Facts items={unavailable.map(([key, c]) => [`${CAPABILITY[key]}${c.status === "unverified" ? " (unverified)" : ""}`, c.reason])} />
            </Section>
          )}
        </>
      )}
    </Drawer>
  );
}

export default function Jobs() {
  const resource = useResource("/jobs", 10);
  const { toast, confirm } = useUi();
  const [params, setParams] = useSearchParams();
  const filters = { ...NONE, ...Object.fromEntries(params) };
  const setFilters = (next) => setParams(Object.fromEntries(Object.entries({ ...NONE, ...next }).filter(([, v]) => v)), { replace: true });
  const set = (key) => (value) => setFilters({ ...filters, [key]: value });
  const [settings, setSettings, defaults] = useGridSettings("jobs", { key: "state", direction: 1 }, ["type", "workload", "site", "message"]);
  const [selected, setSelected] = useState(new Set());
  const [open, setOpen] = useState(null);

  async function act(job, action) {
    const [verb, , help] = ACTIONS[action];
    if (!await confirm({ title: `${verb} this job?`, body: `${job.name} at ${job.agent}. ${help}`, action: verb, danger: ["stop", "disable"].includes(action) })) return;
    await api("/actions", { ...target(job), action }).then((reply) => toast(reply.message)).catch((e) => toast(e.message, false));
    resource.reload();
  }

  async function bulk(action, jobs) {
    const [verb, , help] = ACTIONS[action];
    if (!await confirm({ title: `${verb} ${jobs.length} ${jobs.length === 1 ? "job" : "jobs"}?`, body: `${jobs.slice(0, 5).map((j) => j.name).join(", ")}${jobs.length > 5 ? " and more" : ""}. ${help}`, action: verb, danger: ["stop", "disable"].includes(action) })) return;
    try {
      const { results } = await api("/actions/bulk", { action, jobs: jobs.map(target) });
      const failed = results.filter((r) => !r.ok);
      toast(`${verb}: ${results.length - failed.length} queued${failed.length ? `, ${failed.length} refused (${failed[0].error})` : ""}.`, !failed.length);
      setSelected(new Set());
    } catch (e) {
      toast(e.message, false);
    }
    resource.reload();
  }

  return (
    <View resource={resource}>{({ jobs, broken, can_operate }) => {
      const q = filters.q.toLowerCase();
      const matching = jobs.filter((j) => (!filters.vendor || j.source === filters.vendor) && (!filters.agent || j.agent === filters.agent)
        && (!filters.site || j.site === filters.site) && `${j.name} ${j.type} ${j.workload ?? ""} ${j.message ?? ""} ${j.job_id}`.toLowerCase().includes(q));
      const shown = matching.filter((j) => !filters.state || (filters.state === "stale" ? j.stale : j.state === filters.state && !j.stale));
      const chosen = shown.filter((j) => selected.has(keyOf(j)));
      const figure = (state, label, alert) => ({ label, alert, value: matching.filter((j) => (state === "stale" ? j.stale : j.state === state && !j.stale)).length,
        active: filters.state === state, onClick: () => set("state")(filters.state === state ? "" : state) });
      return (
        <div className="space-y-4">
          <Heading title="Job Center" note="Every job on every server, failures first. Updates every 10 seconds.">
            <SavedViews page="jobs" current={filters} onApply={setFilters} />
            <ColumnMenu columns={COLUMNS} settings={settings} onChange={setSettings} defaults={defaults} />
          </Heading>
          {broken.map((b) => <Notice tone="error" key={b.agent + b.source}>{b.agent}: {b.source} could not be read{b.error_kind === "auth" ? " (sign-in refused)" : b.error_kind === "permission" ? " (permission denied)" : ""}. {b.error}</Notice>)}
          <Figures items={[figure("failed", "Failed", true), figure("warning", "Warning"), figure("running", "Running"), figure("success", "Successful"), figure("stale", "Stale", true)]} />
          <section className="card overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-3 dark:border-slate-800">
              <SearchBox label="Search name, client, message or id" value={filters.q} onChange={set("q")} />
              <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={Object.entries(PRODUCTS).map(([k, p]) => [k, p.label])} />
              <Select label="Server" value={filters.agent} onChange={set("agent")} options={unique(jobs, (j) => j.agent)} />
              <Select label="Site" value={filters.site} onChange={set("site")} options={unique(jobs, (j) => j.site)} />
              <Select label="Status" value={filters.state} onChange={set("state")} options={[...SEVERITY.map((s) => [s, STATE[s].label]), ["stale", "Stale"]]} />
              {Object.values(filters).some(Boolean) && <button className="btn btn-sm h-9" onClick={() => setFilters(NONE)}>Clear</button>}
            </div>
            {can_operate && chosen.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-indigo-500/10 px-4 py-2 dark:border-slate-800">
                <span className="font-medium">{chosen.length} selected</span>
                {Object.entries(ACTIONS).map(([action, [label, Icon]]) => {
                  const able = chosen.filter((j) => j.actions.includes(action));
                  return able.length > 0 && <button key={action} className="btn btn-sm" onClick={() => bulk(action, able)}><Icon className="size-3.5" />{label} {able.length}</button>;
                })}
                <button className="link ml-auto cursor-pointer text-xs" onClick={() => setSelected(new Set())}>Clear selection</button>
              </div>
            )}
            <Grid columns={COLUMNS} rows={shown} rowKey={keyOf} settings={settings} onSettings={setSettings} onOpen={setOpen}
              selected={selected} onSelect={can_operate ? setSelected : undefined} actions={(job) => <Menu job={job} onAct={act} onOpen={setOpen} />}
              empty={jobs.length ? "No jobs match these filters." : "No jobs yet. Connect a site agent under Agents."} />
          </section>
          {open && <JobDrawer job={open} onClose={() => setOpen(null)} onAct={act} />}
        </div>
      );
    }}</View>
  );
}
