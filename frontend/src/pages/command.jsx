import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { bytes, Figures, Heading, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Notice, Pill, STATE, when } from "../components/ui";
import { actionLabel, PAGES } from "../terms";

const short = (ms) => (ms >= 1728e5 ? `${Math.floor(ms / 864e5)} d` : `${Math.floor(ms / 36e5)} h`);
const TREND = ["success", "warning", "failed"];
const RANK = { critical: 0, failed: 1, offline: 1, warning: 2, unknown: 3, stale: 3 };
const day = (value) => new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const inFlight = (j) => ["queued", "dispatched", "accepted", "running"].includes(j.operation?.status);

function TrendTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="popover min-w-40 p-2.5 text-xs">
      <p className="mb-1.5 font-semibold">{day(point.day)}</p>
      {TREND.map((k) => (
        <p key={k} className="flex items-center gap-2"><span className="size-2 rounded-sm" style={{ background: STATE[k].color }} /><span className="muted">{STATE[k].label}</span><span className="ml-auto pl-4 tabular-nums">{point[k]}</span></p>
      ))}
    </div>
  );
}

function Trend({ trend }) {
  const [days, setDays] = useState(14);
  const data = trend.slice(-days);
  const total = data.reduce((n, d) => n + d.success + d.warning + d.failed, 0);
  const failed = data.reduce((n, d) => n + d.failed, 0);
  return (
    <Panel title="Backup results by day" hint={`${total} results, ${failed} failed. Status changes and new runs recorded each day, all sites.`}
      aside={<div className="flex gap-1">{[7, 14].map((n) => <button key={n} className={`btn btn-sm ${days === n ? "border-accent text-accent" : ""}`} aria-pressed={days === n} onClick={() => setDays(n)}>{n} days</button>)}</div>}>
      {total ? (
        <>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={data} margin={{ left: -24, top: 4 }}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis dataKey="day" tickFormatter={day} tickLine={false} axisLine={false} fontSize={11} stroke="var(--ink-3)" minTickGap={16} />
              <YAxis allowDecimals={false} tickLine={false} axisLine={false} fontSize={11} stroke="var(--ink-3)" />
              <Tooltip content={<TrendTip />} cursor={{ fill: "var(--raised)" }} />
              {TREND.map((k) => <Bar key={k} dataKey={k} stackId="day" fill={STATE[k].color} maxBarSize={28} stroke="var(--surface)" strokeWidth={1} isAnimationActive={false} />)}
            </BarChart>
          </ResponsiveContainer>
          <ul className="mt-2 flex gap-4 text-xs">{TREND.map((k) => <li key={k} className="muted flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: STATE[k].color }} />{STATE[k].label}</li>)}</ul>
        </>
      ) : <p className="muted py-16 text-center">No results recorded in the last {days} days.</p>}
    </Panel>
  );
}

export default function Command() {
  const dashboard = useResource("/dashboard", 15);
  const infrastructure = useResource("/infrastructure", 60);
  const storage = useResource("/storage", 60);
  const protection = useResource("/protection", 60);
  const { site, agents: allAgents } = useSite();

  return (
    <View resource={dashboard}>{(data) => {
      const agents = allAgents.length ? allAgents.filter((a) => !site || a.site === site) : data.agents.filter((a) => !site || a.site === site);
      const jobs = data.jobs.filter((j) => !site || j.site === site);
      const ids = new Set(agents.map((a) => a.id));
      const incidents = data.incidents.filter((i) => !site || ids.has(i.agent_id));
      const broken = data.broken.filter((b) => agents.some((a) => a.name === b.agent));
      const components = (infrastructure.data?.summary ?? []).filter((c) => !site || c.site === site);
      const stores = (storage.data?.resources ?? []).filter((r) => r.counted && (!site || r.site === site));
      const fresh = jobs.filter((j) => !j.stale);
      const finished = fresh.filter((j) => ["success", "warning", "failed"].includes(j.state));
      const good = finished.filter((j) => j.state !== "failed").length;
      const counted = (wanted) => components.filter(wanted).reduce((n, c) => n + c.n, 0);
      const online = counted((c) => c.status === "online");
      const known = counted((c) => c.status !== "unknown");
      const total = stores.reduce((n, r) => n + r.total_bytes, 0);
      const used = stores.reduce((n, r) => n + r.used_bytes, 0);
      const stale = jobs.length - fresh.length;
      const measured = protection.data && (site ? protection.data.breakdowns.site.find((s) => s.name === site) : protection.data.summary);
      const workloads = (protection.data?.assets ?? []).filter((a) => !a.linked_to && (!site || a.site === site));
      const oldest = workloads.filter((a) => a.latest_point).map((a) => a.latest_point).sort()[0];
      const share = (value) => (value == null ? "—" : `${value}%`);
      const percent = (a, b) => (b ? `${Math.floor((100 * a) / b)}%` : "—");

      const attention = [
        ...agents.filter((a) => !a.online && !a.parent_id).map((a) => ({ key: a.id, state: "offline", title: `Agent “${a.name}” is offline`, detail: `Last contact ${ago(a.last_seen)}. Its data cannot be trusted.`, to: "/app/agents" })),
        ...(data.failed_categories ?? []).filter((f) => agents.some((a) => a.name === f.agent)).map((f) => ({ key: f.agent + f.source + f.category, state: "warning", title: `${PRODUCTS[f.source].label} at ${f.agent}: ${f.category} could not be collected`, detail: f.error, to: "/app/infrastructure" })),
        ...broken.map((b) => ({ key: b.agent + b.source, state: "offline", title: `${PRODUCTS[b.source].label} at ${b.agent} cannot be read`, detail: b.error, to: "/app/servers" })),
        ...fresh.filter((j) => ["failed", "warning", "unknown"].includes(j.state)).map((j) => ({ key: j.agent_id + j.source + j.job_id, state: j.state, title: j.name,
          detail: `${PRODUCTS[j.source].label} · ${j.agent} · last run ${ago(j.last_run)}${j.message ? ` · ${j.message}` : ""}`, to: `/app/jobs?open=${encodeURIComponent(`${j.agent_id}|${j.source}|${j.job_id}`)}` })),
        ...incidents.filter((i) => !["agent_offline", "server_unreachable"].includes(i.kind)).map((i) => ({ key: i.id, state: i.severity, title: i.title, detail: `Alert raised ${ago(i.opened_at)}`, to: i.component_id?.startsWith("asset:") ? `/app/protection?open=${i.component_id.slice(6)}` : "/app/incidents" })),
      ].sort((a, b) => RANK[a.state] - RANK[b.state]);
      const active = jobs.filter((j) => (j.state === "running" && !j.stale) || inFlight(j));

      return (
        <>
          <Heading title={PAGES.dashboard} note={`${site || "All sites"} · refreshes every 15 seconds`}>
            {stale > 0 && <Pill state="stale" label={`${stale} job${stale > 1 ? "s" : ""} stale`} />}
          </Heading>
          {!agents.length && <Notice>No backup server reports {site ? "for this site" : "yet"}. <Link className="link" to="/app/servers">Add a backup server</Link> to see your backups.</Notice>}

          <Figures items={[
            { label: "Need attention", value: attention.length, tone: "bad", note: "items in the list below" },
            { label: "Backup success", value: percent(good, finished.length), note: `${good} of ${finished.length} jobs' latest finished run` },
            { label: "Infrastructure online", value: percent(online, known), note: known ? `${online} of ${known} with a known state` : "nothing reported" },
            { label: "Storage used", value: percent(used, total), note: total ? `${bytes(used)} of ${bytes(total)}` : "capacity not reported" },
            { label: "Collectors online", value: `${agents.filter((a) => a.online && !a.parent_id && !a.direct).length}/${agents.filter((a) => !a.parent_id && !a.direct).length}`, note: agents.some((a) => a.direct) ? "plus direct connections" : undefined },
          ]} />

          {measured && (
            <Figures items={[
              { label: "Protection coverage", value: share(measured.coverage), note: <Link className="link" to="/app/protection">{measured.protected} of {measured.workloads} protected</Link> },
              { label: "RPO compliance", value: share(measured.rpo_compliance), note: <Link className="link" to="/app/compliance">{measured.rpo_judged} judged</Link> },
              { label: "Critical at risk", value: measured.critical_at_risk, tone: "bad", note: <Link className="link" to="/app/compliance">of {measured.critical} critical</Link> },
              { label: "Confirmed unprotected", value: measured.unprotected, tone: "bad", note: <Link className="link" to="/app/protection">{PAGES.workloads}</Link> },
              { label: "Past RPO", value: measured.rpo_breached, tone: "bad", note: <Link className="link" to="/app/compliance">see workloads</Link> },
              { label: "Oldest latest restore point", value: oldest ? short(Date.now() - new Date(oldest)) : "—", note: <Link className="link" to="/app/recovery">age, {PAGES.restore_points}</Link> },
            ]} />
          )}

          <div className="grid gap-4 xl:grid-cols-3">
            <Panel title="Requires attention" hint="Most urgent first" className="xl:col-span-2" flush>
              <ul className="max-h-96 divide-y divide-line overflow-y-auto">
                {attention.map((item) => (
                  <li key={item.key}>
                    <Link to={item.to} className="flex items-center gap-3 px-4 py-2 hover:bg-raised">
                      <span className="w-24 shrink-0"><Pill state={item.state} /></span>
                      <span className="min-w-0"><span className="block truncate font-medium">{item.title}</span><span className="muted block truncate text-xs">{item.detail}</span></span>
                    </Link>
                  </li>
                ))}
                {!attention.length && (
                  <li className="flex items-center gap-2 p-4 text-ink-2">
                    {stale || !jobs.length ? "No current problems are known, but not all data is current." : <><CheckCircle2 className="size-4 text-ok" />No failed jobs or open alerts.</>}
                  </li>
                )}
              </ul>
            </Panel>
            <Panel title="Active now" hint="Running jobs and operations in progress" aside={<Link className="link text-xs" to="/app/live">{PAGES.running}</Link>} flush>
              <ul className="max-h-96 divide-y divide-line overflow-y-auto">
                {active.map((j) => (
                  <li key={j.agent_id + j.source + j.job_id} className="px-4 py-2">
                    <p className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate font-medium">{j.name}</span>
                      <Pill state={inFlight(j) && j.operation.status !== "running" ? "pending" : "running"} label={inFlight(j) ? `${actionLabel(j.operation.action, j.source)}: ${j.operation.status}` : undefined} /></p>
                    {j.state === "running" && j.progress != null && <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-raised" role="progressbar" aria-valuenow={j.progress} aria-valuemin={0} aria-valuemax={100}><div className="h-full bg-run" style={{ width: `${j.progress}%` }} /></div>}
                  </li>
                ))}
                {!active.length && <li className="muted p-4">Nothing is running.</li>}
              </ul>
            </Panel>
          </div>

          <div className="grid gap-4 xl:grid-cols-3">
            <div className="xl:col-span-2"><Trend trend={data.trend} /></div>
            <Panel title="By vendor" hint="Latest state of every job with current data" flush>
              <table className="table">
                <thead><tr><th>Vendor</th><th>Jobs</th><th>Failed</th><th>Warning</th><th>Running</th></tr></thead>
                <tbody>
                  {Object.entries(PRODUCTS).map(([key, p]) => {
                    const list = fresh.filter((j) => j.source === key);
                    const n = (s) => list.filter((j) => j.state === s).length;
                    return (
                      <tr key={key}><td><Link className="link" to={`/app/jobs?vendor=${key}`}>{p.label}</Link></td><td className="tabular-nums">{list.length}</td>
                        <td className={`tabular-nums ${n("failed") ? "text-bad" : ""}`}>{n("failed")}</td><td className={`tabular-nums ${n("warning") ? "text-warn" : ""}`}>{n("warning")}</td><td className="tabular-nums">{n("running")}</td></tr>
                    );
                  })}
                </tbody>
              </table>
            </Panel>
          </div>
          {data.agents.length > 0 && <p className="muted text-xs">Last agent contact: {when(data.agents.map((a) => a.last_seen).filter(Boolean).sort().at(-1))}</p>}
        </>
      );
    }}</View>
  );
}
