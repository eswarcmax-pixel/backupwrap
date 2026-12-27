import { CheckCircle2, ChevronDown, ChevronsUpDown, ChevronUp, Clock, Play, RefreshCw, RotateCcw, Search, Server, ShieldAlert, ShieldCheck, ShieldQuestion, Square, TriangleAlert, XCircle } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, useResource } from "../api";
import { ago, Panel, ProductCell, PRODUCTS, Stat, stateTabs } from "../components/blocks";
import { bytes } from "../components/kit";
import { Loading, Notice, Pill, STATE, useUi, when } from "../components/ui";
import { Severity } from "./incidents";
import { Stale } from "./jobs";
import { Meter } from "./storage";

const CARDS = [["failed", XCircle], ["warning", TriangleAlert], ["running", RefreshCw], ["success", CheckCircle2]];
const ACTIONS = { retry: RotateCcw, start: Play, stop: Square };
const TREND = ["success", "warning", "failed"];

const humanize = (type) => type.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/^VSphere/, "vSphere");
const shortDay = (day) => new Date(`${day}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
function ChartTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs shadow-xl dark:border-slate-700 dark:bg-slate-900">
      {payload.map((p) => (
        <p key={p.name} className="flex items-center gap-2">
          <span className="size-2 rounded-full" style={{ background: p.payload.fill ?? p.color }} />
          <span className="muted">{p.name}</span><span className="ml-auto pl-3 font-semibold tabular-nums">{p.value}</span>
        </p>
      ))}
    </div>
  );
}

const total = (day) => TREND.reduce((sum, key) => sum + day[key], 0);

function TrendTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const day = payload[0].payload;
  return (
    <div className="min-w-44 rounded-xl border border-slate-200 bg-white p-3 text-xs shadow-xl dark:border-slate-700 dark:bg-slate-900">
      <p className="mb-2 flex justify-between gap-4 font-semibold"><span>{shortDay(day.day)}</span><span className="tabular-nums">{total(day)} total</span></p>
      {TREND.map((k) => (
        <p key={k} className="flex items-center gap-2 py-0.5">
          <span className="size-2 rounded-full" style={{ background: STATE[k].color }} />
          <span className="muted">{STATE[k].label}</span><span className="ml-auto font-semibold tabular-nums">{day[k]}</span>
        </p>
      ))}
    </div>
  );
}

function TrendPanel({ trend }) {
  const [days, setDays] = useState(14);
  const data = trend.slice(-days);
  const all = data.reduce((sum, d) => sum + total(d), 0);
  const failed = data.reduce((sum, d) => sum + d.failed, 0);
  const figures = [["Results recorded", all], ["Success rate", all ? `${Math.round((100 * (all - failed)) / all)}%` : "—"], ["Failures", failed]];
  return (
    <Panel title="Backup results" hint="Status changes and new runs recorded each day" className="flex flex-col xl:col-span-2"
      aside={
        <div className="flex gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800/60">
          {[7, 14].map((n) => (
            <button key={n} onClick={() => setDays(n)} aria-pressed={days === n}
              className={`cursor-pointer rounded-lg px-3 py-1 text-xs font-semibold transition ${days === n ? "bg-white shadow-sm dark:bg-slate-700" : "muted"}`}>{n} days</button>
          ))}
        </div>
      }>
      <div className="mb-4 flex flex-wrap items-end gap-x-8 gap-y-3">
        {figures.map(([label, value]) => (
          <div key={label}><p className="muted text-xs">{label}</p><p className="text-2xl font-semibold tracking-tight tabular-nums">{value}</p></div>
        ))}
        <ul className="ml-auto flex gap-4 text-xs">
          {TREND.map((k) => <li key={k} className="muted flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: STATE[k].color }} />{STATE[k].label}</li>)}
        </ul>
      </div>
      <div className="min-h-56 flex-1">
        {all ? (
          <ResponsiveContainer width="100%" height="100%" minHeight={224}>
            <BarChart data={data} margin={{ left: -28, top: 4 }}>
              <CartesianGrid vertical={false} stroke="#64748b26" strokeDasharray="3 4" />
              <XAxis dataKey="day" tickFormatter={shortDay} tickLine={false} axisLine={false} fontSize={11} stroke="#94a3b8" minTickGap={16} tickMargin={8} />
              <YAxis allowDecimals={false} tickLine={false} axisLine={false} fontSize={11} stroke="#94a3b8" />
              <Tooltip content={<TrendTip />} cursor={false} />
              {TREND.map((key) => (
                <Bar key={key} dataKey={key} name={STATE[key].label} stackId="day" fill={STATE[key].color} maxBarSize={days === 7 ? 44 : 24} radius={4}
                  stroke="var(--surface)" strokeWidth={2} isAnimationActive={false} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        ) : <p className="muted py-20 text-center">No results recorded in the last {days} days.</p>}
      </div>
    </Panel>
  );
}

function StatusPanel({ jobs, slices }) {
  const good = jobs.filter((j) => j.state === "success").length;
  return (
    <Panel title="Current status" hint="Every job, by its latest state">
      {slices.length ? (
        <>
          <div className="relative mx-auto size-48">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={slices} dataKey="value" innerRadius={74} outerRadius={94} paddingAngle={3} cornerRadius={6} startAngle={90} endAngle={-270} stroke="none" isAnimationActive={false}>
                  {slices.map((s) => <Cell key={s.name} fill={s.fill} />)}
                </Pie>
                <Tooltip content={<ChartTip />} />
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
              <span className="text-4xl font-semibold tracking-tight tabular-nums">{Math.round((100 * good) / jobs.length)}%</span>
              <span className="muted text-xs">{good} of {jobs.length} successful</span>
            </div>
          </div>
          <ul className="mt-5 space-y-3">
            {slices.map((s) => (
              <li key={s.name}>
                <div className="flex items-center gap-2">
                  <span className="size-2.5 rounded-full" style={{ background: s.fill }} />
                  <span className="muted">{s.name}</span><span className="ml-auto font-semibold tabular-nums">{s.value}</span>
                </div>
                <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                  <div className="h-full rounded-full" style={{ width: `${(100 * s.value) / jobs.length}%`, background: s.fill }} />
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : <p className="muted py-20 text-center">No jobs yet.</p>}
    </Panel>
  );
}

const SEVERITY = Object.keys(STATE);
const PAGE = 10;
const COLUMNS = [
  ["name", "Job", (a, b) => a.name.localeCompare(b.name)],
  ["state", "Status", (a, b) => SEVERITY.indexOf(a.state) - SEVERITY.indexOf(b.state)],
  ["recent", "Recent results"],
  ["agent", "Site", (a, b) => a.agent.localeCompare(b.agent)],
  ["last_run", "Last run", (a, b) => new Date(a.last_run ?? 0) - new Date(b.last_run ?? 0)],
];

function Recent({ runs }) {
  if (!runs.length) return <span className="muted text-xs">No results yet</span>;
  const ok = runs.filter((r) => r.state !== "failed").length;
  return (
    <div className="flex items-center gap-2.5">
      <span className="flex h-6 items-end gap-[3px]" role="img" aria-label={`${ok} of ${runs.length} recent results succeeded`}>
        {runs.map((r, i) => (
          <span key={i} title={`${STATE[r.state].label} · ${when(r.at)}`} className="w-1.5 rounded-full transition hover:scale-y-110"
            style={{ background: STATE[r.state].color, height: r.state === "failed" ? "100%" : r.state === "warning" ? "75%" : "55%" }} />
        ))}
      </span>
      <span className="muted text-xs tabular-nums">{Math.round((100 * ok) / runs.length)}%</span>
    </div>
  );
}

function JobTable({ jobs, state, onState, product, onProduct, query, onQuery, onAct }) {
  const [sort, setSort] = useState({ key: "state", direction: 1 });
  const [page, setPage] = useState(0);
  const inProduct = jobs.filter((j) => !product || j.source === product);
  const compare = COLUMNS.find(([key]) => key === sort.key)[2];
  const shown = inProduct
    .filter((j) => (!state || j.state === state) && `${j.name} ${j.agent} ${j.type}`.toLowerCase().includes(query.toLowerCase()))
    .sort((a, b) => sort.direction * compare(a, b) || a.name.localeCompare(b.name));
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const current = Math.min(page, pages - 1);  // the list can shrink between refreshes
  const filtered = state || product || query;
  const change = (setter) => (value) => { setter(value); setPage(0); };

  return (
    <section className="card overflow-hidden">
      <div className="space-y-3 border-b border-slate-200 p-4 dark:border-slate-800">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <h2 className="font-semibold"><Link className="hover:text-indigo-500" to="/app/jobs">Jobs</Link></h2>
            <p className="muted text-xs">{filtered ? `${shown.length} of ${jobs.length} match` : `${jobs.length} across all sites`}</p>
          </div>
          <label className="relative ml-auto w-full sm:w-64">
            <Search className="muted absolute top-2.5 left-3 size-4" />
            <input className="input pl-9" placeholder="Search jobs, sites or types" aria-label="Search jobs" value={query} onChange={(e) => change(onQuery)(e.target.value)} />
          </label>
          <select className="input w-auto" aria-label="Product" value={product} onChange={(e) => change(onProduct)(e.target.value)}>
            <option value="">All products</option>
            {Object.entries(PRODUCTS).map(([key, p]) => <option key={key} value={key}>{p.label}</option>)}
          </select>
        </div>
        <div className="flex w-fit max-w-full flex-wrap gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800/60">
          {stateTabs(inProduct, state).map(([key, label, count]) => (
            <button key={key} onClick={() => change(onState)(key)} aria-pressed={state === key}
              className={`flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-semibold transition ${state === key ? "bg-white shadow-sm dark:bg-slate-700" : "muted hover:text-slate-900 dark:hover:text-white"}`}>
              {key && <span className="size-1.5 rounded-full" style={{ background: STATE[key].color }} />}
              {label}<span className="tabular-nums opacity-60">{count}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <thead>
            <tr className="bg-slate-50 dark:bg-slate-800/30">
              {COLUMNS.map(([key, label, sorter]) => {
                const active = sort.key === key;
                const Arrow = !active ? ChevronsUpDown : sort.direction > 0 ? ChevronUp : ChevronDown;
                return (
                  <th key={key} className="muted px-5 py-2.5 text-xs font-medium whitespace-nowrap" aria-sort={active ? (sort.direction > 0 ? "ascending" : "descending") : undefined}>
                    {sorter ? (
                      <button className={`flex cursor-pointer items-center gap-1 hover:text-slate-900 dark:hover:text-white ${active ? "text-slate-900 dark:text-white" : ""}`}
                        onClick={() => { setSort({ key, direction: active ? -sort.direction : 1 }); setPage(0); }}>
                        {label}<Arrow className="size-3" />
                      </button>
                    ) : label}
                  </th>
                );
              })}
              <th className="muted px-5 py-2.5 text-right text-xs font-medium">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
            {shown.slice(current * PAGE, (current + 1) * PAGE).map((j) => (
              <tr key={j.agent_id + j.source + j.job_id} className="group transition hover:bg-slate-50 dark:hover:bg-slate-800/40">
                <td className="relative px-5 py-3">
                  <span className="absolute inset-y-2 left-0 w-1 rounded-r-full opacity-70 transition group-hover:opacity-100" style={{ background: STATE[j.state].color }} />
                  <ProductCell source={j.source} name={j.name} detail={humanize(j.type)} />
                </td>
                <td className="px-5 py-3"><span className="flex items-center gap-1.5"><Pill state={j.state} />{j.stale && <Stale />}</span></td>
                <td className="px-5 py-3"><Recent runs={j.recent} /></td>
                <td className="px-5 py-3 whitespace-nowrap"><span className="flex items-center gap-1.5"><Server className="muted size-3.5" />{j.agent}</span></td>
                <td className="px-5 py-3 whitespace-nowrap">
                  <div className="font-medium">{ago(j.last_run)}</div>
                  {j.last_run && <div className="muted text-xs">{when(j.last_run)}</div>}
                </td>
                <td className="px-5 py-3">
                  <div className="flex justify-end gap-1.5">
                    {["retry", "start", "stop"].filter((a) => j.actions.includes(a)).map((action) => {
                      const Icon = ACTIONS[action];
                      const main = action === "retry" || action === "stop";
                      return (
                        <button key={action} onClick={() => onAct(j, action)} title={`${action[0].toUpperCase()}${action.slice(1)} ${j.name}`} aria-label={`${action} ${j.name}`}
                          className={`btn btn-sm h-8 capitalize ${action === "retry" ? "btn-primary" : ""} ${main ? "" : "w-8 px-0"}`}>
                          <Icon className="size-3.5" />{main && action}
                        </button>
                      );
                    })}
                  </div>
                </td>
              </tr>
            ))}
            {!shown.length && (
              <tr><td colSpan={6} className="py-14 text-center">
                <p className="muted">No jobs match.</p>
                {filtered && <button className="btn btn-sm mt-3" onClick={() => { onState(""); onProduct(""); onQuery(""); setPage(0); }}>Clear filters</button>}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-5 py-3 text-xs dark:border-slate-800">
        <p className="muted">{shown.length ? `Showing ${current * PAGE + 1}–${Math.min((current + 1) * PAGE, shown.length)} of ${shown.length}` : "Nothing to show"}</p>
        {pages > 1 && (
          <div className="flex items-center gap-2">
            <button className="btn btn-sm" disabled={!current} onClick={() => setPage(current - 1)}>Previous</button>
            <span className="muted tabular-nums">Page {current + 1} of {pages}</span>
            <button className="btn btn-sm" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>Next</button>
          </div>
        )}
      </div>
    </section>
  );
}

function Operations({ incidents, infrastructure }) {
  const { capacity, components, offline, degraded } = infrastructure;
  return (
    <div className="grid gap-5 lg:grid-cols-3">
      <Panel title="Open incidents" className="lg:col-span-2" aside={<Link className="link text-xs" to="/app/incidents">All incidents</Link>}>
        {incidents.map((i) => (
          <p key={i.id} className="flex items-center gap-3 py-1"><Severity level={i.severity} /><span className="min-w-0 flex-1 truncate">{i.title}</span><span className="muted text-xs">{ago(i.opened_at)}</span></p>
        ))}
        {!incidents.length && <p className="muted">No open incidents.</p>}
      </Panel>
      <Panel title="Infrastructure and storage" aside={<Link className="link text-xs" to="/app/storage">Storage</Link>}>
        <p className="flex justify-between py-0.5"><span className="muted">Components</span><Link className="link" to="/app/infrastructure">{components}</Link></p>
        <p className="flex justify-between py-0.5"><span className="muted">Offline / degraded</span><span className={offline + degraded ? "font-semibold text-red-600 dark:text-red-400" : ""}>{offline} / {degraded}</span></p>
        <p className="mt-2 mb-1 flex justify-between"><span className="muted">Capacity used</span><span>{capacity.resources ? `${bytes(capacity.used)} of ${bytes(capacity.total)}` : "Not reported"}</span></p>
        {capacity.total > 0 && <Meter used={capacity.used} total={capacity.total} />}
      </Panel>
    </div>
  );
}

export default function Dashboard() {
  const { data, error, reload } = useResource("/dashboard", 15);
  const { toast, confirm } = useUi();
  const [state, setState] = useState("");
  const [product, setProduct] = useState("");
  const [query, setQuery] = useState("");
  if (!data) return error ? <Notice tone="error">{error}</Notice> : <Loading />;

  const { jobs, agents, broken, trend, incidents, infrastructure } = data;
  // A stale result is not a current one, so it is never counted as healthy or failed.
  const count = (s, list = jobs) => list.filter((j) => j.state === s && !j.stale).length;
  const problems = jobs.filter((j) => ["failed", "warning", "unknown"].includes(j.state));
  const offline = agents.filter((a) => !a.online);
  const stale = offline.length > 0 || broken.length > 0 || jobs.some((j) => j.stale);
  // Never call things healthy while data is missing or stale.
  const [headline, Shield, tone] = !agents.length ? ["Connect your first site", ShieldQuestion, "bg-slate-500"]
    : stale ? ["Some data is out of date", ShieldQuestion, "bg-slate-500"]
      : !jobs.length ? ["No jobs found", ShieldQuestion, "bg-slate-500"]
        : problems.length ? [`${problems.length} ${problems.length === 1 ? "job needs" : "jobs need"} attention`, ShieldAlert, "bg-red-500"]
          : ["No failures or warnings", ShieldCheck, "bg-indigo-500"];
  const slices = Object.keys(STATE).map((key) => ({ name: STATE[key].label, value: count(key), fill: STATE[key].color })).filter((s) => s.value);

  async function act(job, action) {
    const verb = action[0].toUpperCase() + action.slice(1);
    if (!await confirm({ title: `${verb} this job?`, body: `${job.name} at ${job.agent}.`, action: verb, danger: action === "stop" })) return;
    try {
      const reply = await api("/actions", { agent_id: job.agent_id, source: job.source, job_id: job.job_id, action });
      toast(reply.message);
      reload();
    } catch (e) {
      toast(e.message, false);
    }
  }

  return (
    <div className="space-y-5">
      {error && <Notice tone="error">{error} Showing the last data received.</Notice>}
      {offline.map((a) => <Notice tone="error" key={a.id}>Agent “{a.name}” is offline. Last seen: {when(a.last_seen)}.</Notice>)}
      {broken.map((b) => <Notice tone="error" key={b.agent + b.source}>{b.agent}: {b.source} could not be read. {b.error}</Notice>)}

      <header className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-900 p-6 text-white">
        <div className={`absolute inset-y-0 left-0 w-1 ${tone}`} />
        <div className="relative flex flex-wrap items-center justify-between gap-6">
          <div className="flex items-center gap-4">
            <span className="grid size-14 shrink-0 place-items-center rounded-2xl bg-white/10 ring-1 ring-white/15"><Shield className="size-7" /></span>
            <div>
            <p className="text-xs font-semibold tracking-widest text-white/70 uppercase">Backup health</p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight">{headline}</h1>
            <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-white/75">
              <span className="flex items-center gap-1.5"><Server className="size-4" />{agents.length - offline.length} of {agents.length} {agents.length === 1 ? "agent" : "agents"} online</span>
              <span className="flex items-center gap-1.5"><Clock className="size-4" />Refreshes every 15 seconds</span>
            </p>
            </div>
          </div>
          {!agents.length && <Link className="btn" to="/app/agents">Add an agent</Link>}
          <div className="flex flex-wrap gap-3">
            {Object.entries(PRODUCTS).map(([key, { label, icon: Icon }]) => {
              const list = jobs.filter((j) => j.source === key);
              return (
                <button key={key} aria-pressed={product === key} onClick={() => setProduct(product === key ? "" : key)}
                  className={`w-52 cursor-pointer rounded-2xl p-4 text-left ring-1 backdrop-blur transition ${product === key ? "bg-white/25 ring-white/70" : "bg-white/10 ring-white/15 hover:bg-white/20"}`}>
                  <span className="flex items-center gap-2 font-semibold"><Icon className="size-4" />{label}<span className="ml-auto text-2xl tabular-nums">{list.length}</span></span>
                  <span className="mt-3 flex h-1.5 gap-0.5 overflow-hidden rounded-full bg-white/20">
                    {Object.keys(STATE).map((s) => count(s, list) > 0 && <span key={s} style={{ flexGrow: count(s, list), background: STATE[s].color }} />)}
                  </span>
                  <span className="mt-2 block text-xs text-white/75">{count("failed", list)} failed · {count("warning", list)} warning</span>
                </button>
              );
            })}
          </div>
        </div>
      </header>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {CARDS.map(([key, Icon]) => (
          <Stat key={key} icon={Icon} color={STATE[key].color} value={count(key)} label={STATE[key].label}
            note={`${jobs.length ? Math.round((100 * count(key)) / jobs.length) : 0}%`} active={state === key} onClick={() => setState(state === key ? "" : key)} />
        ))}
      </div>

      <Operations incidents={incidents} infrastructure={infrastructure} />

      <div className="grid gap-5 xl:grid-cols-3">
        <TrendPanel trend={trend} />
        <StatusPanel jobs={jobs} slices={slices} />
      </div>

      <JobTable jobs={jobs} state={state} onState={setState} product={product} onProduct={setProduct}
        query={query} onQuery={setQuery} onAct={act} />
    </div>
  );
}
