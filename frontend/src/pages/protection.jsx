import { TechnologyIcon, WithIcon } from "../components/icons";
import { Download, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useOutletContext, useSearchParams, Navigate, useNavigate } from "react-router-dom";
import { componentPath, jobPath, pointPath, workloadPath } from "../paths";
import { api, useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { ColumnMenu, ExportButton, Grid, useGridSettings } from "../components/grid";
import { Drawer, Facts, Figures, Heading, SavedViews, SearchBox, Section, Select, Tabs, unique, useTab, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Notice, Pill, useUi, when } from "../components/ui";
import { PAGES } from "../terms";

export const PROTECTION = {
  unprotected: ["failed", "Unprotected"], rpo_breached: ["critical", "RPO breached"], backup_failed: ["failed", "Backup failed"],
  no_recovery_point: ["failed", "No restore point"], disabled: ["disabled", "Protection disabled"], at_risk: ["warning", "At risk"],
  stale: ["stale", "Stale"], unknown: ["unknown", "Unknown"], healthy: ["success", "Healthy"],
};
export const ProtectionState = ({ state }) => <Pill state={PROTECTION[state][0]} label={PROTECTION[state][1]} />;
export const percent = (value) => (value == null ? "—" : `${value}%`);
const CRITICALITY = ["critical", "high", "standard", "low"];
const AT_RISK = ["unprotected", "rpo_breached", "backup_failed", "no_recovery_point", "disabled", "at_risk"];
const vendor = (a) => (a.agent_id ? PRODUCTS[a.source].label : "Imported");
const age = (at) => (at ? ago(at) : "—");
/** Only from what the backup software says the workload is; anything it does not say stays "Type not reported". */
const category = (a) => {
  const what = `${a.kind} ${a.platform}`.toLowerCase();
  if (/physical/.test(what)) return "Physical servers";
  if (/\bvm\b|virtual machine/.test(what)) return "Virtual machines";
  if (/sql|oracle|database|postgres|mysql|db2|sap/.test(what)) return "Databases";
  if (/file share|\bnas\b|smb|nfs|unstructured/.test(what)) return "NAS and file shares";
  return a.kind === "Client computer" || !a.kind ? "Type not reported" : "Other";
};

const COLUMNS = [
  { key: "name", label: "Workload", width: 200, fixed: true, value: (a) => a.name, render: (a) => <Link className="link font-medium" title={a.name} to={workloadPath(a.id)} onClick={(e) => e.stopPropagation()}>{a.name}</Link> },
  { key: "state", label: "Protection", width: 160, value: (a) => Object.keys(PROTECTION).indexOf(a.state), text: (a) => PROTECTION[a.state][1], render: (a) => <ProtectionState state={a.state} /> },
  { key: "criticality", label: "Criticality", width: 110, value: (a) => CRITICALITY.indexOf(a.criticality), text: (a) => a.criticality, render: (a) => <span className="capitalize">{a.criticality}</span> },
  { key: "kind", label: "Type", width: 130, value: (a) => a.kind, render: (a) => <WithIcon icon={<TechnologyIcon value={a.platform} />}>{a.kind || "—"}</WithIcon> },
  { key: "category", label: "Category", width: 150, value: category, render: category },
  { key: "vendor", label: "Vendor", width: 110, value: vendor, render: vendor },
  { key: "site", label: "Site", width: 120, value: (a) => a.site, render: (a) => a.site || "—" },
  { key: "server", label: "Backup server", width: 140, value: (a) => a.agent, render: (a) => a.agent || "—" },
  { key: "policy", label: "Jobs", width: 190, value: (a) => a.jobs.join(", "), render: (a) => <span title={a.jobs.join(", ")}>{a.jobs.join(", ") || "None"}</span> },
  { key: "last_success", label: "Last successful backup", width: 170, value: (a) => a.last_success, render: (a) => <span title={when(a.last_success)}>{age(a.last_success)}</span> },
  { key: "latest_point", label: "Newest restore point", width: 170, value: (a) => a.latest_point, render: (a) => <span title={when(a.latest_point)}>{a.points_collected ? (a.latest_point ? when(a.latest_point) : "None") : "Not collected"}</span> },
  { key: "age", label: "Backup age", width: 120, value: (a) => (a.latest_point ? Date.now() - new Date(a.latest_point) : null), text: (a) => age(a.latest_point), render: (a) => age(a.latest_point) },
  { key: "rpo", label: "RPO", width: 80, value: (a) => a.rpo_hours, render: (a) => (a.rpo_hours ? `${a.rpo_hours} h` : "—") },
  { key: "freshness", label: "Read", width: 120, value: (a) => a.last_seen, render: (a) => <span title={when(a.last_seen)}>{ago(a.last_seen)}</span> },
];

export default function Protection() {
  const resource = useResource("/protection", 30);
  return <View resource={resource}>{(data) => <Inventory data={data} reload={resource.reload} />}</View>;
}

function Inventory({ data, reload }) {
  const me = useAdmin();
  const { site } = useSite();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState("workloads");
  const [filters, setFilters] = useState({ q: "", state: "", vendor: "", kind: "", category: "", criticality: "" });
  const [selected, setSelected] = useState(new Set());
  const [settings, setSettings, defaults] = useGridSettings("protection", { key: "state", direction: 1 }, ["server", "freshness", "age"]);
  const set = (key) => (value) => setFilters((f) => ({ ...f, [key]: value }));
  const all = data.assets.filter((a) => !a.linked_to && (!site || a.site === site));
  const rows = all.filter((a) =>
    (!filters.q || `${a.name} ${a.kind} ${a.owner} ${a.jobs.join(" ")}`.toLowerCase().includes(filters.q.toLowerCase())) &&
    (!filters.state || (filters.state === "attention" ? AT_RISK.includes(a.state) : filters.state === "unknowns" ? ["unknown", "stale"].includes(a.state) : a.state === filters.state)) &&
    (!filters.vendor || vendor(a) === filters.vendor) && (!filters.kind || a.kind === filters.kind) && (!filters.category || category(a) === filters.category) && (!filters.criticality || a.criticality === filters.criticality));
  const count = (...states) => all.filter((a) => states.includes(a.state)).length;
  const summary = site ? data.breakdowns.site.find((s) => s.name === site) : data.summary;
  const toggle = (state) => () => { setTab("workloads"); set("state")(filters.state === state ? "" : state); };
  const navigate = useNavigate();
  if (params.get("open")) return <Navigate to={workloadPath(params.get("open"))} replace />;

  return (
    <>
      <Heading title={PAGES.workloads} note={`${all.length} workloads${site ? ` at ${site}` : ""}. States are calculated from what your backup servers report.`}>
        <SavedViews page="protection" current={filters} onApply={(f) => setFilters(f)} />
        <ExportButton name="protection" columns={COLUMNS} rows={selected.size ? rows.filter((a) => selected.has(a.id)) : rows} />
        <ExcelButton />
        <ColumnMenu columns={COLUMNS} settings={settings} onChange={setSettings} defaults={defaults} />
      </Heading>
      {data.discovery.flatMap((d) => d.problems.map((p) => <Notice key={d.agent + p} tone="warning">{d.agent}: {p}</Notice>))}
      <Figures items={[
        { label: "Coverage", value: percent(summary?.coverage), note: `${summary?.protected ?? 0} protected` },
        { label: "Unprotected", value: count("unprotected"), note: "confirmed", tone: "bad", onClick: toggle("unprotected"), active: filters.state === "unprotected" },
        { label: "Need attention", value: count(...AT_RISK), tone: "warn", onClick: toggle("attention"), active: filters.state === "attention" },
        { label: "RPO breached", value: count("rpo_breached"), tone: "bad", onClick: toggle("rpo_breached"), active: filters.state === "rpo_breached" },
        { label: "Unknown or stale", value: count("unknown", "stale"), onClick: toggle("unknowns"), active: filters.state === "unknowns" },
      ]} />
      <Tabs value={tab} onChange={setTab} tabs={[["workloads", "Workloads", rows.length], ["breakdown", "Breakdown"], ["objectives", "Objectives", data.objectives.length], ["sources", "Inventory sources"]]} />
      {tab === "workloads" && (
        <div className="panel">
          <div className="flex flex-wrap gap-2 border-b border-line p-3">
            <SearchBox value={filters.q} onChange={set("q")} label="Search name, type, job or owner" />
            <Select label="Protection" value={filters.state} onChange={set("state")} options={[["attention", "Needs attention"], ["unknowns", "Unknown or stale"], ...Object.entries(PROTECTION).map(([k, v]) => [k, v[1]])]} />
            <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={unique(all, vendor)} />
            <Select label="Type" value={filters.kind} onChange={set("kind")} options={unique(all, (a) => a.kind)} />
            <Select label="Category" value={filters.category} onChange={set("category")} options={unique(all, category)} />
            <Select label="Criticality" value={filters.criticality} onChange={set("criticality")} options={CRITICALITY.map((c) => [c, c])} />
          </div>
          {selected.size > 0 && me && <Bulk ids={[...selected]} data={data} done={() => { setSelected(new Set()); reload(); }} />}
          <Grid columns={COLUMNS} rows={rows} rowKey={(a) => a.id} settings={settings} onSettings={setSettings} selected={selected} onSelect={setSelected}
            onOpen={(a) => navigate(workloadPath(a.id))} empty={all.length ? "No workload matches these filters." : "No workload has been discovered yet. Add a backup server."} />
        </div>
      )}
      {tab === "breakdown" && <Breakdown data={data} />}
      {tab === "objectives" && <Objectives data={data} reload={reload} />}
      {tab === "sources" && <Sources data={data} reload={reload} />}
    </>
  );
}

/** Whether the person can change things; the server enforces it either way. */
const useAdmin = () => !!useOutletContext()?.org?.can.includes("workloads.manage");

function ExcelButton() {
  const { toast } = useUi();
  const today = new Date().toISOString().slice(0, 10);
  return (
    <button className="btn" title="The full protection status report as a spreadsheet"
      onClick={() => downloadReport({ template: "protection", first: today, last: today }, "xlsx").catch((e) => toast(e.message, false))}>
      <Download className="size-4" />Excel
    </button>
  );
}

export async function downloadReport(body, format) {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const response = await fetch(`/api/report-center/export?format=${format}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tz, filters: {}, ...body }) });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || "Export failed.");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = `backupwrap-${body.template}-${body.first}.${format}`;
  link.click();
  URL.revokeObjectURL(link.href);
}

function Bulk({ ids, data, done }) {
  const { toast } = useUi();
  const [criticality, setCriticality] = useState("");
  const [objective, setObjective] = useState("");
  const run = async () => {
    try {
      for (const id of ids) {
        if (criticality) await api(`/protection/assets/${id}`, { criticality }, "PUT");
        if (objective) await api("/objective-rules", { scope: "asset", value: id, objective_id: objective }, "PUT");
      }
      toast(`Updated ${ids.length} workloads.`);
      done();
    } catch (e) { toast(e.message, false); }
  };
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-raised px-3 py-2 text-[13px]">
      <span className="font-medium">{ids.length} selected</span>
      <select className="input !w-auto" aria-label="Set criticality" value={criticality} onChange={(e) => setCriticality(e.target.value)}>
        <option value="">Criticality: keep</option>{CRITICALITY.map((c) => <option key={c} value={c}>{c}</option>)}
      </select>
      <select className="input !w-auto" aria-label="Set objective" value={objective} onChange={(e) => setObjective(e.target.value)}>
        <option value="">Objective: keep</option>{data.objectives.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
      <button className="btn btn-sm btn-primary" disabled={!criticality && !objective} onClick={run}>Apply</button>
    </div>
  );
}

export function BreakdownTable({ title, rows, label = (n) => n }) {
  return (
    <Panel title={title} flush>
      <div className="overflow-x-auto">
        <table className="table">
          <thead><tr><th>Name</th><th>Workloads</th><th>Coverage</th><th>RPO compliance</th><th>Need attention</th><th>Unknown</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name}><td className="font-medium">{label(r.name)}</td><td className="tabular-nums">{r.workloads}</td>
                <td><Meter value={r.coverage} /></td><td><Meter value={r.rpo_compliance} /></td>
                <td className="tabular-nums">{r.at_risk}</td><td className="tabular-nums">{r.unknown}</td></tr>
            ))}
            {!rows.length && <tr><td colSpan={6} className="muted !py-6 text-center">No workloads.</td></tr>}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

const Meter = ({ value }) => (
  <span className="flex items-center gap-2">
    <span className="h-1.5 w-20 overflow-hidden rounded-full bg-raised" aria-hidden="true">
      {value != null && <span className="block h-full rounded-full bg-accent-fill" style={{ width: `${value}%` }} />}
    </span>
    <span className="tabular-nums">{percent(value)}</span>
  </span>
);

function Breakdown({ data }) {
  return (
    <div className="space-y-4">
      {data.duplicates.length > 0 && <Notice tone="warning">Seen on more than one backup server, possibly the same machine: {data.duplicates.join(", ")}. They are counted separately.</Notice>}
      <div className="grid gap-4 xl:grid-cols-2">
        <BreakdownTable title="By vendor" rows={data.breakdowns.source} label={(n) => PRODUCTS[n]?.label ?? "Imported"} />
        <BreakdownTable title="By site" rows={data.breakdowns.site} />
        <BreakdownTable title="By type" rows={data.breakdowns.kind} />
        <BreakdownTable title="By criticality" rows={data.breakdowns.criticality} />
      </div>
      <Panel title="How these are calculated">
        <Facts items={[["Coverage", data.definitions.coverage], ["RPO compliance", data.definitions.rpo_compliance], ["Unprotected", data.definitions.unprotected], ["Unknown", data.definitions.unknown]]} />
      </Panel>
    </div>
  );
}

const SCOPES = [["default", "Organization default"], ["site", "Site"], ["kind", "Workload type"], ["criticality", "Criticality"], ["asset", "One workload"]];

function Objectives({ data, reload }) {
  const admin = useAdmin();
  const { toast, confirm } = useUi();
  const [form, setForm] = useState({ name: "", rpo_hours: "24", rto_hours: "" });
  const [rule, setRule] = useState({ scope: "default", value: "", objective_id: "" });
  const run = (action, message) => action.then(() => { reload(); message && toast(message); }).catch((e) => toast(e.message, false));
  const choices = {
    site: data.sites.map((s) => [s.id, s.name]), kind: unique(data.assets, (a) => a.kind), criticality: CRITICALITY.map((c) => [c, c]),
    asset: data.assets.filter((a) => !a.linked_to).map((a) => [a.id, a.name]), default: [],
  };
  const named = (r) => (r.scope === "default" ? "Everything else" : (choices[r.scope].find(([k]) => k === r.value)?.[1] ?? r.value));
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <Panel title="SLA objectives" hint="BackupWrap's targets. Vendor schedules and retention are never changed." flush>
        <table className="table">
          <thead><tr><th>Name</th><th>RPO</th><th>Target RTO</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {data.objectives.map((o) => (
              <tr key={o.id}><td className="font-medium">{o.name}</td><td>{o.rpo_hours} h</td><td>{o.rto_hours ? `${o.rto_hours} h` : "—"}</td>
                <td className="text-right">{admin && <button className="btn btn-sm" onClick={async () => (await confirm({ title: `Delete ${o.name}?`, message: "Workloads it applies to will have no objective from it.", action: "Delete", danger: true })) && run(api(`/objectives/${o.id}`, {}, "DELETE"))}>Delete</button>}</td></tr>
            ))}
          </tbody>
        </table>
        {admin && (
          <form className="flex flex-wrap items-end gap-2 border-t border-line p-3" onSubmit={(e) => {
            e.preventDefault();
            run(api("/objectives", { name: form.name, rpo_hours: +form.rpo_hours, rto_hours: form.rto_hours ? +form.rto_hours : null }), "Objective saved.");
          }}>
            <label className="label">Name<input className="input mt-1" required maxLength={60} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
            <label className="label">RPO hours<input className="input mt-1 !w-24" type="number" min="1" required value={form.rpo_hours} onChange={(e) => setForm({ ...form, rpo_hours: e.target.value })} /></label>
            <label className="label">RTO hours<input className="input mt-1 !w-24" type="number" min="1" value={form.rto_hours} onChange={(e) => setForm({ ...form, rto_hours: e.target.value })} /></label>
            <button className="btn">Save</button>
          </form>
        )}
      </Panel>
      <Panel title="Where they apply" hint="The most specific wins: workload, criticality, type, site, then the default." flush>
        <table className="table">
          <thead><tr><th>Applies to</th><th>Value</th><th>Objective</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {data.rules.map((r) => (
              <tr key={r.scope + r.value}><td>{SCOPES.find(([k]) => k === r.scope)[1]}</td><td>{named(r)}</td><td className="font-medium">{data.objectives.find((o) => o.id === r.objective_id)?.name}</td>
                <td className="text-right">{admin && <button className="btn btn-sm" onClick={() => run(api("/objective-rules", { ...r, objective_id: "" }, "PUT"))}>Remove</button>}</td></tr>
            ))}
            {!data.rules.length && <tr><td colSpan={4} className="muted !py-6 text-center">No objective is assigned, so no workload can be judged healthy. Assign a default.</td></tr>}
          </tbody>
        </table>
        {admin && (
          <form className="flex flex-wrap gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); run(api("/objective-rules", rule, "PUT"), "Objective assigned."); }}>
            <select className="input !w-auto" aria-label="Applies to" value={rule.scope} onChange={(e) => setRule({ ...rule, scope: e.target.value, value: "" })}>{SCOPES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            {rule.scope !== "default" && <select className="input !w-auto" aria-label="Value" required value={rule.value} onChange={(e) => setRule({ ...rule, value: e.target.value })}><option value="">Choose…</option>{choices[rule.scope].map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}
            <select className="input !w-auto" aria-label="Objective" required value={rule.objective_id} onChange={(e) => setRule({ ...rule, objective_id: e.target.value })}><option value="">Objective…</option>{data.objectives.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
            <button className="btn btn-primary">Assign</button>
          </form>
        )}
      </Panel>
    </div>
  );
}

function Sources({ data, reload }) {
  const admin = useAdmin();
  const { toast } = useUi();
  const [content, setContent] = useState("");
  const [preview, setPreview] = useState(null);
  const send = (dry) => api("/inventory/import", { content, preview: dry }).then((r) => {
    if (dry) return setPreview(r);
    toast(`Imported ${r.count} machines.`);
    setPreview(null);
    setContent("");
    reload();
  }).catch((e) => toast(e.message, false));
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <Panel title="Backup server discovery" hint="What each connection could list" flush>
        <table className="table">
          <thead><tr><th>Server</th><th>Vendor</th><th>Read</th><th>Coverage</th></tr></thead>
          <tbody>
            {data.discovery.map((d) => (
              <tr key={d.agent + d.source}><td>{d.agent}</td><td>{PRODUCTS[d.source].label}</td><td title={when(d.at)}>{ago(d.at)}</td>
                <td><Pill state={d.complete ? "success" : "warning"} label={d.complete ? "Complete" : "Partial"} /></td></tr>
            ))}
            {!data.discovery.length && <tr><td colSpan={4} className="muted !py-6 text-center">Nothing discovered yet.</td></tr>}
          </tbody>
        </table>
      </Panel>
      <Panel title="Import a list of machines (CSV)" hint="Used to find machines no backup server knows. Columns: name, type, site, criticality, owner, vendor.">
        {!admin ? <p className="muted">Only owners and admins can import.</p> : (
          <div className="space-y-3">
            <label className="btn w-fit"><Upload className="size-4" />Choose a file
              <input type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => e.target.files[0]?.text().then((t) => { setContent(t); setPreview(null); })} />
            </label>
            <textarea className="input !h-32 font-mono !text-xs" aria-label="CSV text" placeholder={"name,type,site,criticality,owner,vendor\nfinance-db01,VMware VM,,critical,Priya,veeam"} value={content} onChange={(e) => { setContent(e.target.value); setPreview(null); }} />
            {preview && (
              <Notice tone={preview.problems.length ? "warning" : "info"}>
                {preview.count} machines ready{preview.rows.length ? `: ${preview.rows.slice(0, 5).map((r) => r.name).join(", ")}${preview.count > 5 ? "…" : ""}` : ""}. {preview.problems.join(" ")}
              </Notice>
            )}
            <div className="flex gap-2">
              <button className="btn" disabled={!content.trim()} onClick={() => send(true)}>Check</button>
              <button className="btn btn-primary" disabled={!preview?.count} onClick={() => send(false)}>Import</button>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}

export function PointTable({ points, showWorkload }) {
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead><tr>{showWorkload && <th>Workload</th>}<th>Created</th><th>Type</th><th>Repository</th><th>Backup</th><th>Malware</th></tr></thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.asset_id + p.point_id}>{showWorkload && <td>{p.workload}</td>}<td title={ago(p.created)}><Link className="link" to={pointPath(p.asset_id, p.point_id)}>{when(p.created)}</Link></td><td>{p.type || "—"}</td><td>{p.repository_name || "—"}</td><td>{p.backup_name || "—"}</td><td>{p.malware || "Not reported"}</td></tr>
          ))}
          {!points.length && <tr><td colSpan={showWorkload ? 6 : 5} className="muted !py-6 text-center">No restore points.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export function Workload({ id, data, onClose, reload }) {
  const resource = useResource(`/protection/assets/${id}`, 30);
  const admin = useAdmin();
  const { toast, confirm } = useUi();
  const [tab, setTab] = useTab("overview");
  const found = resource.data;
  const asset = found?.asset ?? data.assets.find((a) => a.id === id);
  const change = (body) => api(`/protection/assets/${id}`, body, "PUT").then(() => { resource.reload(); reload(); }).catch((e) => toast(e.message, false));
  const objectiveRule = data.rules.find((r) => r.scope === "asset" && r.value === id);
  const tabs = [["overview", "Overview"], ["jobs", "Jobs", found?.jobs.length], ["runs", "Runs", found?.executions.length], ["points", "Points", found?.points.length], ["history", "History"], ["incidents", "Alerts", found?.incidents.length], ["infrastructure", "Storage"], ...(admin ? [["audit", "Audit"]] : [])];
  return (
    <Drawer title={asset?.name ?? "Workload"} onClose={onClose} subtitle={asset && <><ProtectionState state={asset.state} /><span>{vendor(asset)}{asset.agent ? ` · ${asset.agent}` : ""}</span></>}
      tabs={<Tabs value={tab} onChange={setTab} tabs={tabs} />}>
      {!found || !asset ? (resource.error ? <Notice tone="error">{resource.error}</Notice> : <p className="muted">Loading…</p>) : (
        <>
          {tab === "overview" && (
            <>
              <Notice tone={AT_RISK.includes(asset.state) ? "warning" : "info"}>{asset.reason}</Notice>
              <Section title="Protection">
                <Facts items={[["Newest restore point", asset.points_collected ? (asset.latest_point ? when(asset.latest_point) : "None") : "Not collected"], ["Last successful backup", asset.last_success && when(asset.last_success)],
                  ["Objective", asset.objective ?? "None"], ["RPO", asset.rpo_hours && `${asset.rpo_hours} hours`], ["Target RTO", asset.rto_hours && `${asset.rto_hours} hours (actual not measured)`], ["Breached since", asset.breached_since && when(asset.breached_since)]]} />
              </Section>
              <Section title="Identity">
                <Facts items={[["Type", asset.kind], ["Platform", asset.platform && <WithIcon icon={<TechnologyIcon value={asset.platform} />}>{asset.platform}</WithIcon>], ["Site", asset.site], ["Vendor id", asset.agent_id && <code className="text-xs">{asset.native_id}</code>], ...Object.entries(asset.meta).map(([k, v]) => [k, v]), ["First seen", when(asset.first_seen)], ["Last read", when(asset.last_seen)]]} />
              </Section>
              <Section title="Ownership">
                {admin ? (
                  <div className="flex flex-wrap items-end gap-3">
                    <label className="label">Criticality<select className="input mt-1 !w-auto" value={asset.criticality} onChange={(e) => change({ criticality: e.target.value })}>{CRITICALITY.map((c) => <option key={c} value={c}>{c}</option>)}</select></label>
                    <label className="label">Owner<input key={asset.owner} className="input mt-1" defaultValue={asset.owner} maxLength={120} onBlur={(e) => e.target.value !== asset.owner && change({ owner: e.target.value })} /></label>
                    <label className="label">Objective for this workload<select className="input mt-1 !w-auto" value={objectiveRule?.objective_id ?? ""} onChange={(e) => api("/objective-rules", { scope: "asset", value: id, objective_id: e.target.value }, "PUT").then(() => { resource.reload(); reload(); }).catch((x) => toast(x.message, false))}><option value="">Inherited</option>{data.objectives.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
                  </div>
                ) : <Facts items={[["Criticality", asset.criticality], ["Owner", asset.owner || "Not set"]]} />}
              </Section>
              {!asset.agent_id && (
                <Section title="Imported machine">
                  {found.candidates.map((c) => <p key={c.id} className="mb-2 text-[13px]">Same name on {c.agent} ({PRODUCTS[c.source].label}). {admin && <button className="btn btn-sm ml-1" onClick={() => change({ linked_to: c.id }).then(onClose)}>They are the same machine</button>}</p>)}
                  <p className="muted text-[13px]">Setting up protection from BackupWrap is not available yet. Add the machine to a job in your backup product.</p>
                  {admin && <button className="btn btn-sm btn-danger mt-2" onClick={async () => (await confirm({ title: `Remove ${asset.name}?`, message: "It is removed from the imported list. Backups are not touched.", action: "Remove", danger: true })) && api(`/inventory/imported/${id}`, {}, "DELETE").then(() => { reload(); onClose(); }).catch((e) => toast(e.message, false))}>Remove from the list</button>}
                </Section>
              )}
            </>
          )}
          {tab === "jobs" && (found.jobs.length ? found.jobs.map((j) => (
            <Panel key={j.job_id} title={j.name} hint={j.type}>
              <Facts items={[["Vendor status", j.raw_status], ["Last run", when(j.last_run)], ["Next run", j.next_run && when(j.next_run)]]} />
              <Link className="link mt-2 inline-block text-[13px]" to={jobPath({ ...asset, job_id: j.job_id })}>Open job</Link>
            </Panel>
          )) : <p className="muted">No current job includes this workload.</p>)}
          {tab === "runs" && (
            <table className="table">
              <thead><tr><th>Started</th><th>Result</th><th>Vendor status</th><th>Message</th></tr></thead>
              <tbody>{found.executions.map((e) => <tr key={e.job_id + e.run_id}><td>{when(e.started)}</td><td><Pill state={e.state} /></td><td>{e.raw_status}</td><td>{e.message || "—"}</td></tr>)}
                {!found.executions.length && <tr><td colSpan={4} className="muted !py-6 text-center">No runs recorded for its jobs.</td></tr>}</tbody>
            </table>
          )}
          {tab === "points" && (asset.points_collected ? (
            <><Notice tone="info">Read only. Restores are started in your backup product. Retention, immutability and copies are not reported by the calls used here.</Notice><PointTable points={found.points.map((p) => ({ ...p, asset_id: id }))} /></>
          ) : <Notice tone="warning">Restore points are not collected for this workload, so none can be shown. A successful job run does not prove one exists.</Notice>)}
          {tab === "history" && (
            <>
              <Section title="Violations">
                {found.violations.length ? <Facts items={found.violations.map((v) => [when(v.started), v.ended ? `until ${when(v.ended)}` : "still open"])} /> : <p className="muted text-[13px]">No objective violation recorded.</p>}
              </Section>
              <Section title="Daily record">
                <ul className="space-y-1 text-[13px]">{found.history.map((d) => <li key={d.day} className="flex items-center gap-3"><span className="w-24 tabular-nums">{d.day}</span><ProtectionState state={d.state} /><span className="muted">{d.rpo_met === null ? "objective not judged" : d.rpo_met ? "objective met" : "objective missed"}</span></li>)}</ul>
              </Section>
            </>
          )}
          {tab === "incidents" && (found.incidents.length ? found.incidents.map((i) => (
            <p key={i.title + i.opened_at} className="flex items-center gap-2 text-[13px]"><Pill state={i.severity} /><span>{i.title}</span><span className="muted">{i.resolved_at ? `resolved ${ago(i.resolved_at)}` : `open since ${ago(i.opened_at)}`}</span></p>
          )) : <p className="muted">No alerts for this workload.</p>)}
          {tab === "infrastructure" && (found.infrastructure.length ? found.infrastructure.map((c) => (
            <p key={c.component_id} className="flex items-center gap-2 text-[13px]"><Pill state={c.status} /><Link className="link" to={componentPath({ ...asset, component_id: c.component_id })}>{c.name}</Link><span className="muted">{c.type}</span></p>
          )) : <p className="muted">No repository is linked to this workload by what the server reports.</p>)}
          {tab === "audit" && (found.audit.length ? <Facts items={found.audit.map((a) => [when(a.at), `${a.actor}: ${a.detail}`])} /> : <p className="muted">No changes recorded.</p>)}
        </>
      )}
    </Drawer>
  );
}
