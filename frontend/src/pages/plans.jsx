import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, useResource } from "../api";
import { BackButton, Facts, Heading, SearchBox, Section, Tabs, View } from "../components/kit";
import { Notice, Pill, useUi, when } from "../components/ui";
import { jobPath } from "../paths";
import { PAGES } from "../terms";

const LABELS = { description: "Description", repository_id: "Repository", retention_type: "Retention counted in", retention: "Retention",
  gfs: "Long-term (GFS) retention", scheduled: "Runs automatically", schedule_kind: "Schedule kind", time: "Start time", days: "Days",
  retries: "Retries", objects: "Workloads" };
const planPath = (j) => `/app/plans/${encodeURIComponent(j.agent_id)}/${encodeURIComponent(j.job_id)}`;
const show = (value) => value == null || value === "" ? "—" : typeof value === "boolean" ? (value ? "Yes" : "No")
  : Array.isArray(value) ? value.map((o) => o.name).join(", ") || "None" : value === "RestorePoints" ? "Restore points" : String(value);
const keep = (c) => c.retention ? `${c.retention} ${c.retention_type === "Days" ? "days" : "restore points"}` : "—";
const runs = (c) => !c.scheduled ? "Not scheduled" : c.schedule_kind === "daily" ? `${c.days === "WeekDays" ? "Weekdays" : c.days === "SelectedDays" ? "Selected days" : "Daily"} at ${c.time}` : c.schedule_kind || "Not reported";
const Table = ({ head, rows, empty }) => !rows.length ? <p className="panel muted p-4">{empty}</p> : (
  <div className="panel overflow-x-auto"><table className="table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows}</tbody></table></div>
);
const Origin = ({ value }) => <Pill state={value === "backupwrap" ? "success" : "unknown"} label={value === "backupwrap" ? "BackupWrap" : "Unknown origin"} />;
const Differences = ({ fields }) => (
  <ul>{Object.entries(fields).map(([key, [before, after]]) => <li key={key}><strong>{LABELS[key] ?? key}:</strong> <span className="muted line-through">{show(before)}</span> → {show(after)}</li>)}</ul>
);

/** Daily jobs placed on the week. This is worked out from job settings, not reported by the backup server. */
function Week({ jobs }) {
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const daily = jobs.filter((j) => j.config.scheduled && j.config.schedule_kind === "daily" && j.config.days !== "SelectedDays");
  return (
    <div className="panel grid grid-cols-7 divide-x divide-line overflow-x-auto" aria-label="Estimated week">
      {days.map((day, n) => <div key={day} className="min-w-28 p-2"><h3 className="label mb-1">{day}</h3>
        <ul className="space-y-1 text-xs">{daily.filter((j) => j.config.days !== "WeekDays" || n < 5).sort((a, b) => a.config.time.localeCompare(b.config.time))
          .map((j) => <li key={j.agent_id + j.job_id}><span className="tabular-nums">{j.config.time}</span> <Link className="link" to={planPath(j)}>{j.name}</Link></li>)}</ul></div>)}
    </div>
  );
}

export default function Plans() {
  const resource = useResource("/plans", 20);
  const [tab, setTab] = useState("settings");
  const [search, setSearch] = useState("");
  return (
    <View resource={resource}>{(data) => {
      const jobs = data.jobs.filter((j) => `${j.name} ${j.server}`.toLowerCase().includes(search.toLowerCase()));
      const slot = (j) => j.config.scheduled && j.config.time ? `${j.agent_id}|${j.config.repository_id}|${j.config.time}` : null;
      const clashes = Object.values(Object.groupBy(data.jobs.filter(slot), slot)).filter((group) => group.length > 1);
      const repository = (j) => data.repositories[`${j.agent_id}|${j.config.repository_id}`] ?? j.config.repository_id ?? "—";
      return (
        <div className="space-y-4">
          <Heading title={PAGES.plans} note="Job settings as last read from each backup server."><SearchBox label="Search jobs" value={search} onChange={setSearch} /></Heading>
          {data.commvault > 0 && <Notice>Commvault Plans and schedule policies are not shown: their formats have not been verified. Manage them in Command Center.</Notice>}
          <Tabs value={tab} onChange={setTab} tabs={[["settings", "Job settings", data.jobs.length], ["schedule", "Schedule"], ["changes", "Changes seen", data.changes.length]]} />
          {tab === "settings" && <Table empty="No job settings have been read yet." head={["Job", "Server", "Schedule", "Retention", "Repository", "Workloads"]}
            rows={jobs.map((j) => <tr key={j.agent_id + j.job_id}><td><Link className="link font-medium" to={planPath(j)}>{j.name}</Link></td><td className="muted">{j.server}</td>
              <td>{runs(j.config)}</td><td>{keep(j.config)}{j.config.gfs && " + GFS"}</td><td className="muted">{repository(j)}</td><td className="tabular-nums">{j.config.objects.length}</td></tr>)} />}
          {tab === "schedule" && <>
            {clashes.map((group) => <Notice key={group[0].job_id}>{group.map((j) => j.name).join(", ")} start at {group[0].config.time} and write to the same repository ({repository(group[0])}).</Notice>)}
            <p className="muted text-xs">The week is estimated from daily job settings, in each backup server's time zone. “Next run” is what the server reports. Maintenance and blackout windows are not read.</p>
            <Week jobs={jobs} />
            <Table empty="No jobs." head={["Job", "Configured", "Next run (reported)", "Retries"]}
              rows={jobs.map((j) => <tr key={j.agent_id + j.job_id}><td><Link className="link" to={planPath(j)}>{j.name}</Link></td><td>{runs(j.config)}</td><td className="muted">{j.next_run ? when(j.next_run) : "Not reported"}</td><td>{j.config.retries}</td></tr>)} />
          </>}
          {tab === "changes" && <Table empty="No change has been seen since job settings were first read." head={["Noticed", "Job", "Origin", "What changed"]}
            rows={data.changes.map((c, n) => <tr key={n}><td className="muted whitespace-nowrap">{when(c.noticed)}</td><td><Link className="link" to={planPath(c)}>{c.name}</Link></td><td><Origin value={c.origin} /></td><td><Differences fields={c.fields} /></td></tr>)} />}
        </div>
      );
    }}</View>
  );
}

function Editor({ data, onSent }) {
  const { job, objects } = data;
  const { toast, confirm } = useUi();
  const [form, setForm] = useState(job.config);
  const [preview, setPreview] = useState(null);
  const set = (change) => { setForm((f) => ({ ...f, ...change })); setPreview(null); };
  const daily = job.config.schedule_kind === "daily";
  const changes = Object.fromEntries(["description", "retention_type", "retention", "scheduled", "time", "days", "retries", "objects"]
    .filter((key) => JSON.stringify(form[key]) !== JSON.stringify(job.config[key])).map((key) => [key, form[key]]));
  const path = `/plans/${encodeURIComponent(job.agent_id)}/${encodeURIComponent(job.job_id)}`;
  const names = new Set(form.objects.map((o) => `${o.host}|${o.name}`));
  const addable = objects.filter((o) => !names.has(`${o.host}|${o.name}`));

  async function review() {
    try { setPreview(await api(`${path}/preview`, { changes })); } catch (e) { toast(e.message, "error"); }
  }
  async function apply() {
    if (!await confirm({ title: `Change “${job.name}”?`, body: preview.risks.join(" ") || "The backup server's job settings will change.", action: "Apply change", danger: preview.risks.length > 0 })) return;
    try { toast((await api(`${path}/change`, { changes, expected: preview.expected })).message, "success"); setPreview(null); onSent(); }
    catch (e) { toast(e.message, "error"); }
  }

  return (
    <div className="panel max-w-3xl space-y-4 p-4">
      <label className="block"><span className="label">Description</span><input className="input mt-1" maxLength={250} value={form.description} onChange={(e) => set({ description: e.target.value })} /></label>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block"><span className="label">Keep</span><input type="number" min={1} max={999} className="input mt-1" value={form.retention ?? ""} onChange={(e) => set({ retention: Number(e.target.value) })} /></label>
        <label className="block"><span className="label">Counted in</span><select className="input mt-1" value={form.retention_type ?? ""} onChange={(e) => set({ retention_type: e.target.value })}><option value="RestorePoints">Restore points</option><option value="Days">Days</option></select></label>
        <label className="block"><span className="label">Retries</span><input type="number" min={0} max={10} className="input mt-1" value={form.retries} onChange={(e) => set({ retries: Number(e.target.value) })} /></label>
        {daily && <>
          <label className="block"><span className="label">Start time</span><input type="time" className="input mt-1" value={form.time ?? ""} onChange={(e) => set({ time: e.target.value })} /></label>
          <label className="block"><span className="label">Days</span><select className="input mt-1" value={form.days} onChange={(e) => set({ days: e.target.value })}><option value="Everyday">Every day</option><option value="WeekDays">Weekdays</option>{job.config.days === "SelectedDays" && <option value="SelectedDays">Selected days</option>}</select></label>
        </>}
      </div>
      <label className="flex gap-2"><input type="checkbox" checked={form.scheduled} onChange={(e) => set({ scheduled: e.target.checked })} />Run automatically</label>
      <Section title={`Workloads (${form.objects.length})`}>
        <ul className="flex flex-wrap gap-1.5">{form.objects.map((o) => <li key={`${o.host}|${o.name}`}><button className="btn btn-sm" aria-label={`Remove ${o.name}`} onClick={() => set({ objects: form.objects.filter((x) => x !== o) })}>{o.name} ×</button></li>)}</ul>
        {addable.length > 0 && <select className="input mt-2 !w-72" aria-label="Add a workload" value="" onChange={(e) => { const o = addable[Number(e.target.value)];
          set({ objects: [...form.objects, { host: o.host, name: o.name, type: o.type, object_id: o.object_id }].sort((a, b) => `${a.host}|${a.name}`.localeCompare(`${b.host}|${b.name}`)) }); }}>
          <option value="">Add a workload…</option>{addable.map((o, n) => <option key={n} value={n}>{o.name}</option>)}
        </select>}
      </Section>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!Object.keys(changes).length} onClick={review}>Review change</button>
        <button className="btn" disabled={!Object.keys(changes).length} onClick={() => { setForm(job.config); setPreview(null); }}>Reset</button>
      </div>
      {preview && (
        <Section title="Impact">
          <Differences fields={preview.changes} />
          <p className="muted mt-2 text-xs">Workloads in this job now: {preview.workloads.join(", ") || "none"}.</p>
          {preview.risks.map((r) => <Notice key={r}>{r} Another person must approve this.</Notice>)}
          <button className="btn btn-primary mt-2" onClick={apply}>{preview.risks.length ? "Request approval" : "Apply change"}</button>
        </Section>
      )}
    </div>
  );
}

export function PlanPage() {
  const { agent_id, job_id } = useParams();
  const resource = useResource(`/plans/${encodeURIComponent(agent_id)}/${encodeURIComponent(job_id)}`, 20);
  const others = useResource("/plans");
  const [tab, setTab] = useState("overview");
  const [compare, setCompare] = useState("");
  return (
    <View resource={resource}>{(data) => {
      const { job } = data;
      const other = others.data?.jobs.find((j) => `${j.agent_id}|${j.job_id}` === compare);
      const download = () => {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([JSON.stringify({ name: job.name, type: job.type, server: job.server, read: job.seen, settings: job.config }, null, 2)], { type: "application/json" }));
        link.download = `${job.name.replace(/[^\w.-]+/g, "_")}.json`;
        link.click();
        URL.revokeObjectURL(link.href);
      };
      return (
        <div className="space-y-4">
          <BackButton to="/app/plans" label={PAGES.plans} />
          <Heading title={job.name} note={`${job.server}. Settings read ${when(job.seen)}.`}>
            <Link className="btn" to={jobPath(job)}>Job runs</Link><button className="btn" onClick={download}>Export settings</button>
          </Heading>
          <Tabs value={tab} onChange={setTab} tabs={[["overview", "Settings"], ["edit", "Edit"], ["compare", "Compare"], ["changes", "Changes", data.changes.length]]} />
          {tab === "overview" && <div className="panel p-4"><Facts items={Object.entries(LABELS).map(([key, label]) => [label, show(job.config[key])])} /></div>}
          {tab === "edit" && (data.read_only_reason ? <Notice>{data.read_only_reason}</Notice> : <>
            <Editor key={JSON.stringify(job.config)} data={data} onSent={resource.reload} />
            {data.requests.length > 0 && <Table empty="" head={["Requested", "By", "Status", "Detail"]} rows={data.requests.map((r, n) => <tr key={n}><td className="muted">{when(r.created_at)}</td><td>{r.requested_by}</td><td>{r.status}</td><td className="muted">{r.detail}</td></tr>)} />}
          </>)}
          {tab === "compare" && <div className="space-y-3">
            <select className="input !w-72" aria-label="Compare with" value={compare} onChange={(e) => setCompare(e.target.value)}>
              <option value="">Compare with…</option>{others.data?.jobs.filter((j) => j.job_id !== job.job_id).map((j) => <option key={j.agent_id + j.job_id} value={`${j.agent_id}|${j.job_id}`}>{j.name}</option>)}
            </select>
            {other && <Table empty="" head={["Setting", job.name, other.name]} rows={Object.entries(LABELS).map(([key, label]) => (
              <tr key={key} className={show(job.config[key]) === show(other.config[key]) ? "" : "bg-raised font-medium"}><td className="muted">{label}</td><td>{show(job.config[key])}</td><td>{show(other.config[key])}</td></tr>))} />}
          </div>}
          {tab === "changes" && <Table empty="No change has been seen." head={["Noticed", "Origin", "What changed"]}
            rows={data.changes.map((c, n) => <tr key={n}><td className="muted">{when(c.noticed)}</td><td><Origin value={c.origin} /></td><td><Differences fields={c.fields} /></td></tr>)} />}
        </div>
      );
    }}</View>
  );
}
