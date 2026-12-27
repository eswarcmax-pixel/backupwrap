import { Download } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, useResource } from "../api";
import { ago, PRODUCTS } from "../components/blocks";
import { ColumnMenu, Grid, useGridSettings } from "../components/grid";
import { bytes, Figures, Heading, SavedViews, SearchBox, Select, unique, View } from "../components/kit";
import { can, useSite } from "../components/shell";
import { Notice, STATE, useUi, when } from "../components/ui";
import { ComponentDrawer, Health, HEALTH } from "./infrastructure";
import { PAGES } from "../terms";

const TYPES = { disk: "Disk", object: "Object / cloud", hardened: "Hardened", "scale-out": "Scale-out" };
const NONE = { q: "", vendor: "", site: "", type: "", status: "" };
const keyOf = (r) => `${r.agent_id}|${r.source}|${r.component_id}`;

export function Meter({ used, total, warning = 80, critical = 90 }) {
  if (!total) return <span className="muted">Capacity not reported</span>;
  const percent = (100 * used) / total;
  const color = percent >= critical ? STATE.failed.color : percent >= warning ? STATE.warning.color : STATE.running.color;
  return (
    <span className="flex items-center gap-2">
      <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-raised" role="meter" aria-valuenow={Math.round(percent)} aria-valuemin={0} aria-valuemax={100} aria-label="Used capacity">
        <span className="block h-full" style={{ width: `${percent}%`, background: color }} />
      </span>
      <span className="w-12 text-right text-xs tabular-nums">{percent.toFixed(1)}%</span>
    </span>
  );
}

export function ForecastNote({ forecast }) {
  if (!forecast) return null;
  const period = forecast.from && `Observed ${forecast.from} to ${forecast.to} (${forecast.observations} days).`;
  return (
    <div className="my-3 rounded-lg border border-line p-3">
      <p className="font-medium">
        {forecast.status === "ok" ? `May be full in about ${forecast.days_to_full} days` : forecast.status === "insufficient" ? "Not enough history to forecast" : "No exhaustion date"}
      </p>
      <p className="muted mt-1 text-xs">
        {forecast.status === "ok" ? `Growing about ${bytes(forecast.bytes_per_day)} a day. ${forecast.confidence[0].toUpperCase()}${forecast.confidence.slice(1)} confidence.` : forecast.reason}
        {" "}{period} {forecast.status === "ok" && `Method: ${forecast.method}.`}
      </p>
    </div>
  );
}

const PERIODS = { daily: (d) => d, weekly: (d) => { const date = new Date(`${d}T00:00:00Z`); date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7)); return date.toISOString().slice(0, 10); }, monthly: (d) => d.slice(0, 7) };

export function CapacityChart({ data, total, thresholds }) {
  const [period, setPeriod] = useState("daily");
  // The last reading in each day, week or month.
  const points = Object.values(Object.fromEntries(data.map((p) => [PERIODS[period](p.day), { ...p, label: PERIODS[period](p.day) }])));
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        <p className="muted text-xs">Used capacity, {period} readings{points.length > 1 && ` · change ${bytes(points.at(-1).used - points[0].used)} over the period shown`}</p>
        <select className="input !w-auto" aria-label="Grouping" value={period} onChange={(e) => setPeriod(e.target.value)}>
          <option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option>
        </select>
      </div>
      {points.length < 2 ? <p className="muted py-6 text-center">A trend needs readings from at least two {period === "daily" ? "days" : period === "weekly" ? "weeks" : "months"}. {points.length ? `So far: ${bytes(points[0].used)}.` : "None yet."}</p> : (
        <ResponsiveContainer width="100%" height={200}>
          <AreaChart data={points} margin={{ left: 8, right: 8, top: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--line)" />
            <XAxis dataKey="label" tickLine={false} axisLine={false} fontSize={11} stroke="var(--ink-3)" minTickGap={24} />
            <YAxis tickFormatter={bytes} width={64} tickLine={false} axisLine={false} fontSize={11} stroke="var(--ink-3)" domain={total && thresholds ? [0, total] : undefined} />
            {total && thresholds && [["warn", thresholds.warning_percent, "Warning"], ["bad", thresholds.critical_percent, "Critical"]].map(([tone, percent, label]) => (
              <ReferenceLine key={tone} y={(total * percent) / 100} stroke={`var(--${tone})`} strokeDasharray="4 4" label={{ value: `${label} ${percent}%`, position: "insideTopLeft", fill: `var(--${tone})`, fontSize: 11 }} />
            ))}
            <Tooltip formatter={(v) => [bytes(v), "Used"]} contentStyle={{ background: "var(--elevated)", borderColor: "var(--line-strong)", borderRadius: 8, fontSize: 12 }} />
            <Area dataKey="used" stroke={STATE.running.color} strokeWidth={2} fill={STATE.running.color} fillOpacity={0.12} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}

function Thresholds({ settings, onSaved }) {
  const { toast } = useUi();
  const fields = [["warning_percent", "Warning at % full"], ["critical_percent", "Critical at % full"], ["forecast_days", "Warn when full within (days)"], ["escalate_hours", "Escalate after (hours)"]];
  return (
    <details className="panel p-4">
      <summary className="cursor-pointer font-semibold">Alert thresholds</summary>
      <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => {
        e.preventDefault();
        const body = Object.fromEntries([...new FormData(e.currentTarget)].map(([k, v]) => [k, Number(v)]));
        api("/storage/settings", body, "PUT").then(() => { toast("Saved."); onSaved(); }).catch((x) => toast(x.message, false));
      }}>
        {fields.map(([name, label]) => <label key={name} className="text-xs"><span className="muted mb-1 block">{label}</span><input className="input w-40" type="number" name={name} defaultValue={settings[name]} required /></label>)}
        <button className="btn btn-primary">Save</button>
      </form>
    </details>
  );
}

export default function Storage() {
  const me = useOutletContext();
  const resource = useResource("/storage", 60);
  const [filters, setFilters] = useState(NONE);
  const set = (key) => (value) => setFilters({ ...filters, [key]: value });
  const [settings, setSettings, defaults] = useGridSettings("storage", { key: "percent", direction: -1 }, ["used", "immutability", "vendor", "site", "seen"]);
  const [open, setOpen] = useState(null);
  const { site } = useSite();

  return (
    <View resource={resource}>{({ resources: everything, trend, settings: limits }) => {
      const resources = everything.filter((r) => !site || r.site === site);
      const columns = [
        { key: "name", label: "Storage", width: 220, fixed: true, value: (r) => r.name.toLowerCase(), render: (r) => <span className="block truncate font-medium" title={r.name}>{r.name}{r.meta.extent && <span className="muted ml-1 text-xs">extent</span>}</span> },
        { key: "percent", label: "Used %", width: 180, value: (r) => r.percent ?? -1, render: (r) => <Meter used={r.used_bytes} total={r.total_bytes} warning={limits.warning_percent} critical={limits.critical_percent} /> },
        { key: "total", label: "Total", width: 100, value: (r) => r.total_bytes ?? -1, render: (r) => bytes(r.total_bytes) },
        { key: "used", label: "Used", width: 100, value: (r) => r.used_bytes ?? -1, render: (r) => bytes(r.used_bytes) },
        { key: "free", label: "Free", width: 100, value: (r) => r.free_bytes ?? -1, render: (r) => bytes(r.free_bytes) },
        { key: "status", label: "Status", width: 120, value: (r) => r.status, render: (r) => <Health status={r.status} /> },
        { key: "type", label: "Type", width: 130, value: (r) => r.meta.storage, render: (r) => TYPES[r.meta.storage] ?? "—" },
        { key: "full", label: "Full in", width: 110, value: (r) => r.forecast?.days_to_full ?? Infinity, render: (r) => r.forecast?.days_to_full != null ? `${r.forecast.days_to_full} days` : <span className="muted" title={r.forecast?.reason}>No estimate</span> },
        { key: "immutability", label: "Immutability", width: 180, render: (r) => r.meta.immutability || <span className="muted">Not reported</span> },
        { key: "vendor", label: "Vendor", width: 100, value: (r) => r.source, render: (r) => PRODUCTS[r.source].label },
        { key: "agent", label: "Backup server", width: 150, value: (r) => r.agent, render: (r) => r.agent },
        { key: "site", label: "Site", width: 110, value: (r) => r.site, render: (r) => r.site || <span className="muted">Not set</span> },
        { key: "seen", label: "Last read", width: 120, value: (r) => r.last_seen, render: (r) => <span title={when(r.last_seen)} className={r.stale ? "text-stale" : ""}>{ago(r.last_seen)}{r.stale && " (stale)"}</span> },
      ];
      const shown = resources.filter((r) => (!filters.vendor || r.source === filters.vendor) && (!filters.site || r.site === filters.site)
        && (!filters.type || r.meta.storage === filters.type) && (!filters.status || r.status === filters.status) && r.name.toLowerCase().includes(filters.q.toLowerCase()));
      const counted = resources.filter((r) => r.counted);
      const sum = (list, key) => list.reduce((n, r) => n + r[key], 0);
      const total = sum(counted, "total_bytes"), used = sum(counted, "used_bytes");
      const breakdown = (title, get) => (
        <section className="panel p-4">
          <h2 className="mb-3 font-semibold">{title}</h2>
          {Object.entries(Object.groupBy(counted, get)).map(([name, list]) => (
            <div key={name} className="mb-3 last:mb-0">
              <p className="mb-1 flex justify-between text-xs"><span className="font-medium">{name}</span><span className="muted">{bytes(sum(list, "used_bytes"))} of {bytes(sum(list, "total_bytes"))}</span></p>
              <Meter used={sum(list, "used_bytes")} total={sum(list, "total_bytes")} warning={limits.warning_percent} critical={limits.critical_percent} />
            </div>
          ))}
          {!counted.length && <p className="muted">No capacity reported yet.</p>}
        </section>
      );
      const unknown = resources.filter((r) => r.type === "repository" && !r.total_bytes).length;
      return (
        <>
          <Heading title={PAGES.storage} note="Capacity as your backup servers report it. Scale-out Backup Repositories are not added on top of their extents.">
            <SavedViews page="storage" current={filters} onApply={setFilters} />
            <ColumnMenu columns={columns} settings={settings} onChange={setSettings} defaults={defaults} />
            <a className="btn" href="/api/storage/export.csv" title="All storage resources"><Download className="size-4" />CSV</a>
          </Heading>
          {resources.some((r) => r.stale) && <Notice>Some capacity figures are stale and may no longer be true.</Notice>}
          <Figures items={[
            { label: "Known capacity", value: total ? bytes(total) : "—", note: unknown ? `${unknown} without capacity, not included` : undefined },
            { label: "Used", value: total ? bytes(used) : "—" },
            { label: "Available", value: total ? bytes(total - used) : "—" },
            { label: "Utilization", value: total ? `${((100 * used) / total).toFixed(1)}%` : "—" },
            { label: "Resources", value: resources.length },
            { label: "Critical", tone: "bad", value: counted.filter((r) => r.percent >= limits.critical_percent || r.status === "offline").length, note: `${limits.critical_percent}% full or offline` },
          ]} />
          <div className="grid gap-4 lg:grid-cols-3">
            {breakdown("By vendor", (r) => PRODUCTS[r.source].label)}
            {breakdown("By site", (r) => r.site || "No site")}
            {breakdown("By type", (r) => TYPES[r.meta.storage] ?? "Other")}
          </div>
          <section className="panel p-4">
            <h2 className="mb-2 text-[13px] font-semibold">Usage over time{site && " (all sites)"}</h2>
            <CapacityChart data={trend} />
          </section>
          <section className="panel overflow-hidden">
            <div className="flex flex-wrap gap-2 border-b border-line p-3">
              <SearchBox label="Search storage" value={filters.q} onChange={set("q")} />
              <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={Object.entries(PRODUCTS).map(([k, p]) => [k, p.label])} />
              <Select label="Site" value={filters.site} onChange={set("site")} options={unique(resources, (r) => r.site)} />
              <Select label="Type" value={filters.type} onChange={set("type")} options={Object.entries(TYPES)} />
              <Select label="Status" value={filters.status} onChange={set("status")} options={Object.entries(HEALTH).map(([k, v]) => [k, v[1]])} />
              {Object.values(filters).some(Boolean) && <button className="btn" onClick={() => setFilters(NONE)}>Clear</button>}
            </div>
            <Grid columns={columns} rows={shown} rowKey={keyOf} settings={settings} onSettings={setSettings} onOpen={setOpen}
              empty={resources.length ? "No storage matches these filters." : "No storage has been reported. Capacity is collected from Veeam repositories."} />
          </section>
          {can(me, "storage.manage") && <Thresholds settings={limits} onSaved={resource.reload} />}
          {open && <ComponentDrawer key={keyOf(open)} component={open} onClose={() => setOpen(null)} onOpen={setOpen} />}
        </>
      );
    }}</View>
  );
}
