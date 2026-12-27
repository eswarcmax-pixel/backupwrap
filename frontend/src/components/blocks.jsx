import { Database, HardDrive, Search } from "lucide-react";
import { STATE } from "./ui";

const BADGE = "bg-slate-500/10 text-slate-600 dark:text-slate-300";
export const PRODUCTS = {
  veeam: { label: "Veeam", icon: HardDrive, badge: BADGE },
  commvault: { label: "Commvault", icon: Database, badge: BADGE },
};

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto", style: "short" });

export function ago(value) {
  if (!value) return "Never";
  const minutes = Math.round((new Date(value) - Date.now()) / 60000);
  if (Math.abs(minutes) < 60) return relative.format(minutes, "minute");
  const hours = Math.round(minutes / 60);
  return Math.abs(hours) < 48 ? relative.format(hours, "hour") : relative.format(Math.round(hours / 24), "day");
}

export const initials = (name) => name.replace(/\(.*?\)/g, "").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

const TONES = { indigo: "bg-indigo-500", rose: "bg-red-500", emerald: "bg-indigo-500", amber: "bg-amber-500", slate: "bg-slate-500" };

export const Hero = ({ tone = "indigo", icon: Icon, eyebrow, title, meta, children }) => (
  <header className="relative overflow-hidden rounded-2xl border border-slate-800 bg-slate-900 p-6 text-white">
    <div className={`absolute inset-y-0 left-0 w-1 ${TONES[tone]}`} />
    <div className="relative flex flex-wrap items-center justify-between gap-6">
      <div className="flex items-center gap-4">
        <span className="grid size-14 shrink-0 place-items-center rounded-2xl bg-white/10 ring-1 ring-white/15"><Icon className="size-7" /></span>
        <div>
          <p className="text-xs font-semibold tracking-widest text-white/70 uppercase">{eyebrow}</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{title}</h1>
          {meta && <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-white/75">{meta}</div>}
        </div>
      </div>
      {children}
    </div>
  </header>
);

export function Stat({ icon: Icon, color, value, label, note, active, onClick }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag onClick={onClick} aria-pressed={onClick ? active : undefined}
      className={`card flex items-center gap-4 p-5 text-left ${onClick ? "cursor-pointer transition hover:-translate-y-0.5 hover:shadow-md" : ""} ${active ? "ring-2 ring-indigo-500" : ""}`}>
      <span className="grid size-12 shrink-0 place-items-center rounded-2xl" style={{ background: `${color}1f`, color }}><Icon className="size-6" /></span>
      <span className="min-w-0">
        <span className="block truncate text-3xl leading-none font-semibold tabular-nums">{value}</span>
        <span className="muted mt-1 block">{label}</span>
      </span>
      {note && <span className="muted ml-auto hidden self-start text-xs tabular-nums sm:block">{note}</span>}
    </Tag>
  );
}

export const Panel = ({ title, hint, aside, children, className = "" }) => (
  <section className={`card p-5 ${className}`}>
    <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
      <div><h2 className="font-semibold">{title}</h2>{hint && <p className="muted text-xs">{hint}</p>}</div>
      {aside}
    </div>
    {children}
  </section>
);

export const ProductCell = ({ source, name, detail }) => {
  const { icon: Icon, label, badge } = PRODUCTS[source];
  return (
    <div className="flex items-center gap-3">
      <span className={`grid size-9 shrink-0 place-items-center rounded-xl ${badge}`} title={label}><Icon className="size-4" /></span>
      <div><div className="font-medium">{name}</div><div className="muted text-xs">{label}{detail ? ` · ${detail}` : ""}</div></div>
    </div>
  );
};

export const Person = ({ name, detail }) => (
  <div className="flex items-center gap-3">
    <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-slate-800 text-xs font-semibold text-indigo-300">{initials(name)}</span>
    <div><div className="font-medium">{name}</div>{detail && <div className="muted text-xs">{detail}</div>}</div>
  </div>
);

/** A table with a title, optional filter tabs and optional search, like the dashboard's job list. */
export function DataCard({ title, tabs, tab, onTab, search, onSearch, columns, rows, empty, footer }) {
  return (
    <section className="card overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 p-4 dark:border-slate-800">
        <h2 className="mr-2 font-semibold">{title}</h2>
        {tabs && (
          <div className="flex flex-wrap gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800/60">
            {tabs.map(([key, label, total]) => (
              <button key={key} onClick={() => onTab(key)} aria-pressed={tab === key}
                className={`cursor-pointer rounded-lg px-3 py-1 text-xs font-semibold transition ${tab === key ? "bg-white shadow-sm dark:bg-slate-700" : "muted hover:text-slate-900 dark:hover:text-white"}`}>
                {label} <span className="ml-1 tabular-nums opacity-60">{total}</span>
              </button>
            ))}
          </div>
        )}
        {onSearch && (
          <label className="relative ml-auto w-full sm:w-64">
            <Search className="muted absolute top-2.5 left-3 size-4" />
            <input className="input pl-9" placeholder="Search" aria-label={`Search ${title.toLowerCase()}`} value={search} onChange={(e) => onSearch(e.target.value)} />
          </label>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <thead>
            <tr className="bg-slate-50 dark:bg-slate-800/30">
              {columns.map((c, i) => <th key={i} className="muted px-5 py-2.5 text-xs font-medium">{c}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70 [&_td]:px-5 [&_td]:py-3 [&_tr]:transition [&_tr:hover]:bg-slate-50 dark:[&_tr:hover]:bg-slate-800/40">
            {rows.length ? rows : <tr><td colSpan={columns.length} className="muted py-12 text-center">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      {footer && <div className="muted border-t border-slate-200 px-5 py-3 text-xs dark:border-slate-800">{footer}</div>}
    </section>
  );
}

export const stateTabs = (items, current) => [["", "All", items.length],
  ...Object.keys(STATE).map((k) => [k, STATE[k].label, items.filter((i) => i.state === k).length]).filter(([k, , n]) => n || k === current)];
