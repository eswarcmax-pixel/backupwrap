import { useState } from "react";
import { Link } from "react-router-dom";
import { api, useResource } from "../api";
import { Heading, Section, Tabs, View } from "../components/kit";
import { Notice, Pill, useUi, when } from "../components/ui";
import { componentPath, pointPath, workloadPath } from "../paths";
import { PAGES } from "../terms";

const STATES = { new: "New", investigating: "Investigating", resolved: "Resolved", false_positive: "False positive" };
const COPY = { verified: ["success", "Verified"], supported: ["warning", "Repository supports it"], unknown: ["unknown", "Unknown"] };
const RULES = [["three_copies", "3 copies"], ["two_media", "2 media"], ["off_site", "1 off-site"], ["immutable_or_offline", "1 immutable or offline"], ["no_verification_errors", "0 errors"]];
const Table = ({ head, rows, empty }) => !rows.length ? <p className="panel muted p-4">{empty}</p> : (
  <div className="panel overflow-x-auto"><table className="table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows}</tbody></table></div>
);

function Investigation({ item, onSaved }) {
  const resource = useResource(`/cyber/event?${new URLSearchParams({ agent_id: item.agent_id, component_id: item.component_id })}`);
  const { toast } = useUi();
  const [form, setForm] = useState({ state: item.investigation, assignee: item.assignee, note: "" });
  async function save() {
    try { await api("/cyber/event", { agent_id: item.agent_id, component_id: item.component_id, ...form }); setForm({ ...form, note: "" }); resource.reload(); onSaved(); toast("Saved.", "success"); }
    catch (e) { toast(e.message, "error"); }
  }
  return (
    <Section title={`Investigation · ${item.name}`}>
      <div className="max-w-xl space-y-2">
        <p className="muted text-[13px]">{item.meta.description} <Link className="link" to={componentPath(item)}>Vendor event</Link></p>
        <select className="input !w-auto" aria-label="State" value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })}>{Object.entries(STATES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
        <input className="input" aria-label="Assignee" placeholder="Assigned to" maxLength={200} value={form.assignee} onChange={(e) => setForm({ ...form, assignee: e.target.value })} />
        <textarea className="input !h-24 !py-2" aria-label="Note" placeholder="Note" maxLength={2000} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
        <button className="btn btn-primary" onClick={save}>Save</button>
        <ul className="space-y-1 text-[13px]">{resource.data?.notes.map((n, i) => <li key={i}><span className="muted">{when(n.at)} · {n.by_email} · {STATES[n.state]}</span> {n.note}</li>)}</ul>
      </div>
    </Section>
  );
}

export default function Cyber() {
  const resource = useResource("/cyber", 30);
  const [tab, setTab] = useState("events");
  const [open, setOpen] = useState(null);
  return (
    <View resource={resource}>{(data) => (
      <div className="space-y-4">
        <Heading title={PAGES.cyber} note="What the backup servers report. BackupWrap does not scan anything itself." />
        <Tabs value={tab} onChange={setTab} tabs={[["events", "Malware events", data.events.length], ["points", "Marked restore points", data.marked_points.length], ["immutability", "Immutability", data.repositories.length], ["copies", "3-2-1-1-0", data.protection.length]]} />
        {tab === "events" && <>
          <Table empty="No malware event has been read. That is not proof that workloads are clean." head={["Detected", "Event", "Vendor severity / state", "Server", "Investigation", ""]}
            rows={data.events.map((x) => <tr key={x.agent_id + x.component_id}><td className="muted whitespace-nowrap">{when(x.meta.detected)}</td><td className="font-medium">{x.name}</td><td>{x.raw_status}</td><td className="muted">{x.server}</td><td>{STATES[x.investigation]}{x.assignee && ` · ${x.assignee}`}</td>
              <td className="text-right"><button className="btn btn-sm" onClick={() => setOpen(x)}>Investigate</button></td></tr>)} />
          {open && <div className="panel p-4"><Investigation key={open.component_id} item={open} onSaved={resource.reload} /></div>}
        </>}
        {tab === "points" && <Table empty="No restore point is marked. An unmarked point has not necessarily been scanned." head={["Workload", "Restore point", "Vendor malware status"]}
          rows={data.marked_points.map((p) => <tr key={p.asset_id + p.point_id}><td><Link className="link" to={workloadPath(p.asset_id)}>{p.name}</Link></td><td><Link className="link" to={pointPath(p.asset_id, p.point_id)}>{when(p.created)}</Link></td><td>{p.malware}</td></tr>)} />}
        {tab === "immutability" && <>
          <Notice tone="info">A repository that supports immutability does not show that every backup in it is immutable. BackupWrap never changes retention or immutability.</Notice>
          <Table empty="No repositories have been read." head={["Repository", "Server", "Storage", "Immutability"]}
            rows={data.repositories.map((r) => <tr key={r.agent_id + r.component_id}><td><Link className="link" to={componentPath(r)}>{r.name}</Link></td><td className="muted">{r.server}</td><td>{r.meta.storage ?? "—"}</td><td>{r.meta.immutability ?? <span className="muted">Not reported</span>}</td></tr>)} />
        </>}
        {tab === "copies" && <Table empty="No restore points have been read." head={["Workload", ...RULES.map(([, label]) => label)]}
          rows={data.protection.map((w) => <tr key={w.asset_id}><td><Link className="link" to={workloadPath(w.asset_id)}>{w.name}</Link></td>{RULES.map(([key]) => <td key={key}><Pill state={COPY[w[key]][0]} label={COPY[w[key]][1]} /></td>)}</tr>)} />}
      </div>
    )}</View>
  );
}
