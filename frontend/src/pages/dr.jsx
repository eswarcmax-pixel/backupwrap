import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { can } from "../components/shell";
import { Heading, Section, View } from "../components/kit";
import { Notice, Pill, useUi, when } from "../components/ui";
import { componentPath, workloadPath } from "../paths";
import { PAGES } from "../terms";

const STATE = { done: ["success", "Done"], skipped: ["warning", "Skipped"], ready: ["success", "Ready"], blocked: ["failed", "Blocked"], unknown: ["unknown", "Unknown"], passed: ["success", "Passed"], partial: ["warning", "Partial"], failed: ["failed", "Failed"] };
const State = ({ value }) => <Pill state={STATE[value][0]} label={STATE[value][1]} />;
const EMPTY = { name: "", description: "", rpo_hours: 24, rto_hours: 4, steps: [], version: 0 };
const TYPES = { failover: "Fail over a replica", recovery: "Recover a workload", manual: "Manual step" };

function Editor({ plan, data, onDone, onCancel }) {
  const { toast } = useUi();
  const [form, setForm] = useState(plan);
  const set = (change) => setForm({ ...form, ...change });
  const step = (i, change) => set({ steps: form.steps.map((s, n) => (n === i ? { ...s, ...change } : s)) });
  const move = (i, by) => { const steps = [...form.steps]; const [taken] = steps.splice(i, 1); steps.splice(i + by, 0, taken); set({ steps }); };
  async function save(e) {
    e.preventDefault();
    const body = { ...form, rpo_hours: Number(form.rpo_hours), rto_hours: Number(form.rto_hours) };
    try { await api(form.id ? `/dr/plans/${form.id}` : "/dr/plans", body, form.id ? "PUT" : "POST"); onDone(); } catch (err) { toast(err.message, "error"); }
  }
  return (
    <form className="panel space-y-3 p-4" onSubmit={save}>
      <div className="grid gap-3 sm:grid-cols-4">
        <label className="block sm:col-span-2"><span className="label">Plan name</span><input className="input mt-1" required maxLength={80} value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label className="block"><span className="label">RPO, hours</span><input type="number" min={1} className="input mt-1" value={form.rpo_hours} onChange={(e) => set({ rpo_hours: e.target.value })} /></label>
        <label className="block"><span className="label">RTO, hours</span><input type="number" min={1} className="input mt-1" value={form.rto_hours} onChange={(e) => set({ rto_hours: e.target.value })} /></label>
      </div>
      <input className="input" aria-label="Description" placeholder="Description" maxLength={500} value={form.description} onChange={(e) => set({ description: e.target.value })} />
      <ol className="space-y-2">{form.steps.map((s, i) => (
        <li key={i} className="grid items-center gap-2 sm:grid-cols-[2rem_1fr_1fr_auto]">
          <span className="muted text-[13px]">{i + 1}.</span>
          <input className="input" aria-label="Step title" required maxLength={120} placeholder={TYPES[s.type]} value={s.title} onChange={(e) => step(i, { title: e.target.value })} />
          {s.type === "failover" ? (
            <select className="input" required aria-label="Replica" value={s.component_id ? `${s.agent_id}|${s.component_id}` : ""} onChange={(e) => { const [agent_id, component_id] = e.target.value.split("|"); step(i, { agent_id, component_id }); }}>
              <option value="">Choose a replica</option>{data.replicas.map((r) => <option key={r.agent_id + r.component_id} value={`${r.agent_id}|${r.component_id}`}>{r.name}</option>)}
            </select>
          ) : s.type === "recovery" ? (
            <select className="input" required aria-label="Workload" value={s.asset_id} onChange={(e) => step(i, { asset_id: e.target.value })}>
              <option value="">Choose a workload</option>{data.workloads.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          ) : <input className="input" aria-label="Instructions" maxLength={1000} placeholder="What the person does" value={s.note} onChange={(e) => step(i, { note: e.target.value })} />}
          <span className="space-x-1 whitespace-nowrap">
            <button type="button" className="btn btn-sm" disabled={!i} onClick={() => move(i, -1)} aria-label="Move up">↑</button>
            <button type="button" className="btn btn-sm" disabled={i === form.steps.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</button>
            <button type="button" className="btn btn-sm" onClick={() => set({ steps: form.steps.filter((_, n) => n !== i) })}>Remove</button>
          </span>
        </li>
      ))}</ol>
      <div className="flex flex-wrap gap-2">
        {Object.entries(TYPES).map(([type, label]) => <button key={type} type="button" className="btn btn-sm" onClick={() => set({ steps: [...form.steps, { type, title: "", note: "", agent_id: "", component_id: "", asset_id: "" }] })}>+ {label}</button>)}
        <span className="grow" />
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" disabled={!form.steps.length}>Save plan</button>
      </div>
    </form>
  );
}

function Run({ run, reload }) {
  const { toast, confirm } = useUi();
  const [note, setNote] = useState("");
  const at = run.results.length;
  const step = run.steps[at];
  const work = async (job) => { try { const reply = await job(); if (reply?.message) toast(reply.message, "success"); setNote(""); reload(); } catch (e) { toast(e.message, "error"); reload(); } };
  const record = (action) => work(() => api(`/dr/runs/${run.id}/steps/${at + 1}`, { action, note }));
  async function request() {
    if (!await confirm({ title: `Fail over for “${step.title}”?`, body: "This changes production once a second person approves it.", action: "Request failover", danger: true })) return;
    record("request");
  }
  return (
    <article className="panel space-y-2 p-4">
      <header className="flex flex-wrap items-center gap-2">
        <div className="grow"><h2 className="font-semibold">{run.name}: {run.status === "running" ? `step ${at + 1} of ${run.steps.length}` : run.status}</h2><p className="muted text-xs">Version {run.version} · started {when(run.started_at)} by {run.started_by}</p></div>
        {run.status === "running" && <button className="btn btn-sm" onClick={async () => { if (await confirm({ title: "Stop this run?", body: "Operations already sent are not undone.", action: "Stop", danger: true })) work(() => api(`/dr/runs/${run.id}/abort`, {})); }}>Stop run</button>}
      </header>
      <ol className="list-decimal space-y-1 pl-5 text-[13px]">{run.steps.map((s, i) => (
        <li key={i}><strong>{s.title}</strong> {run.results[i] && <><State value={run.results[i].result} /> <span className="muted">{run.results[i].by} {run.results[i].note}</span></>}</li>
      ))}</ol>
      {run.status === "running" && (
        <div className="space-y-2 border-t border-line pt-2 text-[13px]">
          <p>Now: <strong>{step.title}</strong>{step.note && <span className="muted"> · {step.note}</span>}{step.type === "recovery" && <> · <Link className="link" to={workloadPath(step.asset_id)}>open the workload to recover it</Link></>}</p>
          {run.operation && <p className="muted">Failover {run.operation.status}, requested by {run.operation.requested_by}. {run.operation.detail}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {step.type === "failover" && <button className="btn btn-sm" onClick={request}>Request failover</button>}
            <input className="input !w-72" aria-label="Note" placeholder="Note (needed if not done)" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="btn btn-sm btn-primary" onClick={() => record("done")}>Done</button>
            <button className="btn btn-sm" onClick={() => record("failed")}>Failed</button>
            <button className="btn btn-sm" onClick={() => record("skipped")}>Skip</button>
          </div>
        </div>
      )}
    </article>
  );
}

function PlanCard({ plan, data, manage, onEdit, reload }) {
  const { toast, confirm } = useUi();
  const [drill, setDrill] = useState({ result: "passed", minutes: "", note: "" });
  const run = async (work) => { try { await work(); reload(); } catch (e) { toast(e.message, "error"); } };
  const last = plan.drills.find((d) => d.kind === "dry_run");
  const link = (s) => {
    if (s.type === "recovery") return <Link className="link" to={workloadPath(s.asset_id)}>{data.workloads.find((w) => w.id === s.asset_id)?.name ?? "workload gone"}</Link>;
    const replica = data.replicas.find((r) => r.agent_id === s.agent_id && r.component_id === s.component_id);
    return s.type === "manual" ? <span className="muted">{s.note}</span> : replica ? <Link className="link" to={componentPath({ ...replica, source: "veeam" })}>{replica.name}</Link> : <span className="muted">replica gone</span>;
  };
  return (
    <article className="panel space-y-3 p-4">
      <header className="flex flex-wrap items-center gap-2">
        <div className="grow"><h2 className="font-semibold">{plan.name}</h2><p className="muted text-xs">Version {plan.version} · RPO {plan.rpo_hours} h · RTO {plan.rto_hours} h {plan.description && `· ${plan.description}`}</p></div>
        {manage && <>
          <button className="btn btn-sm" onClick={() => run(async () => { await api(`/dr/plans/${plan.id}/dry-run`, {}); })}>Dry run</button>
          <button className="btn btn-sm" onClick={async () => { if (await confirm({ title: `Start a run of “${plan.name}”?`, body: "Nothing happens by itself. You take each step, and failovers need approval.", action: "Start run" })) run(async () => { await api(`/dr/plans/${plan.id}/runs`, {}); }); }}>Start run</button>
          <button className="btn btn-sm" onClick={onEdit}>Edit</button>
          <button className="btn btn-sm" onClick={() => run(async () => { if (await confirm({ title: `Delete “${plan.name}”?`, body: "Its versions and drill records are deleted too.", action: "Delete", danger: true })) await api(`/dr/plans/${plan.id}`, undefined, "DELETE"); })}>Delete</button>
        </>}
      </header>
      <p className="text-[13px]">{plan.exercised ? <>Last exercised {when(plan.exercised.at)}: <State value={plan.exercised.result} />{!plan.exercised.current && " The plan has changed since."}{plan.exercised.within_rto === false && " It took longer than the RTO."}</> : "Never exercised."}</p>
      <ol className="list-decimal space-y-1 pl-5 text-[13px]">{plan.steps.map((s, i) => {
        const found = last?.version === plan.version ? last.findings[i] : null;
        return <li key={i}><strong>{s.title}</strong> · {link(s)} {found && <><State value={found.state} /> <span className="muted">{found.detail}</span></>}</li>;
      })}</ol>
      {last && <p className="muted text-xs">Dry run {when(last.at)} by {last.by_email}{last.version !== plan.version && " of an older version"}. A dry run reads; it proves nothing about an actual recovery.</p>}
      {manage && (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`/dr/plans/${plan.id}/drills`, { ...drill, minutes: drill.minutes === "" ? null : Number(drill.minutes) }); setDrill({ result: "passed", minutes: "", note: "" }); }); }}>
          <span className="label">Record an exercise</span>
          <select className="input !w-auto" aria-label="Result" value={drill.result} onChange={(e) => setDrill({ ...drill, result: e.target.value })}>{["passed", "partial", "failed"].map((v) => <option key={v} value={v}>{STATE[v][1]}</option>)}</select>
          <input className="input !w-28" type="number" min={0} aria-label="Minutes taken" placeholder="Minutes" value={drill.minutes} onChange={(e) => setDrill({ ...drill, minutes: e.target.value })} />
          <input className="input !w-72" required aria-label="What happened" placeholder="What happened" maxLength={2000} value={drill.note} onChange={(e) => setDrill({ ...drill, note: e.target.value })} />
          <button className="btn btn-sm">Save</button>
        </form>
      )}
      <details><summary className="muted cursor-pointer text-xs">History</summary>
        <Section title="Drills">{plan.drills.map((d, i) => <p key={i} className="text-[13px]"><span className="muted">{when(d.at)} · v{d.version} · {d.kind === "dry_run" ? "dry run" : d.kind} · {d.by_email}</span> <State value={d.result} /> {d.note}</p>)}{!plan.drills.length && <p className="muted text-[13px]">None.</p>}</Section>
        <Section title="Versions">{plan.versions.map((v) => <p key={v.version} className="muted text-[13px]">v{v.version} · {when(v.at)} · {v.by_email}</p>)}</Section>
      </details>
    </article>
  );
}

export default function DisasterRecovery() {
  const resource = useResource("/dr/plans", 60);
  const manage = can(useOutletContext(), "dr.manage");
  const [editing, setEditing] = useState(null);
  const runs = useResource("/dr/runs", 15);
  const reload = () => { resource.reload(); runs.reload(); };
  return (
    <View resource={resource}>{(data) => (
      <div className="space-y-4">
        <Heading title={PAGES.dr} note="Ordered recovery plans, checked against what the servers report.">
          {manage && !editing && <button className="btn btn-primary" onClick={() => setEditing(EMPTY)}>New plan</button>}
        </Heading>
        <Notice tone="info">A plan does not run by itself. In a run, a person takes each step, and every failover needs its approval.</Notice>
        {manage && runs.data?.runs.filter((r, i) => r.status === "running" || i < 3).map((r) => <Run key={r.id} run={r} reload={reload} />)}
        {editing && <Editor key={editing.id ?? "new"} plan={editing} data={data} onCancel={() => setEditing(null)} onDone={() => { setEditing(null); resource.reload(); }} />}
        {data.plans.map((p) => <PlanCard key={p.id} plan={p} data={data} manage={manage} reload={reload} onEdit={() => setEditing(p)} />)}
        {!data.plans.length && !editing && <p className="panel muted p-4">No plans.</p>}
      </div>
    )}</View>
  );
}
