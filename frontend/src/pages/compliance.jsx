import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { Facts, Figures, Heading, Select, unique, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Pill, when } from "../components/ui";
import { BreakdownTable, percent, ProtectionState } from "./protection";
import { PAGES } from "../terms";

const iso = (d) => d.toISOString().slice(0, 10);
const duration = (seconds) => (seconds >= 3600 ? `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} min` : `${Math.floor(seconds / 60)} min`);

export default function Compliance() {
  const [days, setDays] = useState("30");
  const [criticality, setCriticality] = useState("");
  const [source, setSource] = useState("");
  const { site } = useSite();
  const last = new Date(), first = new Date(last - (days - 1) * 864e5);
  const query = new URLSearchParams({ first: iso(first), last: iso(last), tz: Intl.DateTimeFormat().resolvedOptions().timeZone, criticality, source });
  const resource = useResource(`/compliance?${query}`, 60);
  return (
    <>
      <Heading title={PAGES.compliance} note="Objectives, what met them, and the workloads behind every number.">
        <select className="input !w-auto" aria-label="Period" value={days} onChange={(e) => setDays(e.target.value)}>
          <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option>
        </select>
        <Select label="Vendor" value={source} onChange={setSource} options={Object.entries(PRODUCTS).map(([k, v]) => [k, v.label])} />
        <Select label="Criticality" value={criticality} onChange={setCriticality} options={["critical", "high", "standard", "low"].map((c) => [c, c])} />
      </Heading>
      <View resource={resource}>{(data) => <Dashboard data={data} site={site} />}</View>
    </>
  );
}

function Dashboard({ data, site }) {
  const [metric, setMetric] = useState("breached");
  const assets = data.assets.filter((a) => !a.linked_to && (!site || a.site === site));
  const s = site ? data.breakdowns.site.find((b) => b.name === site) ?? {} : data.summary;
  const LISTS = {
    coverage: ["Workloads not counted as protected", (a) => a.latest_point === null || ["stale", "disabled", "unprotected"].includes(a.state)],
    compliance: ["Workloads outside their objective", (a) => a.rpo_met === false && a.state !== "stale"],
    breached: ["Workloads past their recovery point objective", (a) => a.state === "rpo_breached"],
    critical: ["Critical workloads at risk", (a) => a.criticality === "critical" && !["healthy", "unknown", "stale"].includes(a.state)],
    unknown: ["Workloads that cannot be judged", (a) => a.state === "unknown" || a.state === "stale"],
  };
  const [title, match] = LISTS[metric];
  const list = assets.filter(match);
  const pick = (key) => ({ onClick: () => setMetric(key), active: metric === key });
  return (
    <>
      <Figures items={[
        { label: "RPO compliance", value: percent(s.rpo_compliance), note: `${s.rpo_judged ?? 0} judged`, ...pick("compliance") },
        { label: "Coverage", value: percent(s.coverage), note: `${s.protected ?? 0} of ${s.workloads ?? 0}`, ...pick("coverage") },
        { label: "RPO breached", value: s.rpo_breached ?? 0, tone: "bad", ...pick("breached") },
        { label: "Critical at risk", value: s.critical_at_risk ?? 0, tone: "bad", ...pick("critical") },
        { label: "Unknown or stale", value: s.unknown ?? 0, ...pick("unknown") },
      ]} />
      <Panel title={title} aside={<span className="muted text-xs tabular-nums">{list.length}</span>} flush>
        <div className="max-h-80 overflow-auto">
          <table className="table">
            <thead><tr><th>Workload</th><th>Protection</th><th>Criticality</th><th>Newest restore point</th><th>Why</th></tr></thead>
            <tbody>
              {list.map((a) => <tr key={a.id}><td><Link className="link" to={`/app/protection?open=${a.id}`}>{a.name}</Link></td><td><ProtectionState state={a.state} /></td><td className="capitalize">{a.criticality}</td><td>{a.latest_point ? ago(a.latest_point) : "—"}</td><td className="muted">{a.reason}</td></tr>)}
              {!list.length && <tr><td colSpan={5} className="muted !py-6 text-center">None.</td></tr>}
            </tbody>
          </table>
        </div>
      </Panel>
      <div className="grid gap-4 xl:grid-cols-3">
        <Panel title="RPO compliance by day" hint={site ? "All sites" : "Share of judged workloads within objective"} className="xl:col-span-2">
          {data.trend.length ? (
            <div className="h-56" role="img" aria-label={`RPO compliance per day: ${data.trend.map((d) => `${d.day} ${percent(d.compliance)}`).join(", ")}`}>
              <ResponsiveContainer>
                <BarChart data={data.trend} margin={{ left: -16, right: 4 }}>
                  <CartesianGrid vertical={false} stroke="var(--line)" />
                  <XAxis dataKey="day" tickFormatter={(d) => d.slice(5)} tickLine={false} axisLine={false} fontSize={11} stroke="var(--ink-3)" />
                  <YAxis domain={[0, 100]} unit="%" tickLine={false} axisLine={false} fontSize={11} stroke="var(--ink-3)" />
                  <Tooltip formatter={(v, _, item) => [`${v}% (${item.payload.met} of ${item.payload.judged})`, "Within objective"]} cursor={{ fill: "var(--raised)" }} contentStyle={{ background: "var(--elevated)", borderColor: "var(--line-strong)", borderRadius: 6, fontSize: 12 }} />
                  <Bar dataKey="compliance" fill="var(--accent-fill)" radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="muted py-12 text-center text-[13px]">No day has an objective to judge yet. Assign one under Protected Workloads → Objectives.</p>}
        </Panel>
        <Panel title="In this period">
          <Facts items={[["Success rate", `${percent(data.summary.success_rate)} of ${data.summary.runs} runs`], ["Failed runs", data.summary.failed], ["Jobs failing 3+ times", data.summary.repeated_failures],
            ["Mean duration", data.summary.mean_duration == null ? "—" : duration(data.summary.mean_duration)], ["RPO violations", data.summary.violations], ["Time in violation", duration(data.summary.violation_seconds)], ["RTO performance", "Not measured"]]} />
        </Panel>
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <BreakdownTable title="By vendor" rows={data.breakdowns.source} label={(n) => PRODUCTS[n]?.label ?? "Imported"} />
        <BreakdownTable title="By site" rows={data.breakdowns.site} />
        <BreakdownTable title="By workload type" rows={data.breakdowns.kind} />
        <Panel title="Violations in this period" flush>
          <table className="table">
            <thead><tr><th>Workload</th><th>Started</th><th>Ended</th></tr></thead>
            <tbody>{data.violations.map((v) => <tr key={v.asset_id + v.started}><td><Link className="link" to={`/app/protection?open=${v.asset_id}`}>{v.name}</Link></td><td>{when(v.started)}</td><td>{v.ended ? when(v.ended) : "Open"}</td></tr>)}
              {!data.violations.length && <tr><td colSpan={3} className="muted !py-6 text-center">None recorded.</td></tr>}</tbody>
          </table>
        </Panel>
      </div>
      <Panel title="Open protection alerts" aside={<Link className="link text-xs" to="/app/incidents">{PAGES.alerts}</Link>}>
        {data.incidents.length ? <ul className="space-y-1.5 text-[13px]">{data.incidents.map((i) => <li key={i.id} className="flex items-center gap-2"><Pill state={i.severity} /><Link className="link" to={`/app/protection?open=${i.component_id.slice(6)}`}>{i.title}</Link><span className="muted">{ago(i.opened_at)}</span></li>)}</ul> : <p className="muted text-[13px]">None open.</p>}
      </Panel>
      <Panel title="Definitions"><Facts items={Object.entries(data.definitions).map(([k, v]) => [k.replaceAll("_", " "), v])} /></Panel>
    </>
  );
}
