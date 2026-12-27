import { Check, ChevronDown, ChevronsUpDown, LogOut, PanelLeft, Plus, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api";
import { initials } from "./blocks";
import { Mark } from "./ui";
import { GROUPS } from "./sidebar";

function useNow() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 30000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

const ITEM = "flex w-full cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px] font-medium hover:bg-slate-100 dark:hover:bg-white/[0.06]";

/** Open state for a dropdown that closes on Escape, an outside click or a page change. */
function useMenu() {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const away = (e) => { if (e.key === "Escape" || (e.type === "pointerdown" && !box.current.contains(e.target))) setOpen(false); };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", away);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", away); };
  }, [open]);
  return [open, setOpen, box];
}

const Badge = ({ name }) => (
  <span className="grid size-8 shrink-0 place-items-center rounded-lg border border-slate-200 bg-slate-50 text-[11px] font-semibold dark:border-white/10 dark:bg-white/[0.04]">{initials(name)}</span>
);

function OrgSwitcher({ me }) {
  const [open, setOpen, box] = useMenu();
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!open) { setAdding(false); setName(""); setError(""); } }, [open]);

  // A full reload afterwards, so nothing from the previous organization stays on screen.
  const go = async (path, body) => {
    setBusy(true);
    try {
      await api(path, body);
      window.location.assign("/app");
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  return (
    <div ref={box} className="relative min-w-0">
      <button className="flex max-w-full cursor-pointer items-center gap-2.5 rounded-lg py-1 pr-2 pl-1 text-left transition-colors hover:bg-slate-100 dark:hover:bg-white/[0.06]"
        onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label="Switch organization">
        <Badge name={me.org.name} />
        <span className="min-w-0 leading-tight">
          <span className="muted block text-[11px]">Organization</span>
          <span className="block truncate text-[13px] font-medium">{me.org.name}</span>
        </span>
        <ChevronsUpDown className="muted size-3.5 shrink-0" />
      </button>
      {open && (
        <div className="card absolute left-0 mt-2 w-64 p-1.5 shadow-xl">
          <p className="muted px-2.5 py-1.5 text-xs">Your organizations</p>
          <ul className="max-h-64 overflow-y-auto">
            {me.orgs.map((org) => (
              <li key={org.id}>
                <button className={ITEM} disabled={busy} aria-current={org.id === me.org.id || undefined}
                  onClick={() => (org.id === me.org.id ? setOpen(false) : go("/auth/switch-org", { org_id: org.id }))}>
                  <Badge name={org.name} />
                  <span className="min-w-0 flex-1 leading-tight">
                    <span className="block truncate">{org.name}</span>
                    <span className="muted block text-[11px] font-normal capitalize">{org.role}</span>
                  </span>
                  {org.id === me.org.id && <Check className="size-4 text-indigo-600 dark:text-indigo-300" />}
                </button>
              </li>
            ))}
          </ul>
          <div className="mt-1.5 border-t border-slate-200 pt-1.5 dark:border-slate-800">
            {adding ? (
              <form className="space-y-2 p-1" onSubmit={(e) => { e.preventDefault(); go("/org", { name }); }}>
                <input className="input" autoFocus required maxLength={80} placeholder="Organization name" aria-label="Organization name" value={name} onChange={(e) => setName(e.target.value)} />
                <button className="btn btn-primary btn-sm w-full" disabled={busy || !name.trim()}>Create organization</button>
              </form>
            ) : (
              <button className={ITEM} onClick={() => setAdding(true)}><Plus className="muted size-4" />New organization</button>
            )}
            {error && <p role="alert" className="px-2.5 py-1 text-xs text-red-600 dark:text-red-300">{error}</p>}
          </div>
        </div>
      )}
    </div>
  );
}

function AccountMenu({ me }) {
  const [open, setOpen, box] = useMenu();
  return (
    <div ref={box} className="relative">
      <button className="flex cursor-pointer items-center gap-2.5 rounded-lg py-1 pr-2 pl-1 transition-colors hover:bg-slate-100 dark:hover:bg-white/[0.06]"
        onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label="Account menu">
        <span className="grid size-8 place-items-center rounded-lg bg-indigo-500/15 text-xs font-semibold text-indigo-700 dark:text-indigo-200">{initials(me.name)}</span>
        <span className="hidden text-[13px] font-medium sm:block">{me.name}</span>
        <ChevronDown className={`muted size-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <div className="card absolute right-0 mt-2 w-60 p-1.5 shadow-xl">
          <div className="mb-1.5 border-b border-slate-200 px-2.5 pt-1.5 pb-2.5 dark:border-slate-800">
            <p className="truncate text-[13px] font-semibold">{me.name}</p>
            <p className="muted truncate text-xs" title={me.email}>{me.email}</p>
            <span className="mt-2 inline-block rounded bg-slate-500/10 px-1.5 py-0.5 text-[11px] font-medium capitalize">{me.org.role}</span>
          </div>
          <Link to="/app/security" className={ITEM}><ShieldCheck className="muted size-4" />Account security</Link>
          <button className={ITEM} onClick={async () => { await api("/auth/sign-out", {}); window.location.assign("/"); }}><LogOut className="muted size-4" />Sign out</button>
        </div>
      )}
    </div>
  );
}

export function Header({ me, expanded, onToggle }) {
  const now = useNow();
  const section = useLocation().pathname.split("/")[2] ?? "";
  const [group, links] = GROUPS.find(([, list]) => list.some(([path]) => path === section)) ?? GROUPS[0];
  const [, label] = links.find(([path]) => path === section) ?? links[0];
  return (
    <header className="sticky top-0 z-20 h-16 border-b border-slate-200 bg-white dark:border-white/[0.06] dark:bg-slate-950">
      <div className="flex h-full items-center gap-3 px-4 sm:px-6">
        <button className="muted grid size-9 cursor-pointer place-items-center rounded-lg transition-colors hover:bg-slate-100 hover:text-slate-900 dark:hover:bg-white/[0.06] dark:hover:text-white"
          onClick={onToggle} aria-expanded={expanded} aria-label={expanded ? "Collapse sidebar" : "Expand sidebar"} title={`${expanded ? "Collapse" : "Expand"} sidebar (Ctrl+B)`}>
          <PanelLeft className="size-[18px]" strokeWidth={1.75} />
        </button>
        <span className="h-5 w-px bg-slate-200 dark:bg-white/10" />
        <OrgSwitcher me={me} />
        <span className="hidden h-5 w-px bg-slate-200 sm:block dark:bg-white/10" />
        <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-2 text-[13.5px] sm:flex">
          <span className="muted hidden sm:inline">{group}</span><span className="hidden text-slate-400 sm:inline dark:text-slate-600">/</span>
          <span className="truncate font-semibold">{label}</span>
        </nav>
        <div className="ml-auto flex items-center gap-3">
          <time className="muted hidden text-xs tabular-nums md:inline" dateTime={now.toISOString()}>
            {now.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })} · {now.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
          </time>
          <span className="hidden h-5 w-px bg-slate-200 md:block dark:bg-white/10" />
          <AccountMenu me={me} />
        </div>
      </div>
    </header>
  );
}

export const Footer = () => (
  <footer className="mt-auto border-t border-slate-200 bg-white dark:border-white/[0.06] dark:bg-slate-950">
    <div className="flex min-h-[61px] flex-col items-center justify-center gap-1.5 px-4 py-3 text-center text-xs sm:flex-row sm:justify-between sm:gap-6 sm:px-6 sm:text-left">
      <p className="flex shrink-0 items-center gap-2"><Mark className="size-4" /><span className="font-medium">BackupWrap</span><span className="muted">© {new Date().getFullYear()}</span></p>
      <p className="muted sm:text-right">Veeam and Commvault are trademarks of their owners. BackupWrap is not affiliated with either.</p>
    </div>
  </footer>
);
