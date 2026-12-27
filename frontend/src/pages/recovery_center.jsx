import { useState } from "react";
import { Link } from "react-router-dom";
import { api, useResource } from "../api";
import { Heading, Section, Tabs, View } from "../components/kit";
import { Notice, useUi, when } from "../components/ui";
import { actionLabel, PAGES } from "../terms";

const CHECKS = { application_verified: "Application verified working", recovered: "Recovered, application not checked", failed: "Verification failed", not_tested: "Not tested" };
const KEY = (request) => request.payload?.check?.result ?? "not_tested";

/** Publish a copy of the machine in one restore point, or stop publishing it. */
export function RecoveryActions({ asset, point }) {
  const target = { agent_id: asset.agent_id, source: asset.source, component_id: `restorepoint:${point.point_id}` };
  const resource = useResource(asset.agent_id ? `/infrastructure/operations?${new URLSearchParams(target)}` : "/recovery/executions", 10);
  const { toast, confirm } = useUi();
  const risky = point.malware && point.malware !== "Clean";
  const [form, setForm] = useState({ name: `${asset.name}-recovered`, scan: risky, power_on: false, reason: "" });
  const data = resource.data;
  if (!asset.agent_id || !data?.offered) return resource.error ? <p className="muted text-[13px]">{resource.error}</p> : null;

  async function send(operation) {
    const start = operation === "instant_recovery";
    if (!await confirm({ title: start ? `Publish “${form.name}”?` : "Stop publishing this restore point?", action: actionLabel(operation, asset.source), danger: true,
      body: start ? "A copy is mounted from the backup under this new name, with its network disconnected. The original machine is not touched. Another person must approve." : "The published copy and anything changed on it are removed." })) return;
    try { toast((await api("/infrastructure/operations", { ...target, operation, ...(start ? form : {}) })).message, "success"); resource.reload(); }
    catch (e) { toast(e.message, "error"); resource.reload(); }
  }

  return (
    <Section title="Instant Recovery">
      {risky && <Notice>This point is marked {point.malware}. It can only be published with an antivirus scan, and should not be treated as clean.</Notice>}
      {data.reason ? <p className="muted text-[13px]">{data.reason}</p> : !data.offered.length ? <p className="muted text-[13px]">The backup server does not allow Instant Recovery of this point.</p> : (
        <div className="max-w-xl space-y-3">
          <label className="block"><span className="label">Name of the recovered copy</span><input className="input mt-1" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label className="block"><span className="label">Reason</span><input className="input mt-1" maxLength={200} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
          <label className="flex gap-2 text-[13px]"><input type="checkbox" checked={form.scan} disabled={risky} onChange={(e) => setForm({ ...form, scan: e.target.checked })} />Scan with antivirus first (Secure Restore); abort if something is found</label>
          <label className="flex gap-2 text-[13px]"><input type="checkbox" checked={form.power_on} onChange={(e) => setForm({ ...form, power_on: e.target.checked })} />Power the copy on</label>
          <div className="flex gap-2">
            <button className="btn btn-primary" disabled={!form.name.trim()} onClick={() => send("instant_recovery")}>Request recovery</button>
            <button className="btn" onClick={() => send("instant_recovery_stop")}>Stop publishing</button>
          </div>
        </div>
      )}
      {data.history.length > 0 && <p className="mt-2 text-[13px]"><Link className="link" to="/app/recovery-center">{data.history.length} earlier request(s) for this point</Link></p>}
    </Section>
  );
}

export default function RecoveryCenter() {
  const resource = useResource("/recovery/executions", 10);
  const { toast } = useUi();
  const [tab, setTab] = useState("all");

  async function record(id, result) {
    try { await api(`/recovery/executions/${id}/check`, { result }); resource.reload(); } catch (e) { toast(e.message, "error"); }
  }

  return (
    <View resource={resource}>{({ executions }) => {
      const groups = { all: executions, active: executions.filter((x) => ["queued", "dispatched", "accepted", "running"].includes(x.status)),
        recovery: executions.filter((x) => x.action.startsWith("instant")), failover: executions.filter((x) => x.action.startsWith("fail")) };
      return (
        <div className="space-y-4">
          <Heading title={PAGES.recovery_center} note="Recoveries and failovers requested through BackupWrap." />
          <Notice tone="info">Start a recovery from a <Link className="link" to="/app/recovery">restore point</Link>, a failover from a replica under <Link className="link" to="/app/infrastructure">infrastructure</Link>. File, database and application restores, and all Commvault recovery, are done in the vendor console. SureBackup verification is not available through the API.</Notice>
          <Tabs value={tab} onChange={setTab} tabs={[["all", "All", executions.length], ["active", "Active", groups.active.length], ["recovery", "Instant Recovery", groups.recovery.length], ["failover", "Failover and failback", groups.failover.length]]} />
          {!groups[tab].length ? <p className="panel muted p-4">Nothing here.</p> : groups[tab].map((x) => (
            <article key={x.id} className="panel p-4">
              <Section title={`${actionLabel(x.action, x.source)} · ${x.job_name}`}>
                <p className="text-[13px]"><strong>{x.status}</strong> <span className="muted">· {x.server} · requested by {x.requested_by}{x.approved_by && `, approved by ${x.approved_by}`} · {when(x.created_at)}</span></p>
                <p className="muted text-[13px]">{x.detail}</p>
                {x.payload?.name && <p className="text-[13px]">Published as {x.payload.name}. {x.payload.reason}</p>}
                {["instant_recovery", "failover_now"].includes(x.action) && x.status === "completed" && (
                  <label className="mt-2 flex items-center gap-2 text-[13px]"><span className="label">What was verified</span>
                    <select className="input !w-auto" value={KEY(x)} onChange={(e) => record(x.id, e.target.value)}>{Object.entries(CHECKS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
                    {x.payload?.check && <span className="muted">by {x.payload.check.by}, {when(x.payload.check.at)}</span>}
                  </label>
                )}
              </Section>
            </article>
          ))}
        </div>
      );
    }}</View>
  );
}
