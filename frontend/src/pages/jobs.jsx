import { CirclePause, Copy, MoreHorizontal, Play, Power, RotateCcw, Square } from "lucide-react";
import { useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import { api, useResource } from "../api";
import { ago, PRODUCTS } from "../components/blocks";
import { ColumnMenu, ExportButton, Grid, useGridSettings } from "../components/grid";
import { Drawer, Facts, Figures, Heading, SavedViews, SearchBox, Section, Select, Tabs, Timeline, unique, View } from "../components/kit";
import { useSite } from "../components/shell";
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
export const Stale = () => <span title="The last read is too old to trust"><Pill state="stale" /></span>;
const keyOf = (j) => `${j.agent_id}|${j.source}|${j.job_id}`;
const target = ({ agent_id, source, job_id }) => ({ agent_id, source, job_id });
const seconds = (run) => run.started && run.ended ? (new Date(run.ended) - new Date(run.started)) / 1000 : null;
const duration = (s) => s == null ? "—" : s < 60 ? `${Math.round(s)}s` : s < 3600 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s` : `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;

function Progress({ value }) {
  return (
    <span className="flex items-center gap-2">
      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-raised" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
        <span className="block h-full bg-run" style={{ width: `${value}%` }} />
      </span>
      <span className="text-xs tabular-nums">{value}%</span>
    </span>
  );
}

function Run({ run, open }) {
  return (
    <details className="rounded-md border border-line" open={open}>
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2">
        <Pill state={run.state} /><span>{when(run.started)}</span>
        <span className="muted ml-auto text-xs tabular-nums">{run.state === "running" && run.progress != null ? `${run.progress}%` : duration(seconds(run))}</span>
      </summary>
      <div className="border-t border-line p-3">
        <Facts items={[["Run id", <code key="id" className="text-xs">{run.run_id}</code>], ["Vendor status", run.raw_status], ["Ended", run.ended && when(run.ended)], ["Message", run.message]]} />
      </div>
    </details>
  );
}

const COLUMNS = [
  { key: "name", label: "Job", width: 240, fixed: true, value: (j) => j.name.toLowerCase(), render: (j) => <span className="block truncate font-medium" title={j.name}>{j.name}</span>, text: (j) => j.name },
  { key: "state", label: "Status", width: 150, value: (j) => SEVERITY.indexOf(j.state), text: (j) => (j.stale ? `${STATE[j.state].label} (stale)` : STATE[j.state].label), render: (j) => <span className="flex items-center gap-1.5"><Pill state={j.state} />{j.stale && <Stale />}</span> },
  { key: "activity", label: "Progress / operation", width: 180, text: (j) => (j.operation ? `${j.operation.action}: ${j.operation.status}` : j.progress != null ? `${j.progress}%` : ""), render: (j) => j.operation ? <span className="text-xs">{j.operation.action}: <b>{j.operation.status}</b></span> : j.progress != null ? <Progress value={j.progress} /> : <span className="muted">—</span> },
  { key: "vendor", label: "Vendor", width: 110, value: (j) => j.source, render: (j) => PRODUCTS[j.source].label },
  { key: "type", label: "Type", width: 150, value: (j) => j.type, render: (j) => humanize(j.type) },
  { key: "workload", label: "Protected client", width: 140, value: (j) => j.workload, render: (j) => j.workload || <span className="muted">—</span> },
  { key: "agent", label: "Server (agent)", width: 150, value: (j) => j.agent, render: (j) => j.agent },
  { key: "site", label: "Site", width: 120, value: (j) => j.site, render: (j) => j.site || <span className="muted">Not set</span> },
  { key: "last_run", label: "Last run", width: 130, value: (j) => new Date(j.last_run ?? 0).getTime(), text: (j) => j.last_run ?? "", render: (j) => <span title={when(j.last_run)}>{ago(j.last_run)}</span> },
  { key: "message", label: "Vendor message", width: 240, text: (j) => j.message, render: (j) => <span className="muted" title={j.message ?? ""}>{j.message || "—"}</span> },
];

function Menu({ job, onAct, onOpen }) {
  const [open, setOpen] = useState(null);
  return (
    <>
      <button className="btn-icon !size-7" aria-label={`Actions for ${job.name}`} aria-expanded={!!open}
        onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setOpen({ top: Math.min(box.bottom + 4, innerHeight - 240), right: innerWidth - box.right }); }}>
        <MoreHorizontal className="size-4" />
      </button>
      {open && (
        <div onKeyDown={(e) => e.key === "Escape" && setOpen(null)}>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close menu" onClick={() => setOpen(null)} />
          <div role="menu" style={open} className="popover fixed z-30 w-52 p-1 text-left">
            <button role="menuitem" autoFocus className="menu-item" onClick={() => { setOpen(null); onOpen(job); }}>Investigate</button>
            {job.actions.map((action) => {
              const [label, Icon] = ACTIONS[action];
              return <button key={action} role="menuitem" className="menu-item" onClick={() => { setOpen(null); onAct(job, action); }}><Icon className="size-3.5" />{label}</button>;
            })}
            {!job.actions.length && <p className="muted px-2.5 py-1.5 text-xs">{job.stale ? "No operations while data is stale." : "No operations available."}</p>}
          </div>
        </div>
      )}
    </>
  );
}

const lineText = (l) => `${l.at ?? ""} ${l.status ?? ""} ${l.title ?? ""} ${l.description ?? ""}`.trim();

/** The vendor's log lines, exactly as received. */
function Logs({ runs }) {
  const withLogs = runs.filter((r) => r.logs.length);
  const [runId, setRunId] = useState("");
  const [query, setQuery] = useState("");
  const { toast } = useUi();
  const run = withLogs.find((r) => r.run_id === runId) ?? withLogs[0];
  if (!run) return <p className="muted">No log has been read for this job. Logs are collected for failed, warning and running runs, where the vendor offers them.</p>;
  const lines = run.logs.filter((l) => lineText(l).toLowerCase().includes(query.toLowerCase()));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <select className="input !w-auto" aria-label="Run" value={run.run_id} onChange={(e) => setRunId(e.target.value)}>
          {withLogs.map((r) => <option key={r.run_id} value={r.run_id}>{when(r.started)} · {STATE[r.state].label}</option>)}
        </select>
        <SearchBox label="Search this log" value={query} onChange={setQuery} />
        <button className="btn" onClick={() => navigator.clipboard.writeText(lines.map(lineText).join("\n")).then(() => toast("Log copied."))}><Copy className="size-4" />Copy {lines.length} lines</button>
      </div>
      <div className="rounded-md border border-line bg-canvas font-mono text-xs">
        {lines.map((l, i) => (
          <details key={i} className="border-b border-line last:border-0">
            <summary className="flex cursor-pointer gap-3 px-3 py-1.5">
              <span className="muted shrink-0">{l.at ? new Date(l.at).toLocaleTimeString() : ""}</span>
              <span className={`w-20 shrink-0 ${/fail|error/i.test(l.status) ? "text-bad" : /warn/i.test(l.status) ? "text-warn" : "text-ink-2"}`}>{l.status}</span>
              <span className="min-w-0 flex-1 break-words">{l.title}</span>
            </summary>
            <p className="muted px-3 pb-2 break-words whitespace-pre-wrap">{l.description || "No further detail from the vendor."}</p>
          </details>
        ))}
        {!lines.length && <p className="muted p-3">No line matches.</p>}
      </div>
    </div>
  );
}

function Related({ job }) {
  const resource = useResource("/infrastructure");
  if (!resource.data) return resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;
  const mine = resource.data.components.filter((c) => c.agent_id === job.agent_id && c.source === job.source);
  const linked = mine.filter((c) => (job.repository_id && c.component_id.endsWith(`:${job.repository_id}`)) || (job.workload && c.type === "client" && c.name === job.workload));
  if (!linked.length) return <p className="muted">The vendor data does not link this job to a repository or client.</p>;
  return (
    <ul className="divide-y divide-line rounded-md border border-line">
      {linked.map((c) => (
        <li key={c.component_id}>
          <Link className="flex items-center gap-3 px-3 py-2 hover:bg-raised" to={`/app/infrastructure?q=${encodeURIComponent(c.name)}`}>
            <span className="min-w-0 flex-1 truncate font-medium">{c.name}</span><span className="muted text-xs capitalize">{c.type}</span>
            <Pill state={c.status === "online" ? "online" : c.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Audit({ job }) {
  const resource = useResource("/audit");
  if (!resource.data) return resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;
  const events = resource.data.events.filter((e) => e.target.includes(job.name));
  if (!events.length) return <p className="muted">No audit entry names this job.</p>;
  return (
    <table className="table">
      <thead><tr><th>When</th><th>Who</th><th>Event</th><th>Outcome</th></tr></thead>
      <tbody>{events.map((e, i) => <tr key={i}><td>{when(e.at)}</td><td>{e.actor}</td><td><code className="text-xs">{e.action}</code></td><td>{e.outcome}<p className="muted text-xs">{e.detail}</p></td></tr>)}</tbody>
    </table>
  );
}

function JobDrawer({ job, admin, onClose, onAct }) {
  const resource = useResource(`/jobs/detail?${new URLSearchParams(target(job))}`, 5);
  const [tab, setTab] = useState("overview");
  const data = resource.data;
  const current = data?.job ?? job;
  const unavailable = Object.entries(data?.server?.capabilities ?? {}).filter(([key, c]) => c.status !== "available" && CAPABILITY[key]);
  const items = data?.runs.find((r) => r.items.length);
  const tabs = data && <Tabs value={tab} onChange={setTab} tabs={[["overview", "Overview"], ["runs", "Executions", data.runs.length], ["logs", "Logs"],
    ["workloads", "Workloads"], ["infrastructure", "Infrastructure"], ["operations", "Operations", data.operations.length], ...(admin ? [["audit", "Audit"]] : [])]} />;
  return (
    <Drawer title={job.name} onClose={onClose} tabs={tabs}
      subtitle={<><Pill state={current.state} />{current.stale && <Stale />}<span>{PRODUCTS[job.source].label} · {job.agent}{current.site ? ` · ${current.site}` : ""}</span></>}>
      {!data ? (resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />) : (
        <>
          {resource.error && <Notice tone="error">{resource.error} Showing the last data received.</Notice>}
          {current.stale && <Notice>This is the last known state, read {ago(current.synced_at)}. It may no longer be true.</Notice>}
          {tab === "overview" && (
            <>
              {current.actions.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {current.actions.map((action) => {
                    const [label, Icon, help] = ACTIONS[action];
                    return <button key={action} className="btn" title={help} onClick={() => onAct(current, action)}><Icon className="size-4" />{label}</button>;
                  })}
                </div>
              )}
              {current.message && <Section title="Vendor message"><p className="rounded-md border border-line bg-canvas p-3 font-mono text-xs break-words whitespace-pre-wrap">{current.message}</p></Section>}
              <Section title="Current state">
                <Facts items={[["Vendor status", current.raw_status], ["Progress", current.progress != null && <Progress value={current.progress} />], ["Last run", when(current.last_run)],
                  ["Last read", when(current.synced_at)]]} />
              </Section>
              <Section title="Configuration">
                <Facts items={[["Type", humanize(current.type)], ["Protected client", current.workload], ["Next run", current.next_run && when(current.next_run)],
                  ["Vendor id", <code key="id" className="text-xs">{current.job_id}</code>], ["API revision", data.server?.api_version]]} />
                <p className="muted mt-2 text-xs">Schedules, retention and selections are not collected yet. See them in {PRODUCTS[job.source].label}.</p>
              </Section>
              {unavailable.length > 0 && (
                <Section title="Restrictions">
                  <Facts items={unavailable.map(([key, c]) => [`${CAPABILITY[key]}${c.status === "unverified" ? " (unverified)" : ""}`, c.reason])} />
                </Section>
              )}
            </>
          )}
          {tab === "runs" && (
            <div className="space-y-2">
              {data.runs.map((run, i) => <Run key={run.run_id} run={run} open={i === 0} />)}
              {!data.runs.length && <p className="muted">No runs have been read for this job.</p>}
            </div>
          )}
          {tab === "logs" && <Logs runs={data.runs} />}
          {tab === "workloads" && (items ? (
            <Section title={`Objects in the run of ${when(items.started)}`}>
              <table className="table">
                <thead><tr><th>Object</th><th>Result</th><th>State</th><th>Vendor message</th></tr></thead>
                <tbody>{items.items.map((o, i) => <tr key={i}><td className="font-medium">{o.name}</td><td>{o.result}</td><td>{o.state}</td><td className="break-words">{o.message}</td></tr>)}</tbody>
              </table>
            </Section>
          ) : <Facts items={[["Protected client", current.workload || "Not reported"], ["Objects", "No per-object results have been read for this job."]]} />)}
          {tab === "infrastructure" && <Related job={current} />}
          {tab === "operations" && (
            <>
              {data.operations.map((op) => (
                <Section key={op.id} title={`${op.action} by ${op.requested_by}, ${when(op.created_at)}${op.approved_by ? `, approved by ${op.approved_by}` : ""}`}><Timeline operation={op} /></Section>
              ))}
              {!data.operations.length && <p className="muted">No operation has been requested from BackupWrap for this job.</p>}
            </>
          )}
          {tab === "audit" && <Audit job={current} />}
        </>
      )}
    </Drawer>
  );
}

export default function Jobs() {
  const resource = useResource("/jobs", 10);
  const { toast, confirm } = useUi();
  const [params, setParams] = useSearchParams();
  const me = useOutletContext();
  const { site } = useSite();
  const { open: wanted, ...query } = Object.fromEntries(params);
  const filters = { ...NONE, ...query };
  const setFilters = (next) => setParams(Object.fromEntries(Object.entries({ ...NONE, ...next }).filter(([, v]) => v)), { replace: true });
  const set = (key) => (value) => setFilters({ ...filters, [key]: value });
  const [settings, setSettings, defaults] = useGridSettings("jobs", { key: "state", direction: 1 }, ["type", "workload", "site", "message"]);
  const [selected, setSelected] = useState(new Set());
  const [chosenJob, setOpen] = useState(null);
  const linked = wanted && resource.data?.jobs.find((j) => keyOf(j) === wanted);
  const open = chosenJob ?? linked;
  const close = () => { setOpen(null); if (wanted) setFilters(filters); };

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
      const matching = jobs.filter((j) => (!site || j.site === site) && (!filters.vendor || j.source === filters.vendor) && (!filters.agent || j.agent === filters.agent)
        && (!filters.site || j.site === filters.site) && `${j.name} ${j.type} ${j.workload ?? ""} ${j.message ?? ""} ${j.job_id}`.toLowerCase().includes(q));
      const shown = matching.filter((j) => !filters.state || (filters.state === "stale" ? j.stale : j.state === filters.state && !j.stale));
      const chosen = shown.filter((j) => selected.has(keyOf(j)));
      const figure = (state, label, tone) => ({ label, tone, value: matching.filter((j) => (state === "stale" ? j.stale : j.state === state && !j.stale)).length,
        active: filters.state === state, onClick: () => set("state")(filters.state === state ? "" : state) });
      return (
        <div className="space-y-4">
          <Heading title="Job Center" note={`${site || "Every site"}, failures first. Updates every 10 seconds.`}>
            <SavedViews page="jobs" current={filters} onApply={setFilters} />
            <ExportButton name="jobs" columns={COLUMNS} rows={shown} />
            <ColumnMenu columns={COLUMNS} settings={settings} onChange={setSettings} defaults={defaults} />
          </Heading>
          {broken.map((b) => <Notice tone="error" key={b.agent + b.source}>{b.agent}: {b.source} could not be read{b.error_kind === "auth" ? " (sign-in refused)" : b.error_kind === "permission" ? " (permission denied)" : ""}. {b.error}</Notice>)}
          <Figures items={[figure("failed", "Failed", "bad"), figure("warning", "Warning", "warn"), figure("running", "Running"), figure("success", "Successful"), figure("stale", "Stale", "stale")]} />
          <section className="panel overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
              <SearchBox label="Search name, client, message or id" value={filters.q} onChange={set("q")} />
              <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={Object.entries(PRODUCTS).map(([k, p]) => [k, p.label])} />
              <Select label="Server" value={filters.agent} onChange={set("agent")} options={unique(jobs, (j) => j.agent)} />
              <Select label="Site" value={filters.site} onChange={set("site")} options={unique(jobs, (j) => j.site)} />
              <Select label="Status" value={filters.state} onChange={set("state")} options={[...SEVERITY.map((s) => [s, STATE[s].label]), ["stale", "Stale"]]} />
              {Object.values(filters).some(Boolean) && <button className="btn" onClick={() => setFilters(NONE)}>Clear</button>}
            </div>
            {can_operate && chosen.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-b border-line bg-raised px-3 py-2">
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
              empty={jobs.length ? "No jobs match these filters." : "No jobs yet. Connect a site agent under Site Agents."} />
          </section>
          {open && <JobDrawer key={keyOf(open)} job={open} admin={me.org.can.some((p) => p.startsWith("jobs.") && p !== "jobs.view")} onClose={close} onAct={act} />}
        </div>
      );
    }}</View>
  );
}
