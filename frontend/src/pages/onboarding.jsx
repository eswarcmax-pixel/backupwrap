import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, useResource } from "../api";
import { bytes, Facts, Heading, SearchBox, Section, Tabs, View } from "../components/kit";
import { Loading, Notice, Pill, useUi, when } from "../components/ui";
import { PAGES } from "../terms";

const EMPTY = { name: "", description: "", objects: [], repository_id: "", retention_type: "RestorePoints", retention: 7,
  indexing: false, scheduled: true, time: "22:00", days: "Everyday", retries: 3 };
const STEPS = ["Server and type", "Workloads", "Destination", "Configuration", "Retention", "Schedule", "Review"];
const keyOf = (o) => `${o.host}|${o.type}|${o.name}`;
const outcome = (r) => !r.submitted ? ["idle", "Draft"] : r.status === "completed" ? ["success", "Created and verified"]
  : ["failed", "expired"].includes(r.status) ? ["failed", r.status === "failed" ? "Failed" : "Expired"]
    : r.status === "unknown" ? ["unknown", "Unknown"] : ["running", "In progress"];

const Field = ({ label, hint, children }) => <label className="block"><span className="label">{label}</span>{children}{hint && <span className="muted mt-1 block text-xs">{hint}</span>}</label>;

function Wizard({ data, initial, onDone }) {
  const { toast, confirm } = useUi();
  const [step, setStep] = useState(0);
  const [connection, setConnection] = useState(initial.connection_id);
  const [form, setForm] = useState({ ...EMPTY, ...initial.settings });
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (change) => setForm((f) => ({ ...f, ...change }));
  const server = data.servers.find((s) => s.id === connection);
  const objects = data.objects.filter((o) => o.agent_id === server?.data_agent_id);
  const repositories = data.repositories.filter((r) => r.agent_id === server?.data_agent_id);
  const repository = repositories.find((r) => r.component_id.split(":").slice(1).join(":") === form.repository_id);
  const chosen = new Set(form.objects.map(keyOf));
  const matches = objects.filter((o) => o.name.toLowerCase().includes(search.toLowerCase())).slice(0, 100);
  const toggle = (o) => set({ objects: chosen.has(keyOf(o)) ? form.objects.filter((x) => keyOf(x) !== keyOf(o))
    : [...form.objects, { host: o.host, name: o.name, type: o.type, object_id: o.object_id }] });
  const missing = [!server && "a server", server?.reason && "a server that accepts new jobs", !form.objects.length && "workloads",
    !repository && "a repository", !form.name.trim() && "a job name"].filter(Boolean);

  async function send(submit) {
    if (submit && !await confirm({ title: `Create “${form.name}” on ${server.name}?`, action: "Create job",
      body: `This creates a backup job on the backup server, protecting ${form.objects.length} workload(s). It does not run it now.` })) return;
    setBusy(true);
    try {
      const { id } = await api("/onboarding/requests", { connection_id: connection, settings: form });
      if (initial.id) await api(`/onboarding/requests/${initial.id}`, undefined, "DELETE");
      toast(submit ? (await api(`/onboarding/requests/${id}/submit`, {})).message : "Draft saved.", "success");
      onDone(submit ? "history" : "drafts");
    } catch (e) {
      toast(e.message, "error");
      if (submit) onDone("drafts");  // the draft was saved and can be corrected
    } finally { setBusy(false); }
  }

  async function saveTemplate() {
    try {
      await api("/onboarding/templates", { name: form.name.trim(), settings: form });
      toast("Template saved. Server, repository and workloads are not part of it.", "success");
    } catch (e) { toast(e.message, "error"); }
  }

  return (
    <section className="panel space-y-4 p-4">
      <ol className="flex flex-wrap gap-1.5" aria-label="Steps">
        {STEPS.map((name, n) => <li key={name}><button className={`btn btn-sm ${n === step ? "btn-primary" : ""}`} aria-current={n === step ? "step" : undefined} onClick={() => setStep(n)}>{n + 1}. {name}</button></li>)}
      </ol>
      <div className="max-w-2xl space-y-4">
        {step === 0 && <>
          <Field label="Backup server">
            <select className="input mt-1" value={connection} onChange={(e) => { setConnection(e.target.value); set({ objects: [], repository_id: "" }); }}>
              <option value="">Choose a server</option>
              {data.servers.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.vendor === "veeam" ? "Veeam" : "Commvault"})</option>)}
            </select>
          </Field>
          {server?.reason && <Notice>{server.reason}</Notice>}
          <Field label="Job type" hint="Other job types need settings that are not built yet. Create them in the Veeam console."><select className="input mt-1" disabled><option>VMware vSphere backup</option></select></Field>
        </>}
        {step === 1 && <>
          {!objects.length ? <Notice>The virtual infrastructure of this server has not been read yet.</Notice> : <>
            <SearchBox label="Search virtual machines" value={search} onChange={setSearch} />
            <p className="muted text-xs">{form.objects.length} chosen. Showing {matches.length} of {objects.length}.</p>
            <ul className="max-h-80 overflow-y-auto rounded-md border border-line">
              {matches.map((o) => <li key={keyOf(o)}><label className="flex cursor-pointer items-center gap-2 border-b border-line px-3 py-1.5"><input type="checkbox" checked={chosen.has(keyOf(o))} onChange={() => toggle(o)} /><span className="font-medium">{o.name}</span><span className="muted ml-auto text-xs">{o.type === "VirtualMachine" ? "Virtual machine" : o.type} · {o.host}</span></label></li>)}
            </ul>
          </>}
        </>}
        {step === 2 && <>
          <Field label="Backup repository" hint="The backup server chooses the proxies.">
            <select className="input mt-1" value={form.repository_id} onChange={(e) => set({ repository_id: e.target.value })}>
              <option value="">Choose a repository</option>
              {repositories.map((r) => <option key={r.component_id} value={r.component_id.split(":").slice(1).join(":")}>{r.name}{r.free_bytes != null ? ` — ${bytes(r.free_bytes)} free` : ""}</option>)}
            </select>
          </Field>
        </>}
        {step === 3 && <>
          <Field label="Job name"><input className="input mt-1" maxLength={60} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
          <Field label="Description"><input className="input mt-1" maxLength={250} value={form.description} onChange={(e) => set({ description: e.target.value })} /></Field>
          <label className="flex gap-2"><input type="checkbox" checked={form.indexing} onChange={(e) => set({ indexing: e.target.checked })} />Index guest files</label>
          <p className="muted text-xs">Application-aware processing stays off: it needs guest credentials, which BackupWrap does not handle. Turn it on in the Veeam console if needed.</p>
        </>}
        {step === 4 && <div className="grid grid-cols-2 gap-3">
          <Field label="Keep"><input type="number" min={1} max={999} className="input mt-1" value={form.retention} onChange={(e) => set({ retention: Number(e.target.value) })} /></Field>
          <Field label="Counted in"><select className="input mt-1" value={form.retention_type} onChange={(e) => set({ retention_type: e.target.value })}><option value="RestorePoints">Restore points</option><option value="Days">Days</option></select></Field>
        </div>}
        {step === 5 && <>
          <label className="flex gap-2"><input type="checkbox" checked={form.scheduled} onChange={(e) => set({ scheduled: e.target.checked })} />Run automatically</label>
          {form.scheduled && <div className="grid grid-cols-3 gap-3">
            <Field label="Start time" hint="Backup server's time zone."><input type="time" className="input mt-1" value={form.time} onChange={(e) => set({ time: e.target.value })} /></Field>
            <Field label="Days"><select className="input mt-1" value={form.days} onChange={(e) => set({ days: e.target.value })}><option value="Everyday">Every day</option><option value="WeekDays">Weekdays</option></select></Field>
            <Field label="Retries"><input type="number" min={0} max={10} className="input mt-1" value={form.retries} onChange={(e) => set({ retries: Number(e.target.value) })} /></Field>
          </div>}
        </>}
        {step === 6 && <>
          <Section title="What will be created">
            <Facts items={[["Server", server?.name], ["Type", "VMware vSphere backup"], ["Job name", form.name], ["Workloads", form.objects.map((o) => o.name).join(", ")],
              ["Repository", repository?.name], ["Retention", `${form.retention} ${form.retention_type === "Days" ? "days" : "restore points"}`],
              ["Schedule", form.scheduled ? `${form.days === "WeekDays" ? "Weekdays" : "Every day"} at ${form.time}, ${form.retries} retries` : "Not scheduled"], ["Guest file indexing", form.indexing ? "On" : "Off"]]} />
          </Section>
          {missing.length > 0 && <Notice>Still needed: {missing.join(", ")}.</Notice>}
          {server?.reason && <Notice>{server.reason}</Notice>}
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" disabled={busy || missing.length > 0} onClick={() => send(true)}>Submit</button>
            <button className="btn" disabled={busy || !server} onClick={() => send(false)}>Save draft</button>
            <button className="btn" disabled={busy || !form.name.trim()} onClick={saveTemplate}>Save as template</button>
          </div>
        </>}
      </div>
      <div className="flex gap-2 border-t border-line pt-3">
        <button className="btn" onClick={() => (step ? setStep(step - 1) : onDone("new"))}>{step ? "Back" : "Cancel"}</button>
        {step < STEPS.length - 1 && <button className="btn btn-primary" onClick={() => setStep(step + 1)}>Next</button>}
      </div>
    </section>
  );
}

/** Commvault: a new subclient with a storage policy, or a plan for a subclient that exists. */
function CommvaultProtect({ data, initial, onDone }) {
  const { toast, confirm } = useUi();
  const [connection, setConnection] = useState(initial.connection_id);
  const [form, setForm] = useState({ ...EMPTY, backupset: "", subclient: "", paths: [], policy: "", plan: "", ...initial.settings });
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState((initial.settings.paths ?? []).join("\n"));
  const set = (change) => setForm((f) => ({ ...f, ...change }));
  const server = data.servers.find((s) => s.id === connection);
  const mine = (type) => data.commvault.filter((c) => c.type === type && c.agent_id === server?.data_agent_id);
  const [fresh, setFresh] = useState(!initial.settings.subclient);
  const paths = text.split("\n").map((p) => p.trim()).filter(Boolean);
  const settings = fresh ? { ...form, subclient: "", plan: "", paths } : { ...form, backupset: "", policy: "", name: "", paths: [] };
  const missing = [!server && "a server", ...(fresh
    ? [!form.backupset && "a backup set", !form.name.trim() && "a subclient name", !paths.length && "content", !form.policy && "a storage policy"]
    : [!form.subclient && "a subclient", !form.plan && "a plan"])].filter(Boolean);
  const chosen = data.commvault.find((c) => c.component_id === (fresh ? form.backupset : form.subclient) && c.agent_id === server?.data_agent_id);

  async function send(submit) {
    if (submit && !await confirm({ title: fresh ? `Add subclient “${form.name}”?` : `Assign ${form.plan} to ${chosen?.name}?`, action: "Request",
      body: fresh ? `In ${chosen?.name}. Content: ${paths.join(", ")}. Storage policy: ${form.policy}.` : "The subclient takes its content, schedule and retention from the plan, replacing its own." })) return;
    setBusy(true);
    try {
      const { id } = await api("/onboarding/requests", { connection_id: connection, settings });
      if (initial.id) await api(`/onboarding/requests/${initial.id}`, undefined, "DELETE");
      toast(submit ? (await api(`/onboarding/requests/${id}/submit`, {})).message : "Draft saved.", "success");
      onDone(submit ? "history" : "drafts");
    } catch (e) { toast(e.message, "error"); if (submit) onDone("drafts"); }
    finally { setBusy(false); }
  }

  const select = (label, value, change, options, empty) => (
    <Field label={label}><select className="input mt-1" value={value} onChange={(e) => change(e.target.value)}>
      <option value="">{empty}</option>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select></Field>
  );
  return (
    <section className="panel max-w-2xl space-y-4 p-4">
      {select("CommCell connection", connection, (v) => { setConnection(v); set({ backupset: "", subclient: "", plan: "", policy: "" }); }, data.servers.filter((s) => s.vendor === "commvault").map((s) => [s.id, s.name]), "Choose a server")}
      {server?.reason && <Notice>{server.reason}</Notice>}
      <div className="flex gap-4"><label className="flex gap-2"><input type="radio" checked={fresh} onChange={() => setFresh(true)} />New subclient</label><label className="flex gap-2"><input type="radio" checked={!fresh} onChange={() => setFresh(false)} />Plan for an existing subclient</label></div>
      {fresh ? <>
        {select("Client, agent and backup set", form.backupset, (v) => set({ backupset: v }), mine("backupset").map((c) => [c.component_id, c.name]), "Choose a backup set")}
        <Field label="Subclient name"><input className="input mt-1" maxLength={60} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
        <Field label="Content, one path per line" hint="Exclusions and filters are not set here; use Command Center."><textarea className="input mt-1" rows={3} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        {select("Storage policy", form.policy, (v) => set({ policy: v }), mine("storagepolicy").map((c) => [c.name, c.name]), "Choose a storage policy")}
      </> : <>
        {select("Subclient", form.subclient, (v) => set({ subclient: v }), mine("subclient").map((c) => [c.component_id, c.name]), "Choose a subclient")}
        {select("Plan", form.plan, (v) => set({ plan: v }), mine("plan").map((c) => [c.name, c.name]), "Choose a plan")}
      </>}
      {missing.length > 0 && <Notice>Still needed: {missing.join(", ")}.</Notice>}
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={busy || missing.length > 0 || !!server?.reason} onClick={() => send(true)}>Submit for approval</button>
        <button className="btn" disabled={busy || !server} onClick={() => send(false)}>Save draft</button>
        <button className="btn" onClick={() => onDone("new")}>Cancel</button>
      </div>
    </section>
  );
}

const Table = ({ head, rows, empty }) => !rows.length ? <p className="panel muted p-4">{empty}</p> : (
  <div className="panel overflow-x-auto"><table className="table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows}</tbody></table></div>
);

export default function Onboarding() {
  const resource = useResource("/onboarding", 10);
  const { toast, confirm } = useUi();
  const [params, setParams] = useSearchParams();
  const [wizard, setWizard] = useState(null);
  const tab = params.get("tab") || "new";
  const go = (name) => { setWizard(null); setParams({ tab: name }, { replace: true }); resource.reload(); };

  async function remove(id) {
    if (!await confirm({ title: "Delete this draft?", body: "Nothing on the backup server changes.", action: "Delete", danger: true })) return;
    try { await api(`/onboarding/requests/${id}`, undefined, "DELETE"); resource.reload(); } catch (e) { toast(e.message, "error"); }
  }

  if (!resource.data) return resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;
  return (
    <View resource={resource}>{(data) => {
      const drafts = data.requests.filter((r) => !r.submitted), sent = data.requests.filter((r) => r.submitted);
      const start = (connection_id = "", settings = {}, id) => { setWizard({ connection_id, settings, id, key: Math.random() }); setParams({ tab: "new" }, { replace: true }); };
      const only = data.servers.filter((s) => !s.reason);
      const fallback = only.length === 1 ? only[0].id : "";
      return (
        <div className="space-y-4">
          <Heading title={PAGES.onboarding} note="Protect workloads with a new backup job. Approval rules apply before anything is sent." />
          <Tabs value={tab} onChange={go} tabs={[["new", "New job"], ["candidates", "Without a known backup", data.candidates.length], ["templates", "Templates", data.templates.length], ["drafts", "Drafts", drafts.length], ["history", "History", sent.length]]} />
          {tab === "new" && (wizard ? (data.servers.find((s) => s.id === wizard.connection_id)?.vendor === "commvault" || wizard.commvault
            ? <CommvaultProtect key={wizard.key} data={data} initial={wizard} onDone={go} /> : <Wizard key={wizard.key} data={data} initial={wizard} onDone={go} />) : (
            <div className="space-y-3">
              <div className="panel space-y-3 p-4">
                <div className="flex flex-wrap gap-2"><button className="btn btn-primary" onClick={() => start(fallback)}>Start a new Veeam backup job</button>
                  <button className="btn" onClick={() => { setWizard({ connection_id: "", settings: {}, commvault: true, key: Math.random() }); setParams({ tab: "new" }, { replace: true }); }}>Protect with Commvault</button></div>
                <ul className="space-y-1 text-[13px]">{data.servers.map((s) => <li key={s.id} className="flex flex-wrap gap-2"><Pill state={s.reason ? "idle" : "success"} label={s.reason ? "Not available" : "Ready"} /><strong>{s.name}</strong><span className="muted">{s.reason || (s.vendor === "veeam" ? "New VMware backup jobs can be created." : "Subclients can be added and plans assigned.")}</span></li>)}</ul>
                {!data.servers.length && <p className="muted">No server is connected in BackupWrap. Servers read by a collector from its own file cannot take new jobs. <Link className="link" to="/app/servers">{PAGES.servers}</Link></p>}
              </div>
              <p className="muted text-xs">Adding a workload to an existing Veeam job and importing are not built. Use the vendor console for those, and for approvals see <Link className="link" to="/app/approvals">Approval Requests</Link>.</p>
            </div>
          ))}
          {tab === "candidates" && <>
            <Notice>These virtual machines have no backup under the same name in what BackupWrap has read. They may be protected by another product, by a job on a folder or cluster not yet run, or under another name. Check before acting.</Notice>
            <Table empty="Every virtual machine read from the servers has a backup under the same name." head={["Virtual machine", "vCenter or host", ""]}
              rows={data.candidates.map((o) => { const server = data.servers.find((s) => s.data_agent_id === o.agent_id); return (
                <tr key={`${o.agent_id}|${keyOf(o)}`}><td className="font-medium">{o.name}</td><td className="muted">{o.host}</td>
                  <td className="text-right">{server && !server.reason && <button className="btn btn-sm" onClick={() => start(server.id, { name: `${o.name} backup`, objects: [{ host: o.host, name: o.name, type: o.type, object_id: o.object_id }] })}>Protect</button>}</td></tr>); })} />
          </>}
          {tab === "templates" && <Table empty="No templates. Save one from the last step of a new job." head={["Template", "Version", "Saved by", "Saved", ""]}
            rows={data.templates.map((t) => <tr key={t.name}><td className="font-medium">{t.name}</td><td>{t.version}</td><td className="muted">{t.saved_by}</td><td className="muted">{when(t.saved_at)}</td>
              <td className="text-right"><button className="btn btn-sm" onClick={() => start(fallback, t.settings)}>Use</button></td></tr>)} />}
          {tab === "drafts" && <Table empty="No drafts." head={["Job name", "Server", "Saved by", "Changed", ""]}
            rows={drafts.map((r) => <tr key={r.id}><td className="font-medium">{r.settings.name || r.settings.plan || "Unnamed"}</td><td>{r.server}</td><td className="muted">{r.created_by}</td><td className="muted">{when(r.updated_at)}</td>
              <td className="space-x-2 text-right"><button className="btn btn-sm" onClick={() => start(r.connection_id, r.settings, r.id)}>Continue</button><button className="btn btn-sm" onClick={() => remove(r.id)}>Delete</button></td></tr>)} />}
          {tab === "history" && <Table empty="Nothing has been submitted." head={["Job name", "Server", "Submitted by", "Result", "Detail"]}
            rows={sent.map((r) => <tr key={r.id}><td className="font-medium">{r.settings.name || r.settings.plan}</td><td>{r.server}</td><td className="muted">{r.created_by}</td><td><Pill state={outcome(r)[0]} label={outcome(r)[1]} /></td><td className="muted">{r.detail}</td></tr>)} />}
        </div>
      );
    }}</View>
  );
}
