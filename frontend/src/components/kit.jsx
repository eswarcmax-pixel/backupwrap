import { ArrowLeft, Bookmark, Search, Trash2, X } from "lucide-react";
import { Component, useEffect, useRef, useState, createContext, useContext } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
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
    <div className="space-y-4">
      {resource.error && <Notice tone="error">{resource.error} Showing the last data received. <button className="link cursor-pointer" onClick={resource.reload}>Try again</button></Notice>}
      {children(resource.data)}
    </div>
  ) : resource.error ? <Notice tone="error">{resource.error} <button className="link cursor-pointer" onClick={resource.reload}>Try again</button></Notice> : <Loading />;

export const Heading = ({ title, note, children }) => (
  <div className="flex flex-wrap items-end justify-between gap-3">
    <div className="min-w-0"><h1 className="text-2xl font-semibold tracking-tight">{title}</h1>{note && <p className="muted mt-0.5 text-[13px]">{note}</p>}</div>
    <div className="flex flex-wrap items-center gap-2">{children}</div>
  </div>
);

/** A row of figures in one strip; each can act as a filter. */
export const Figures = ({ items }) => (
  <dl className="panel grid grid-cols-2 overflow-hidden sm:flex sm:divide-x sm:divide-line">
    {items.map(({ label, value, note, tone, onClick, active }) => {
      const Tag = onClick ? "button" : "div";
      return (
        <Tag key={label} onClick={onClick} aria-pressed={onClick ? !!active : undefined}
          className={`flex-1 border-b-2 px-4 py-2.5 text-left ${active ? "border-accent bg-raised" : "border-transparent"} ${onClick ? "cursor-pointer transition-colors duration-150 hover:bg-raised" : ""}`}>
          <dt className="label">{label}</dt>
          <dd className="text-[28px] leading-9 font-semibold tabular-nums" style={tone && value ? { color: `var(--${tone})` } : undefined}>{value}</dd>
          {note && <dd className="muted text-xs">{note}</dd>}
        </Tag>
      );
    })}
  </dl>
);

export const SearchBox = ({ value, onChange, label }) => (
  <label className="relative w-full sm:w-64">
    <Search className="muted absolute top-2.5 left-3 size-4" />
    <input type="search" data-search className="input pl-9" placeholder={label} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} />
  </label>
);

export const Select = ({ label, value, onChange, options }) => (
  <select className="input !w-auto" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
    <option value="">{label}: all</option>
    {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
  </select>
);

export const unique = (rows, get) => [...new Set(rows.map(get).filter(Boolean))].sort().map((v) => [v, v]);

export function Tabs({ tabs, value, onChange }) {
  const move = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    const next = (tabs.findIndex(([k]) => k === value) + step + tabs.length) % tabs.length;
    onChange(tabs[next][0]);
    e.currentTarget.children[next].focus();
  };
  return (
    <div className="flex gap-1 overflow-x-auto border-b border-line" role="tablist" onKeyDown={move}>
      {tabs.map(([key, label, count]) => (
        <button key={key} role="tab" aria-selected={value === key} tabIndex={value === key ? 0 : -1} onClick={() => onChange(key)}
          className={`cursor-pointer border-b-2 px-3 py-2 text-[13px] font-medium whitespace-nowrap ${value === key ? "border-accent text-ink" : "border-transparent text-ink-3 hover:text-ink"}`}>
          {label}{count != null && <span className="muted ml-1.5 tabular-nums">{count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Set on a resource's own page: its panel renders as the page instead of a side panel. */
export const PageMode = createContext(null);

/** Which tab is open. On a resource page it lives in the address, so it can be bookmarked and shared. */
export function useTab(initial) {
  const page = useContext(PageMode);
  const [local, setLocal] = useState(initial);
  const [params, setParams] = useSearchParams();
  return page ? [params.get("tab") || initial, (tab) => setParams({ tab }, { replace: true })] : [local, setLocal];
}

/** Back to where you came from. A page opened from a link or bookmark goes to its list instead. */
export function BackButton({ to, label }) {
  const navigate = useNavigate();
  const { key } = useLocation();
  return (
    <button type="button" className="btn gap-1.5" onClick={() => (key === "default" ? navigate(to) : navigate(-1))}>
      <ArrowLeft className="size-4" aria-hidden="true" />{key === "default" ? `Back to ${label}` : "Back"}
    </button>
  );
}

/** A side panel over the page. Escape and the backdrop close it. */
export function Drawer({ title, subtitle, tabs, onClose, children }) {
  const ref = useRef(null);
  const page = useContext(PageMode);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal(); }, []);
  if (page) return (
    <article className="space-y-4">
      <BackButton to={page.to} label={page.back} />
      <nav aria-label="Breadcrumb" className="muted text-xs"><Link className="link" to={page.to}>{page.back}</Link> / <span aria-current="page">{title}</span></nav>
      <header>
        <h1 className="text-lg font-semibold break-words">{title}</h1>
        {subtitle && <div className="muted mt-1 flex flex-wrap items-center gap-2 text-xs">{subtitle}</div>}
      </header>
      {tabs}
      <div className="panel space-y-5 p-5">{children}</div>
    </article>
  );
  return (
    <dialog ref={ref} aria-label={title} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}
      className="m-0 ml-auto h-dvh max-h-dvh w-[min(48rem,100%)] border-l border-line-strong bg-surface p-0 text-ink backdrop:bg-black/50">
      <div className="flex h-full flex-col">
        <header className="flex items-start gap-3 border-b border-line bg-raised px-5 py-3">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-base font-semibold" title={title}>{title}</h2>
            {subtitle && <div className="muted mt-1 flex flex-wrap items-center gap-2 text-xs">{subtitle}</div>}
          </div>
          <button className="btn-icon" aria-label="Close" onClick={onClose}><X className="size-4" /></button>
        </header>
        {tabs && <div className="px-3">{tabs}</div>}
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-5">{children}</div>
      </div>
    </dialog>
  );
}

export const Section = ({ title, children }) => (
  <section><h3 className="label mb-2 tracking-wide uppercase">{title}</h3>{children}</section>
);

export const Facts = ({ items }) => (
  <dl className="grid grid-cols-[9rem_1fr] gap-x-3 gap-y-1.5 text-[13px]">
    {items.filter(([, v]) => v !== null && v !== undefined && v !== "" && v !== false).map(([label, value]) => (
      <div key={label} className="contents"><dt className="muted">{label}</dt><dd className="min-w-0 break-words">{value}</dd></div>
    ))}
  </dl>
);

/** The steps an operation goes through; the vendor accepting it is not the end. */
const STEPS = ["requested", "authorized", "queued", "dispatched", "accepted", "running", "completed"];
const NAMES = { accepted: "Accepted by vendor" };

export function Timeline({ operation }) {
  const events = Object.fromEntries(operation.events.map((e) => [e.status, e]));
  const ended = ["failed", "unknown", "expired"].find((s) => operation.status === s);
  const steps = ended ? [...STEPS.filter((s) => events[s]), ended] : STEPS;
  return (
    <ol aria-label={`Progress of ${operation.action}`}>
      {steps.map((step) => {
        const event = events[step];
        const color = step === "failed" ? "var(--bad)" : step === ended ? "var(--unk)" : event ? "var(--accent)" : "var(--line-strong)";
        return (
          <li key={step} className="flex gap-3 text-xs">
            <span className="flex flex-col items-center">
              <span className="mt-1 size-2 rounded-full" style={{ background: event ? color : "transparent", border: `1px solid ${color}` }} />
              <span className="w-px flex-1 bg-line" />
            </span>
            <span className={`w-32 shrink-0 pb-2 font-medium capitalize ${event ? "" : "muted"}`}>{NAMES[step] ?? step}</span>
            <span className="muted w-20 shrink-0 tabular-nums">{event ? new Date(event.at).toLocaleTimeString() : ""}</span>
            <span className="muted min-w-0 flex-1">{event?.detail}</span>
          </li>
        );
      })}
    </ol>
  );
}

export class Boundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Notice tone="error">This screen stopped working: {String(this.state.error.message)}.{" "}
        <button className="link cursor-pointer" onClick={() => window.location.reload()}>Reload</button></Notice>
    );
  }
}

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
      <button className="btn" aria-expanded={open} onClick={() => setOpen(!open)}><Bookmark className="size-4" />Views</button>
      {open && (
        <>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close views" onClick={() => setOpen(false)} />
          <div className="popover absolute right-0 z-30 mt-1 w-64 p-2">
            {views.map((v) => (
              <div key={v.id} className="flex items-center gap-1">
                <button className="menu-item truncate" onClick={() => { onApply(v.settings.filters); setOpen(false); }}>{v.name}</button>
                <button className="muted cursor-pointer p-1.5 hover:text-bad" aria-label={`Delete view ${v.name}`}
                  onClick={() => run(api(`/views/${v.id}`, {}, "DELETE"))}><Trash2 className="size-3.5" /></button>
              </div>
            ))}
            {!views.length && <p className="muted px-2 py-1.5 text-xs">No saved views yet.</p>}
            <form className="mt-2 flex gap-1 border-t border-line pt-2" onSubmit={(e) => {
              e.preventDefault();
              run(api("/views", { name, settings: { page, filters: current } }).then(() => setName("")));
            }}>
              <input className="input !h-7 !text-xs" placeholder="Name these filters" aria-label="View name" value={name} maxLength={60} required onChange={(e) => setName(e.target.value)} />
              <button className="btn btn-sm">Save</button>
            </form>
          </div>
        </>
      )}
    </div>
  );
}
