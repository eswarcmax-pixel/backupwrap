import { useState } from "react";
import { Link } from "react-router-dom";
import { api, useResource } from "../api";
import { Heading, Section, View } from "../components/kit";
import { Notice, Pill, useUi, when } from "../components/ui";
import { componentPath } from "../paths";
import { PAGES } from "../terms";

const Table = ({ head, rows, empty }) => !rows.length ? <p className="panel muted p-4">{empty}</p> : (
  <div className="panel overflow-x-auto"><table className="table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows}</tbody></table></div>
);
const EMPTY = { name: "", trigger_state: "failed", action: "retry", vendor: "", exclude: "", cooldown_minutes: 60 };

export default function Automation() {
  const resource = useResource("/automation", 20);
  const { toast, confirm } = useUi();
  const [form, setForm] = useState(EMPTY);
  const [dry, setDry] = useState(null);
  const run = async (work) => { try { await work(); resource.reload(); } catch (e) { toast(e.message, "error"); } };
  const field = (key, label, options) => (
    <label className="block"><span className="label">{label}</span><select className="input mt-1" value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })}>{options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
  );
  return (
    <View resource={resource}>{({ rules, runs }) => (
      <div className="space-y-4">
        <Heading title={PAGES.automation} note="Retry or start a job after it fails. Rules are off until you turn them on.">
          <button className="btn" onClick={() => run(async () => { await api("/automation/stop", {}); toast("All rules are off.", "success"); })}>Turn all rules off</button>
        </Heading>
        <Notice tone="info">A rule acts with its creator's permissions, tries each failed run once, rests between attempts and stops after 20 operations in an hour. It never deletes, restores, fails over or changes configuration.</Notice>
        <form className="panel grid items-end gap-3 p-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/automation/rules", { ...form, cooldown_minutes: Number(form.cooldown_minutes) }); setForm(EMPTY); }); }}>
          <label className="block"><span className="label">Rule name</span><input className="input mt-1" required maxLength={60} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          {field("trigger_state", "When a job ends", [["failed", "Failed"], ["warning", "With warnings"]])}
          {field("action", "Ask to", [["retry", "Retry"], ["start", "Start"]])}
          {field("vendor", "Vendor", [["", "Any"], ["veeam", "Veeam"], ["commvault", "Commvault"]])}
          <label className="block"><span className="label">Skip jobs whose name contains</span><input className="input mt-1" maxLength={60} value={form.exclude} onChange={(e) => setForm({ ...form, exclude: e.target.value })} /></label>
          <label className="block"><span className="label">Rest, minutes</span><input type="number" min={15} max={1440} className="input mt-1" value={form.cooldown_minutes} onChange={(e) => setForm({ ...form, cooldown_minutes: e.target.value })} /></label>
          <button className="btn btn-primary">Add rule</button>
        </form>
        <Table empty="No rules." head={["Rule", "When", "Action", "Owner", "State", ""]} rows={rules.map((r) => (
          <tr key={r.id}><td className="font-medium">{r.name}</td><td>{r.trigger_state} {r.vendor}</td><td>{r.action}</td><td className="muted">{r.owner}</td><td><Pill state={r.enabled ? "success" : "idle"} label={r.enabled ? "On" : "Off"} /></td>
            <td className="space-x-2 text-right"><button className="btn btn-sm" onClick={() => run(async () => setDry({ name: r.name, jobs: (await api(`/automation/rules/${r.id}/dry-run`)).jobs }))}>Dry run</button>
              <button className="btn btn-sm" onClick={() => run(async () => { if (r.enabled || await confirm({ title: `Turn “${r.name}” on?`, body: "It will ask for operations on matching jobs without anyone clicking.", action: "Turn on" })) await api(`/automation/rules/${r.id}`, { enabled: !r.enabled }, "PUT"); })}>{r.enabled ? "Turn off" : "Turn on"}</button>
              <button className="btn btn-sm" onClick={() => run(async () => { if (await confirm({ title: `Delete “${r.name}”?`, body: "Its history is deleted too. The audit log is kept.", action: "Delete", danger: true })) await api(`/automation/rules/${r.id}`, undefined, "DELETE"); })}>Delete</button></td></tr>))} />
        {dry && <div className="panel p-4"><Section title={`Dry run · ${dry.name}`}>{!dry.jobs.length ? <p className="muted text-[13px]">No job matches now.</p> : <ul className="text-[13px]">{dry.jobs.map((j) => <li key={j.agent_id + j.job_id}><strong>{j.name}</strong>: {j.skip || "would be queued"}</li>)}</ul>}</Section></div>}
        <Section title="History"><Table empty="No rule has run." head={["When", "Rule", "Job", "Outcome"]} rows={runs.map((x, n) => <tr key={n}><td className="muted">{when(x.at)}</td><td>{x.rule}</td><td>{x.job_name}</td><td>{x.outcome}</td></tr>)} /></Section>
      </div>
    )}</View>
  );
}

export function Administration() {
  const resource = useResource("/administration", 60);
  return (
    <View resource={resource}>{({ licenses, versions }) => (
      <div className="space-y-4">
        <Heading title={PAGES.administration} note="As the servers report them. BackupWrap never buys, renews or changes a license, and installs nothing." />
        <Section title="Licenses"><Table empty="No license has been read. Commvault licensing is not collected." head={["Server", "License", "Status", "Details"]}
          rows={licenses.map((l) => <tr key={l.agent_id + l.component_id}><td>{l.server}</td><td><Link className="link" to={componentPath(l)}>{l.name}</Link></td><td>{l.raw_status}</td><td className="muted">{Object.entries(l.meta).map(([k, v]) => `${k}: ${v}`).join(" · ")}</td></tr>)} /></Section>
        <Section title="API versions"><Table empty="No server has been read." head={["Server", "Product", "API revision", "Last successful read"]}
          rows={versions.map((v) => <tr key={v.agent_id + v.source}><td>{v.server}</td><td>{v.source === "veeam" ? "Veeam" : "Commvault"}</td><td>{v.api_version ?? "—"}</td><td className="muted">{v.last_success ? when(v.last_success) : "Never"}</td></tr>)} /></Section>
      </div>
    )}</View>
  );
}
