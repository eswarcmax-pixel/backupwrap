import { Download, Trash2 } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { Panel, PRODUCTS } from "../components/blocks";
import { Heading, Tabs, View } from "../components/kit";
import { can, useSite } from "../components/shell";
import { Notice, Pill, useUi, when } from "../components/ui";
import { downloadReport } from "./protection";

const iso = (d) => d.toISOString().slice(0, 10);
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export default function Reports() {
  const resource = useResource("/report-center", 30);
  const [tab, setTab] = useState("build");
  return (
    <View resource={resource}>{(data) => (
      <>
        <Heading title="Reports" note="Operational, infrastructure, compliance and management reports, as CSV, Excel or PDF." />
        <Tabs value={tab} onChange={setTab} tabs={[["build", "Report builder"], ["schedules", "Schedules", data.schedules.length], ["deliveries", "Delivery history"]]} />
        {tab === "build" && <Builder data={data} reload={resource.reload} />}
        {tab === "schedules" && <Schedules data={data} reload={resource.reload} />}
        {tab === "deliveries" && <Deliveries data={data} />}
      </>
    )}</View>
  );
}

function Builder({ data, reload }) {
  const { toast } = useUi();
  const { site } = useSite();
  const protection = useResource("/protection");
  const [form, setForm] = useState({ template: "executive", first: iso(new Date(Date.now() - 29 * 864e5)), last: iso(new Date()), source: "", kind: "", criticality: "", asset: "" });
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState("");
  const [name, setName] = useState("");
  const assets = protection.data?.assets.filter((a) => !a.linked_to) ?? [];
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setReport(null); };
  const body = () => ({ template: form.template, first: form.first, last: form.last, tz: zone(),
    filters: Object.fromEntries(Object.entries({ site, source: form.source, kind: form.kind, criticality: form.criticality, asset: form.asset }).filter(([, v]) => v)) });
  const run = async (what, action) => {
    setBusy(what);
    try { await action(); } catch (e) { toast(e.message, false); }
    setBusy("");
  };
  const groups = [...new Set(data.templates.map((t) => t.group))];
  const select = (key, label, options) => (
    <label className="label">{label}<select className="input mt-1" value={form[key]} onChange={set(key)}><option value="">All</option>{options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
  );
  return (
    <>
      <Panel title="Choose a report" hint={site ? `Limited to ${site}, the site selected above` : "All sites"}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="label">Report<select className="input mt-1" value={form.template} onChange={set("template")}>
            {groups.map((g) => <optgroup key={g} label={g}>{data.templates.filter((t) => t.group === g).map((t) => <option key={t.key} value={t.key}>{t.title}</option>)}</optgroup>)}
          </select></label>
          <label className="label">From<input type="date" className="input mt-1" value={form.first} max={form.last} onChange={set("first")} /></label>
          <label className="label">To<input type="date" className="input mt-1" value={form.last} min={form.first} onChange={set("last")} /></label>
          {select("source", "Vendor", Object.entries(PRODUCTS).map(([k, v]) => [k, v.label]))}
          {select("kind", "Workload type", [...new Set(assets.map((a) => a.kind).filter(Boolean))].map((k) => [k, k]))}
          {select("criticality", "Criticality", ["critical", "high", "standard", "low"].map((c) => [c, c]))}
          {select("asset", "Workload", assets.map((a) => [a.id, a.name]))}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <button className="btn btn-primary" disabled={!!busy} onClick={() => run("preview", async () => setReport(await api("/report-center/preview", body())))}>{busy === "preview" ? "Building…" : "Preview"}</button>
          {[["csv", "CSV"], ["xlsx", "Excel"], ["pdf", "PDF"]].map(([format, label]) => (
            <button key={format} className="btn" disabled={!!busy} onClick={() => run(format, () => downloadReport(body(), format))}><Download className="size-4" />{busy === format ? "Preparing…" : label}</button>
          ))}
          <form className="ml-auto flex gap-1" onSubmit={(e) => {
            e.preventDefault();
            run("save", async () => { await api("/report-center/saved", { name, settings: form }); setName(""); reload(); toast("Saved."); });
          }}>
            <input className="input !w-44" placeholder="Name this setup" aria-label="Name this report setup" required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
            <button className="btn">Save</button>
          </form>
        </div>
        {data.saved.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
            <span className="label">Saved</span>
            {data.saved.map((s) => (
              <span key={s.id} className="flex items-center">
                <button className="btn btn-sm" onClick={() => { setForm((f) => ({ ...f, ...s.settings })); setReport(null); }}>{s.name}</button>
                <button className="btn-icon" aria-label={`Delete ${s.name}`} onClick={() => run("save", async () => { await api(`/report-center/saved/${s.id}`, {}, "DELETE"); reload(); })}><Trash2 className="size-3.5" /></button>
              </span>
            ))}
          </div>
        )}
      </Panel>
      {report && <Preview report={report} />}
    </>
  );
}

function Preview({ report }) {
  return (
    <Panel title={report.title} hint={`${report.organization} · ${report.period} · generated ${report.generated}`} flush>
      {report.summary.length > 0 && (
        <dl className="grid border-b border-line sm:grid-cols-3 lg:grid-cols-4">
          {report.summary.map((m) => <div key={m.label} className="border-t border-line px-4 py-2.5" title={m.definition}><dt className="label">{m.label}</dt><dd className="text-xl font-semibold tabular-nums">{m.value}</dd></div>)}
        </dl>
      )}
      <div className="max-h-[50vh] overflow-auto">
        <table className="table">
          <thead className="sticky top-0"><tr>{report.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>
            {report.rows.map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j}>{v}</td>)}</tr>)}
            {!report.rows.length && <tr><td colSpan={report.columns.length} className="muted !py-8 text-center">Nothing to report for this period and these filters.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="muted space-y-1 border-t border-line px-4 py-3 text-xs">
        {report.total > report.rows.length && <p>Showing {report.rows.length} of {report.total} rows. Exports hold them all.</p>}
        {[...report.freshness, ...report.notes].map((n) => <p key={n}>{n}</p>)}
      </div>
    </Panel>
  );
}

function Schedules({ data, reload }) {
  const { toast, confirm } = useUi();
  const me = useOutletContext();
  const [form, setForm] = useState({ name: "", template: "executive", frequency: "weekly", hour: 7, day: 0, format: "pdf", recipients: [] });
  if (!can(me, "reports.schedule")) return <Notice>You do not have permission to schedule reports.</Notice>;
  const run = (action, message) => action.then(() => { reload(); message && toast(message); }).catch((e) => toast(e.message, false));
  const set = (key, cast = String) => (e) => setForm({ ...form, [key]: cast(e.target.value) });
  const often = (s) => ({ daily: "Daily", weekly: `Weekly on ${DAYS[s.day]}`, monthly: `Monthly on day ${Math.max(1, s.day)}`, custom: `Every ${s.day} days` })[s.frequency];
  return (
    <>
      {!data.email_configured && <Notice tone="warning">Email is not configured on this server, so scheduled reports are recorded but not sent. Set SMTP_HOST and SMTP_FROM.</Notice>}
      <Panel title="New schedule" hint="Each run covers the last complete period. Recipients must be members of this organization.">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(api("/report-center/schedules", { ...form, timezone: zone(), day: form.frequency === "daily" ? 0 : form.day }), "Schedule created."); }}>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <label className="label">Name<input className="input mt-1" required maxLength={60} value={form.name} onChange={set("name")} /></label>
            <label className="label">Report<select className="input mt-1" value={form.template} onChange={set("template")}>{data.templates.map((t) => <option key={t.key} value={t.key}>{t.title}</option>)}</select></label>
            <label className="label">Frequency<select className="input mt-1" value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value, day: { daily: 0, weekly: 0, monthly: 1, custom: 14 }[e.target.value] })}>
              <option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="custom">Every n days</option></select></label>
            {form.frequency === "weekly" && <label className="label">Day<select className="input mt-1" value={form.day} onChange={set("day", Number)}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>}
            {(form.frequency === "monthly" || form.frequency === "custom") && <label className="label">{form.frequency === "monthly" ? "Day of month" : "Days"}<input type="number" className="input mt-1" min="1" max={form.frequency === "monthly" ? 28 : 365} value={form.day} onChange={set("day", Number)} /></label>}
            <label className="label">Hour ({zone()})<input type="number" className="input mt-1" min="0" max="23" value={form.hour} onChange={set("hour", Number)} /></label>
            <label className="label">Format<select className="input mt-1" value={form.format} onChange={set("format")}><option value="pdf">PDF</option><option value="xlsx">Excel</option><option value="csv">CSV</option></select></label>
          </div>
          <fieldset className="flex flex-wrap gap-3"><legend className="label mb-1">Recipients</legend>
            {data.members.map((m) => <label key={m} className="flex items-center gap-1.5 text-[13px]"><input type="checkbox" className="accent-[var(--accent-fill)]" checked={form.recipients.includes(m)} onChange={(e) => setForm({ ...form, recipients: e.target.checked ? [...form.recipients, m] : form.recipients.filter((x) => x !== m) })} />{m}</label>)}
          </fieldset>
          <button className="btn btn-primary" disabled={!form.recipients.length}>Create schedule</button>
        </form>
      </Panel>
      <Panel title="Schedules" flush>
        <div className="overflow-x-auto">
          <table className="table">
            <thead><tr><th>Name</th><th>Report</th><th>When</th><th>Recipients</th><th>Next run</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {data.schedules.map((s) => (
                <tr key={s.id}><td className="font-medium">{s.name}</td><td>{data.templates.find((t) => t.key === s.template)?.title}</td><td>{often(s)} at {String(s.hour).padStart(2, "0")}:00 {s.timezone}</td><td>{s.recipients.join(", ")}</td><td>{when(s.next_run)}</td>
                  <td className="text-right whitespace-nowrap">
                    <button className="btn btn-sm mr-1" onClick={() => run(api(`/report-center/schedules/${s.id}/send`, {}), "Queued. See delivery history.")}>Send now</button>
                    <button className="btn btn-sm" onClick={async () => (await confirm({ title: `Delete ${s.name}?`, message: "Its delivery history is deleted too.", action: "Delete", danger: true })) && run(api(`/report-center/schedules/${s.id}`, {}, "DELETE"))}>Delete</button>
                  </td></tr>
              ))}
              {!data.schedules.length && <tr><td colSpan={6} className="muted !py-6 text-center">No schedule yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

const STATUS = { sent: ["success", "Sent"], pending: ["pending", "Pending"], retrying: ["warning", "Retrying"], failed: ["failed", "Failed"], not_sent: ["disabled", "Not sent"] };

function Deliveries({ data }) {
  return (
    <div className="panel overflow-x-auto">
      <table className="table">
        <thead><tr><th>Created</th><th>Schedule</th><th>Period</th><th>Status</th><th>Attempts</th><th>Problem</th></tr></thead>
        <tbody>
          {data.deliveries.map((d) => <tr key={d.id}><td>{when(d.created_at)}</td><td>{d.name}</td><td>{d.period.replace("/", " to ")}</td><td><Pill state={STATUS[d.status][0]} label={STATUS[d.status][1]} /></td><td>{d.attempts}</td><td className="muted">{d.error || "—"}</td></tr>)}
          {!data.deliveries.length && <tr><td colSpan={6} className="muted !py-8 text-center">Nothing has been delivered yet.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
