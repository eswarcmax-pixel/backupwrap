import { CirclePause, Copy, CopyPlus, DatabaseBackup, MoreHorizontal, Pause, Play, Power, RotateCcw, Square, StepForward } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useNavigate, useOutletContext, useSearchParams } from "react-router-dom";
import { componentPath, executionPath, jobPath } from "../paths";
import { api, useResource } from "../api";
import { ago, PRODUCTS } from "../components/blocks";
import { ColumnMenu, ExportButton, Grid, useGridSettings } from "../components/grid";
import { Drawer, Facts, Figures, Heading, SavedViews, SearchBox, Section, Select, Tabs, Timeline, unique, useTab, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Loading, Notice, Pill, STATE, useUi, when } from "../components/ui";
import { actionEffect, actionFor, actionLabel, actionRisk, componentName, PAGES, term } from "../terms";

const ICONS = { retry: RotateCcw, start: Play, stop: Square, enable: Power, disable: CirclePause, full: DatabaseBackup, suspend: Pause, resume: StepForward, clone: CopyPlus };
const CAPABILITY = { logs: "Logs", stop: "Stop", retry: "Retry", enable: "Enable", disable: "Disable", history: "Job history", jobs: "Job list" };
const SEVERITY = Object.keys(STATE);
const NONE = { q: "", vendor: "", agent: "", site: "", state: "", view: "", group: "" };
/** Saved as part of the filters. A view for a kind of job appears only when such a job exists. */
const VIEWS = [
  ["", "All jobs"], ["active", "Active", (j) => !j.stale && j.state === "running"], ["failed", "Failed", (j) => !j.stale && j.state === "failed"],
  ["warning", "Warning", (j) => !j.stale && j.state === "warning"], ["disabled", "Disabled", (j) => j.state === "disabled"],
  ["queued", "Queued operations", (j) => ["queued", "dispatched"].includes(j.operation?.status)], ["scheduled", "Scheduled", (j) => !!j.next_run],
  ["copy", "Backup copy", (j) => /copy/i.test(j.type) && !/aux/i.test(j.type), true], ["replication", "Replication", (j) => /replica/i.test(j.type), true],
  ["aux", "Auxiliary copy", (j) => /aux/i.test(j.type), true], ["admin", "Administrative", (j) => /admin|configuration|rescan|maintenance|aging|report/i.test(j.type), true],
];
const GROUPS = { server: ["Backup server", (j) => j.agent], status: ["Status", (j) => STATE[j.state].label], type: ["Type", (j) => humanize(j.type) || "Not reported"],
  workload: ["Client / workload", (j) => j.workload || "Not linked"] };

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

function Run({ run, open, vendor }) {
  return (
    <details className="rounded-md border border-line" open={open}>
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2">
        <Pill state={run.state} /><span>{when(run.started)}</span>
        <span className="muted ml-auto text-xs tabular-nums">{run.state === "running" && run.progress != null ? `${run.progress}%` : duration(seconds(run))}</span>
      </summary>
      <div className="border-t border-line p-3">
        <Facts items={[[term("job_run_id", vendor), <code key="id" className="text-xs">{run.run_id}</code>], [term("vendor_status", vendor), run.raw_status], ["Ended", run.ended && when(run.ended)], [term("vendor_message", vendor), run.message]]} />
      </div>
    </details>
  );
}

const COLUMNS = [
  { key: "name", label: "Name", width: 240, fixed: true, value: (j) => j.name.toLowerCase(), render: (j) => <Link className="link block truncate font-medium" title={j.name} to={jobPath(j)} onClick={(e) => e.stopPropagation()}>{j.name}</Link>, text: (j) => j.name },
  { key: "state", label: "Status", width: 150, value: (j) => SEVERITY.indexOf(j.state), text: (j) => (j.stale ? `${STATE[j.state].label} (stale)` : STATE[j.state].label), render: (j) => <span className="flex items-center gap-1.5"><Pill state={j.state} />{j.stale && <Stale />}</span> },
  { key: "raw_status", label: "Vendor status", width: 170, value: (j) => j.raw_status, render: (j) => <span className="muted">{j.raw_status}</span> },
  { key: "activity", label: "Progress / operation", width: 180, text: (j) => (j.operation ? `${actionLabel(j.operation.action, j.source)}: ${j.operation.status}` : j.progress != null ? `${j.progress}%` : ""), render: (j) => j.operation ? <span className="text-xs">{actionLabel(j.operation.action, j.source)}: <b>{j.operation.status}</b></span> : j.progress != null ? <Progress value={j.progress} /> : <span className="muted">—</span> },
  { key: "vendor", label: "Vendor", width: 110, value: (j) => j.source, render: (j) => PRODUCTS[j.source].label },
  { key: "type", label: "Type", width: 150, value: (j) => j.type, render: (j) => humanize(j.type) },
  { key: "workload", label: "Client / Workload", width: 140, value: (j) => j.workload, render: (j) => j.workload || <span className="muted">—</span> },
  { key: "agent", label: "Backup server", width: 150, value: (j) => j.agent, render: (j) => j.agent },
  { key: "site", label: "Site", width: 120, value: (j) => j.site, render: (j) => j.site || <span className="muted">Not set</span> },
  { key: "last_run", label: "Last run", width: 130, value: (j) => new Date(j.last_run ?? 0).getTime(), text: (j) => j.last_run ?? "", render: (j) => <span title={when(j.last_run)}>{ago(j.last_run)}</span> },
  { key: "message", label: "Vendor message", width: 240, text: (j) => j.message, render: (j) => <span className="muted" title={j.message ?? ""}>{j.message || "—"}</span> },
];

function Menu({ job, onAct, onOpen }) {
  const [open, setOpen] = useState(null);
  return (
    <>
      <button className="btn-icon !size-7" aria-label={`Actions for ${job.name}`} aria-expanded={!!open}
        onClick={(e) => { const box = e.currentTarget.getBoundingClientRect(); setOpen({ top: Math.min(box.bottom + 4, innerHeight - 330), right: innerWidth - box.right }); }}>
        <MoreHorizontal className="size-4" />
      </button>
      {open && (
        <div onKeyDown={(e) => e.key === "Escape" && setOpen(null)}>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close menu" onClick={() => setOpen(null)} />
          <div role="menu" style={open} className="popover fixed z-30 w-52 p-1 text-left">
            <button role="menuitem" autoFocus className="menu-item" onClick={() => { setOpen(null); onOpen(job); }}>Investigate</button>
            {job.actions.map((action) => {
              const Icon = ICONS[action];
              return <button key={action} role="menuitem" className="menu-item" title={actionEffect(action, job.source)} onClick={() => { setOpen(null); onAct(job, action); }}><Icon className="size-3.5" />{actionLabel(action, job.source)}</button>;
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

export const LogLines = ({ logs }) => (
  <pre className="max-h-96 overflow-auto rounded-md border border-line bg-canvas p-3 font-mono text-xs break-words whitespace-pre-wrap">{logs.map(lineText).join("\n")}</pre>
);

function Related({ job }) {
  const ask = (more) => `/infrastructure/list?${new URLSearchParams({ agent_id: job.agent_id, vendor: job.source, size: 50, ...more })}`;
  const stores = useResource(ask({ q: job.repository_id ? `:${job.repository_id}` : "-none-" }));
  const clients = useResource(ask({ q: job.workload || "-none-", type: "client" }));
  const error = stores.error || clients.error;
  if (!stores.data || !clients.data) return error ? <Notice tone="error">{error}</Notice> : <Loading />;
  const linked = [...stores.data.rows.filter((c) => job.repository_id && c.component_id.endsWith(`:${job.repository_id}`)),
    ...clients.data.rows.filter((c) => c.name === job.workload)];
  if (!linked.length) return <p className="muted">The vendor data does not link this job to a repository or client.</p>;
  return (
    <ul className="divide-y divide-line rounded-md border border-line">
      {linked.map((c) => (
        <li key={c.component_id}>
          <Link className="flex items-center gap-3 px-3 py-2 hover:bg-raised" to={componentPath(c)}>
            <span className="min-w-0 flex-1 truncate font-medium">{c.name}</span><span className="muted text-xs">{componentName(c.type, c.source)}</span>
            <Pill state={c.status === "online" ? "online" : c.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Audit({ job }) {
  const resource = useResource(`/audit?${new URLSearchParams({ resource: `job:${job.agent_id}:${job.source}:${job.job_id}`, name: job.name })}`);
  if (!resource.data) return resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;
  const { events } = resource.data;
  if (!events.length) return <p className="muted">No audit entry for this job.</p>;
  return (
    <table className="table">
      <thead><tr><th>When</th><th>Who</th><th>Event</th><th>Outcome</th></tr></thead>
      <tbody>{events.map((e, i) => <tr key={i}><td>{when(e.at)}</td><td>{e.actor}</td><td><code className="text-xs">{e.action}</code></td><td>{e.outcome}<p className="muted text-xs">{e.detail}</p></td></tr>)}</tbody>
    </table>
  );
}

export function JobDrawer({ job, admin, onClose, onAct }) {
  const resource = useResource(`/jobs/detail?${new URLSearchParams(target(job))}`, 5);
  const [tab, setTab] = useTab("overview");
  const data = resource.data;
  const current = data?.job ?? job;
  const unavailable = Object.entries(data?.server?.capabilities ?? {}).filter(([key, c]) => c.status !== "available" && CAPABILITY[key]);
  const items = data?.runs.find((r) => r.items.length);
  const vendor = job.source;
  const native = Object.entries(current.native ?? {});
  const tabs = data && <Tabs value={tab} onChange={setTab} tabs={[["overview", "Overview"], ["runs", term("job_runs", vendor), data.runs.length], ["logs", "Logs"],
    ["workloads", "Workloads"], ["infrastructure", "Infrastructure"], ["operations", "Operations", data.operations.length], ...(admin ? [["audit", "Audit"]] : [])]} />;
  return (
    <Drawer title={current.name ?? "Job"} onClose={onClose} tabs={tabs}
      subtitle={data && <><Pill state={current.state} />{current.stale && <Stale />}<span>{PRODUCTS[job.source].label} · {current.agent}{current.site ? ` · ${current.site}` : ""}</span></>}>
      {!data ? (resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />) : (
        <>
          {resource.error && <Notice tone="error">{resource.error} Showing the last data received.</Notice>}
          {current.stale && <Notice>This is the last known state, read {ago(current.synced_at)}. It may no longer be true.</Notice>}
          {tab === "overview" && (
            <>
              {current.actions.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {current.actions.map((action) => {
                    const Icon = ICONS[action];
                    return <button key={action} className="btn" title={actionEffect(action, vendor)} onClick={() => onAct(current, action)}><Icon className="size-4" />{actionLabel(action, vendor)}</button>;
                  })}
                </div>
              )}
              {current.message && <Section title={term("vendor_message", vendor)}><p className="rounded-md border border-line bg-canvas p-3 font-mono text-xs break-words whitespace-pre-wrap">{current.message}</p></Section>}
              <Section title="Current state">
                <Facts items={[[term("vendor_status", vendor), current.raw_status], ["Progress", current.progress != null && <Progress value={current.progress} />], ["Last run", when(current.last_run)],
                  ["Last read", when(current.synced_at)]]} />
              </Section>
              <Section title={`${PRODUCTS[vendor].label} ${term("job", vendor).toLowerCase()}`}>
                {native.length > 0 && <Facts items={native.map(([key, value]) => [term(key, vendor), value])} />}
                <Facts items={[["Type", humanize(current.type)], ...(current.native?.client ? [] : [[term("protected_workload", vendor), current.workload]]), ["Next run", current.next_run && when(current.next_run)],
                  ["Vendor id", <code key="id" className="text-xs">{current.job_id}</code>], ["API revision", data.server?.api_version]]} />
                <p className="muted mt-2 text-xs">Schedules, retention and selections are not collected yet. See them in {PRODUCTS[job.source].label}.</p>
              </Section>
              {unavailable.length > 0 && (
                <Section title="Restrictions">
                  <Facts items={unavailable.map(([key, c]) => [`${key in ICONS ? actionLabel(key, vendor) : CAPABILITY[key]}${c.status === "unverified" ? " (unverified)" : ""}`, c.reason])} />
                </Section>
              )}
            </>
          )}
          {tab === "runs" && (
            <div className="space-y-2">
              {data.runs.map((run, i) => (
                <div key={run.run_id}>
                  <Run run={run} open={i === 0} vendor={vendor} />
                  <Link className="link text-xs" to={executionPath(current, run.run_id)}>Open this run</Link>
                </div>
              ))}
              {!data.runs.length && <p className="muted">No runs have been read for this job.</p>}
            </div>
          )}
          {tab === "logs" && <Logs runs={data.runs} />}
          {tab === "workloads" && (items ? (
            <Section title={`Objects in the run of ${when(items.started)}`}>
              <table className="table">
                <thead><tr><th>Object</th><th>Result</th><th>State</th><th>{term("vendor_message", vendor)}</th></tr></thead>
                <tbody>{items.items.map((o, i) => <tr key={i}><td className="font-medium">{o.name}</td><td>{o.result}</td><td>{o.state}</td><td className="break-words">{o.message}</td></tr>)}</tbody>
              </table>
            </Section>
          ) : <Facts items={[[term("protected_workload", vendor), current.workload || "Not reported"], ["Objects", "No per-object results have been read for this job."]]} />)}
          {tab === "infrastructure" && <Related job={current} />}
          {tab === "operations" && (
            <>
              {data.operations.map((op) => (
                <Section key={op.id} title={`${actionLabel(op.action, vendor)} by ${op.requested_by}, ${when(op.created_at)}${op.approved_by ? `, approved by ${op.approved_by}` : ""}`}><Timeline operation={op} /></Section>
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

/** Ask, request, report. Shared by the list and the job's own page. */
export function useJobActions(reload) {
  const { toast, confirm } = useUi();
  const act = async (job, action) => {
    const { label, effect, danger } = actionFor(action, [job.source]);
    if (!await confirm({ title: `${label}: ${job.name}?`, body: `On ${job.agent}. ${effect} Risk: ${actionRisk(action).toLowerCase()}.`, action: label, danger })) return;
    await api("/actions", { ...target(job), action }).then((reply) => toast(reply.message)).catch((e) => toast(e.message, false));
    reload?.();
  };
  return { act };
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
  const [settings, setSettings, defaults] = useGridSettings("jobs", { key: "state", direction: 1 }, ["type", "workload", "site", "message", "raw_status"]);
  const [selected, setSelected] = useState(new Set());

  const { act } = useJobActions(resource.reload);
  const navigate = useNavigate();

  async function bulk(action, jobs) {
    const { label, effect, danger } = actionFor(action, jobs.map((j) => j.source));
    if (!await confirm({ title: `${label} for ${jobs.length} ${jobs.length === 1 ? "job" : "jobs"}?`, body: `${jobs.slice(0, 5).map((j) => j.name).join(", ")}${jobs.length > 5 ? " and more" : ""}. ${effect}`, action: label, danger })) return;
    try {
      const { results } = await api("/actions/bulk", { action, jobs: jobs.map(target) });
      const failed = results.filter((r) => !r.ok);
      toast(`${label}: ${results.length - failed.length} queued${failed.length ? `, ${failed.length} refused (${failed[0].error})` : ""}.`, !failed.length);
      setSelected(new Set());
    } catch (e) {
      toast(e.message, false);
    }
    resource.reload();
  }

  const open = (job) => navigate(jobPath(job));
  if (wanted) {
    const [agent_id, source, ...rest] = wanted.split("|");
    return <Navigate to={jobPath({ agent_id, source, job_id: rest.join("|") })} replace />;
  }

  return (
    <View resource={resource}>{({ jobs, broken, can_operate }) => {
      const q = filters.q.toLowerCase();
      const matching = jobs.filter((j) => (!site || j.site === site) && (!filters.vendor || j.source === filters.vendor) && (!filters.agent || j.agent === filters.agent)
        && (!filters.site || j.site === filters.site) && `${j.name} ${j.type} ${j.workload ?? ""} ${j.message ?? ""} ${j.job_id}`.toLowerCase().includes(q));
      const inView = VIEWS.find(([key]) => key === filters.view)?.[2];
      const shown = matching.filter((j) => (!inView || inView(j)) && (!filters.state || (filters.state === "stale" ? j.stale : j.state === filters.state && !j.stale)));
      const views = VIEWS.filter(([key, , match, optional]) => !optional || filters.view === key || jobs.some(match))
        .map(([key, label, match]) => [key, label, match ? matching.filter(match).length : matching.length]);
      const columns = filters.vendor ? COLUMNS.map((c) => (c.key === "name" ? { ...c, label: term("job", filters.vendor) } : c.key === "workload" ? { ...c, label: term("protected_workload", filters.vendor) } : c)) : COLUMNS;
      const grouped = GROUPS[filters.group] ? Object.entries(Object.groupBy(shown, GROUPS[filters.group][1])).sort() : [["", shown]];
      const chosen = shown.filter((j) => selected.has(keyOf(j)));
      const figure = (state, label, tone) => ({ label, tone, value: matching.filter((j) => (state === "stale" ? j.stale : j.state === state && !j.stale)).length,
        active: filters.state === state, onClick: () => set("state")(filters.state === state ? "" : state) });
      return (
        <div className="space-y-4">
          <Heading title={PAGES.jobs} note={`${site || "Every site"}, failures first. Updates every 10 seconds.`}>
            <SavedViews page="jobs" current={filters} onApply={setFilters} />
            <ExportButton name="jobs" columns={COLUMNS} rows={shown} />
            <ColumnMenu columns={COLUMNS} settings={settings} onChange={setSettings} defaults={defaults} />
          </Heading>
          {broken.map((b) => <Notice tone="error" key={b.agent + b.source}>{b.agent}: {b.source} could not be read{b.error_kind === "auth" ? " (sign-in refused)" : b.error_kind === "permission" ? " (permission denied)" : ""}. {b.error}</Notice>)}
          <Figures items={[figure("failed", "Failed", "bad"), figure("warning", "Warning", "warn"), figure("running", "Running"), figure("success", "Successful"), figure("stale", "Stale", "stale")]} />
          <Tabs value={filters.view} onChange={set("view")} tabs={views} />
          <section className="panel overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
              <SearchBox label="Search name, client, message or id" value={filters.q} onChange={set("q")} />
              <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={Object.entries(PRODUCTS).map(([k, p]) => [k, p.label])} />
              <Select label="Server" value={filters.agent} onChange={set("agent")} options={unique(jobs, (j) => j.agent)} />
              <Select label="Site" value={filters.site} onChange={set("site")} options={unique(jobs, (j) => j.site)} />
              <Select label="Status" value={filters.state} onChange={set("state")} options={[...SEVERITY.map((s) => [s, STATE[s].label]), ["stale", "Stale"]]} />
              <Select label="Group by" value={filters.group} onChange={set("group")} options={Object.entries(GROUPS).map(([k, g]) => [k, g[0]])} />
              <Link className="link text-xs" to="/app/history">Job history</Link>
              {Object.values(filters).some(Boolean) && <button className="btn" onClick={() => setFilters(NONE)}>Clear</button>}
            </div>
            {can_operate && chosen.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-b border-line bg-raised px-3 py-2">
                <span className="font-medium">{chosen.length} selected</span>
                {Object.entries(ICONS).map(([action, Icon]) => {
                  const able = chosen.filter((j) => j.actions.includes(action));
                  return able.length > 0 && <button key={action} className="btn btn-sm" onClick={() => bulk(action, able)}><Icon className="size-3.5" />{actionFor(action, able.map((j) => j.source)).label} {able.length}</button>;
                })}
                <button className="link ml-auto cursor-pointer text-xs" onClick={() => setSelected(new Set())}>Clear selection</button>
              </div>
            )}
            {grouped.map(([name, rows]) => (
              <div key={name}>
                {name && <h2 className="border-y border-line bg-raised px-3 py-1.5 font-semibold">{name} <span className="muted text-xs font-normal">{rows.length}</span></h2>}
                <Grid columns={columns} rows={rows} rowKey={keyOf} settings={settings} onSettings={setSettings} onOpen={open}
                  selected={selected} onSelect={can_operate ? setSelected : undefined} actions={(job) => <Menu job={job} onAct={act} onOpen={open} />}
                  empty={jobs.length ? "No jobs match these filters." : `No jobs yet. Add a backup server under ${PAGES.servers}.`} />
              </div>
            ))}
          </section>
        </div>
      );
    }}</View>
  );
}
