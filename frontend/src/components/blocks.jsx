import { Database, HardDrive, Search } from "lucide-react";
import { STATE } from "./ui";

export const PRODUCTS = {
  veeam: { label: "Veeam", icon: HardDrive },
  commvault: { label: "Commvault", icon: Database },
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

export const Panel = ({ title, hint, aside, children, className = "", flush }) => (
  <section className={`panel flex min-w-0 flex-col overflow-hidden ${className}`}>
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5">
      <div><h2 className="text-[13px] font-semibold">{title}</h2>{hint && <p className="muted text-xs">{hint}</p>}</div>
      {aside}
    </div>
    <div className={`min-h-0 flex-1 ${flush ? "" : "p-4"}`}>{children}</div>
  </section>
);

export const ProductCell = ({ source, name, detail }) => {
  const { icon: Icon, label } = PRODUCTS[source];
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <Icon className="size-4 shrink-0 text-ink-3" aria-label={label} />
      <div className="min-w-0"><div className="truncate font-medium">{name}</div><div className="muted text-xs">{label}{detail ? ` · ${detail}` : ""}</div></div>
    </div>
  );
};

export const Person = ({ name, detail }) => (
  <div className="flex items-center gap-2.5">
    <span className="grid size-7 shrink-0 place-items-center rounded-md border border-line-strong bg-raised text-[11px] font-semibold">{initials(name)}</span>
    <div><div className="font-medium">{name}</div>{detail && <div className="muted text-xs">{detail}</div>}</div>
  </div>
);

/** A table with a title, optional filter tabs and optional search. */
export function DataCard({ title, tabs, tab, onTab, search, onSearch, columns, rows, empty, footer }) {
  return (
    <section className="panel overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-3 py-2">
        <h2 className="mr-1 text-[13px] font-semibold">{title}</h2>
        {tabs && (
          <div className="flex flex-wrap gap-1">
            {tabs.map(([key, label, total]) => (
              <button key={key} onClick={() => onTab(key)} aria-pressed={tab === key}
                className={`btn btn-sm ${tab === key ? "border-accent text-accent" : "border-transparent bg-transparent text-ink-2"}`}>
                {label} <span className="muted tabular-nums">{total}</span>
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
      <div className="max-h-[70vh] overflow-auto">
        <table className="table">
          <thead className="sticky top-0 z-10"><tr>{columns.map((c, i) => <th key={i}>{c}</th>)}</tr></thead>
          <tbody>{rows.length ? rows : <tr><td colSpan={columns.length} className="muted !py-12 text-center">{empty}</td></tr>}</tbody>
        </table>
      </div>
      {footer && <div className="muted border-t border-line px-3 py-2 text-xs">{footer}</div>}
    </section>
  );
}

export const stateTabs = (items, current) => [["", "All", items.length],
  ...Object.keys(STATE).map((k) => [k, STATE[k].label, items.filter((i) => i.state === k).length]).filter(([k, , n]) => n || k === current)];
