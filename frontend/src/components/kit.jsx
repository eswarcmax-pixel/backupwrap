import { Bookmark, Search, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, useResource } from "../api";
import { Loading, Notice, useUi } from "./ui";

export const bytes = (value) => {
  if (value == null) return "—";
  let n = value, unit = 0;
  const units = ["B", "KB", "MB", "GB", "TB", "PB"];
  while (Math.abs(n) >= 1024 && unit < units.length - 1) { n /= 1024; unit++; }
  return `${n.toFixed(unit ? 1 : 0)} ${units[unit]}`;
};

export const View = ({ resource, children }) =>
  resource.data ? (
    <>
      {resource.error && <Notice tone="error">{resource.error} Showing the last data received.</Notice>}
      {children(resource.data)}
    </>
  ) : resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;

export const Heading = ({ title, note, children }) => (
  <div className="flex flex-wrap items-end justify-between gap-3">
    <div><h1 className="text-xl font-semibold tracking-tight">{title}</h1>{note && <p className="muted mt-0.5">{note}</p>}</div>
    <div className="flex flex-wrap gap-2">{children}</div>
  </div>
);

/** A row of plain figures; each can act as a filter. */
export const Figures = ({ items }) => (
  <dl className="card grid grid-cols-2 divide-slate-200 sm:flex sm:divide-x dark:divide-slate-800">
    {items.map(({ label, value, note, alert, onClick, active }) => {
      const Tag = onClick ? "button" : "div";
      return (
        <Tag key={label} onClick={onClick} aria-pressed={onClick ? !!active : undefined}
          className={`flex-1 px-5 py-3 text-left ${onClick ? "cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/50" : ""} ${active ? "bg-indigo-500/10" : ""}`}>
          <dt className="muted text-xs">{label}</dt>
          <dd className={`text-2xl font-semibold tabular-nums ${alert && value ? "text-red-600 dark:text-red-400" : ""}`}>{value}</dd>
          {note && <dd className="muted text-xs">{note}</dd>}
        </Tag>
      );
    })}
  </dl>
);

export const SearchBox = ({ value, onChange, label }) => (
  <label className="relative w-full sm:w-64">
    <Search className="muted absolute top-2.5 left-3 size-4" />
    <input className="input pl-9" placeholder={label} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} />
  </label>
);

export const Select = ({ label, value, onChange, options }) => (
  <select className="input w-auto" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
    <option value="">{label}: all</option>
    {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
  </select>
);

export const unique = (rows, get) => [...new Set(rows.map(get).filter(Boolean))].sort().map((v) => [v, v]);

/** A side panel over the page. Escape and the backdrop close it. */
export function Drawer({ title, subtitle, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => { if (!ref.current.open) ref.current.showModal(); }, []);
  return (
    <dialog ref={ref} aria-label={title} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}
      className="m-0 ml-auto h-dvh max-h-dvh w-[min(44rem,100%)] border-l border-slate-200 bg-white p-0 text-inherit backdrop:bg-slate-950/50 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex h-full flex-col">
        <header className="flex items-start gap-3 border-b border-slate-200 p-5 dark:border-slate-800">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-lg font-semibold" title={title}>{title}</h2>
            {subtitle && <div className="muted mt-1 flex flex-wrap items-center gap-2 text-xs">{subtitle}</div>}
          </div>
          <button className="btn btn-sm size-8 px-0" aria-label="Close" onClick={onClose}><X className="size-4" /></button>
        </header>
        <div className="min-h-0 flex-1 space-y-6 overflow-y-auto p-5">{children}</div>
      </div>
    </dialog>
  );
}

export const Section = ({ title, children }) => (
  <section><h3 className="muted mb-2 text-xs font-semibold tracking-wide uppercase">{title}</h3>{children}</section>
);

export const Facts = ({ items }) => (
  <dl className="grid grid-cols-[9rem_1fr] gap-x-3 gap-y-1.5">
    {items.filter(([, v]) => v !== null && v !== undefined && v !== "" && v !== false).map(([label, value]) => (
      <div key={label} className="contents"><dt className="muted">{label}</dt><dd className="min-w-0 break-words">{value}</dd></div>
    ))}
  </dl>
);

/** Named filter sets, kept per person on the server. */
export function SavedViews({ page, current, onApply }) {
  const resource = useResource("/views");
  const { toast } = useUi();
  const [name, setName] = useState("");
  const [open, setOpen] = useState(false);
  const views = (resource.data?.views ?? []).filter((v) => v.settings.page === page);
  const run = (action) => action.then(resource.reload).catch((e) => toast(e.message, false));
  return (
    <div className="relative" onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <button className="btn btn-sm h-9" aria-expanded={open} onClick={() => setOpen(!open)}><Bookmark className="size-4" />Views</button>
      {open && (
        <>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close views" onClick={() => setOpen(false)} />
          <div className="card absolute right-0 z-30 mt-1 w-64 p-2 shadow-xl">
            {views.map((v) => (
              <div key={v.id} className="flex items-center gap-1">
                <button className="flex-1 cursor-pointer truncate rounded px-2 py-1.5 text-left hover:bg-slate-50 dark:hover:bg-slate-800"
                  onClick={() => { onApply(v.settings.filters); setOpen(false); }}>{v.name}</button>
                <button className="muted cursor-pointer p-1.5 hover:text-red-500" aria-label={`Delete view ${v.name}`}
                  onClick={() => run(api(`/views/${v.id}`, {}, "DELETE"))}><Trash2 className="size-3.5" /></button>
              </div>
            ))}
            {!views.length && <p className="muted px-2 py-1.5 text-xs">No saved views yet.</p>}
            <form className="mt-2 flex gap-1 border-t border-slate-200 pt-2 dark:border-slate-800" onSubmit={(e) => {
              e.preventDefault();
              run(api("/views", { name, settings: { page, filters: current } }).then(() => setName("")));
            }}>
              <input className="input h-8 text-xs" placeholder="Name these filters" aria-label="View name" value={name} maxLength={60} required onChange={(e) => setName(e.target.value)} />
              <button className="btn btn-sm">Save</button>
            </form>
          </div>
        </>
      )}
    </div>
  );
}
