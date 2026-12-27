import { Route, HeartPulse, Workflow, BadgeInfo, ShieldAlert, LifeBuoy, CalendarClock, ClipboardPlus, Activity, ClipboardList, ArchiveRestore, BadgeCheck, Bell, Bot, Building2, Check, ClipboardCheck, KeyRound, ListTodo, Lock, MonitorSmartphone, Scale, ChevronsUpDown, Database, FileBarChart, History, LayoutDashboard, ListChecks, LogOut, MapPin, Monitor, Moon, Network, PanelLeft, Plug, Plus, ScrollText, Search, Server, Settings, ShieldCheck, Siren, Sun, Users, Zap } from "lucide-react";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { api, useResource } from "../api";
import { PAGES } from "../terms";
import { setPref, usePrefs } from "../prefs";
import { ago, initials } from "./blocks";
import { Mark, Pill } from "./ui";

/** Only screens that work are listed. */
export const GROUPS = [
  ["Operations", [["dashboard", PAGES.dashboard, LayoutDashboard, "dashboard.view"], ["jobs", PAGES.jobs, ListChecks, "jobs.view"], ["live", PAGES.running, Activity, "jobs.view"], ["incidents", PAGES.alerts, Siren, "incidents.view"]]],
  ["Protection", [["protection", PAGES.workloads, ShieldCheck, "workloads.view"], ["onboarding", PAGES.onboarding, ClipboardPlus, "jobs.view"], ["plans", PAGES.plans, CalendarClock, "jobs.view"], ["recovery", PAGES.restore_points, ArchiveRestore, "recovery.view"], ["recovery-center", PAGES.recovery_center, LifeBuoy, "recovery.view"], ["dr", PAGES.dr, Route, "dr.view"], ["cyber", PAGES.cyber, ShieldAlert, "incidents.view"], ["automation", PAGES.automation, Workflow, "settings.manage"], ["system", PAGES.system, HeartPulse, "settings.manage"], ["administration", PAGES.administration, BadgeInfo, "infrastructure.view"], ["compliance", PAGES.compliance, BadgeCheck, "workloads.view"]]],
  ["Infrastructure", [["infrastructure", PAGES.infrastructure, Network, "infrastructure.view"], ["storage", PAGES.storage, Database, "storage.view"], ["servers", PAGES.servers, Server, "connections.view"], ["agents", PAGES.agents, Zap, "agents.view"], ["coverage", PAGES.coverage, ClipboardList, "connections.view"]]],
  ["Intelligence", [["reports", PAGES.reports, FileBarChart, "reports.view"], ["history", PAGES.history, History, "jobs.view"]]],
  ["Access", [["team", "Users & Groups", Users, "users.manage access.view"], ["roles", "Roles & Permissions", KeyRound, "users.manage access.view"], ["policies", "Access Policies", Scale, "access.view"],
    ["approvals", "Approval Requests", ClipboardCheck], ["services", "Service Accounts", Bot, "service_accounts.manage"], ["sessions", "Active Sessions", MonitorSmartphone, "sessions.manage"],
    ["reviews", "Access Reviews", ListTodo, "access.view"], ["authentication", "Authentication", Lock, "settings.manage"]]],
  ["Administration", [["integrations", "Integrations", Plug, "integrations.manage"], ["audit", PAGES.audit, ScrollText, "audit.view"], ["settings", "Settings", Settings]]],
];

/** Whether the person holds a permission somewhere. What they may actually touch is decided by the server. */
export const can = (me, permission) => me.org.can.includes(permission);
export const allowed = (me) => GROUPS.map(([title, links]) => [title, links.filter((l) => !l[3] || l[3].split(" ").some((p) => can(me, p)))])
  .filter(([, links]) => links.length);

/** The site the person is looking at, shared by every screen. */
const SiteContext = createContext({ site: "", setSite: () => {}, agents: [], sites: [] });
export const useSite = () => useContext(SiteContext);

export function SiteProvider({ children }) {
  const resource = useResource("/agents", 30);
  const [site, setSite] = useState(() => localStorage.getItem("site") ?? "");
  useEffect(() => localStorage.setItem("site", site), [site]);
  const sites = resource.data?.sites.map((s) => s.name) ?? [];
  const current = resource.data && !sites.includes(site) ? "" : site;
  return <SiteContext.Provider value={{ site: current, setSite, sites, agents: resource.data?.agents ?? [], error: resource.error, loaded: !!resource.data }}>{children}</SiteContext.Provider>;
}

/** Open state for a dropdown that closes on Escape, an outside click or a page change. */
function Menu({ label, button, children, align = "right", className = "w-60" }) {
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
  return (
    <div ref={box} className="relative">
      <button className="flex h-9 max-w-56 cursor-pointer items-center gap-2 rounded-md px-2 text-[13px] text-ink-2 transition-colors duration-150 hover:bg-raised hover:text-ink"
        aria-expanded={open} aria-label={label} title={label} onClick={() => setOpen(!open)}>{button}</button>
      {open && <div className={`popover absolute z-40 mt-1 p-1.5 ${align === "right" ? "right-0" : "left-0"} ${className}`}>{typeof children === "function" ? children(() => setOpen(false)) : children}</div>}
    </div>
  );
}

const Option = ({ on, onClick, icon: Icon, children, ...rest }) => (
  <button className="menu-item" aria-current={on || undefined} onClick={onClick} {...rest}>
    {Icon && <Icon className="size-4 shrink-0 text-ink-3" />}<span className="min-w-0 flex-1 truncate">{children}</span>{on && <Check className="size-4 text-accent" />}
  </button>
);

function OrgSwitcher({ me }) {
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  // A full reload afterwards, so nothing from the previous organization stays on screen.
  const go = (path, body) => api(path, body).then(() => { localStorage.removeItem("site"); window.location.assign("/app"); }).catch((e) => setError(e.message));
  return (
    <Menu label="Switch organization" align="left" className="w-64"
      button={<><Building2 className="size-4 shrink-0" /><span className="truncate font-medium text-ink max-sm:hidden">{me.org.name}</span><ChevronsUpDown className="size-3.5 shrink-0" /></>}>
      <p className="label px-2.5 py-1">Your organizations</p>
      <div className="max-h-64 overflow-y-auto">
        {me.orgs.map((org) => <Option key={org.id} on={org.id === me.org.id} onClick={() => org.id !== me.org.id && go("/auth/switch-org", { org_id: org.id })}>{org.name} <span className="muted text-xs capitalize">{org.role}</span></Option>)}
      </div>
      <div className="mt-1 border-t border-line pt-1">
        {adding ? (
          <form className="space-y-2 p-1" onSubmit={(e) => { e.preventDefault(); go("/org", { name }); }}>
            <input className="input" autoFocus required maxLength={80} placeholder="Organization name" aria-label="Organization name" value={name} onChange={(e) => setName(e.target.value)} />
            <button className="btn btn-primary btn-sm w-full" disabled={!name.trim()}>Create organization</button>
          </form>
        ) : <Option icon={Plus} onClick={() => setAdding(true)}>New organization</Option>}
        {error && <p role="alert" className="px-2.5 py-1 text-xs text-bad">{error}</p>}
      </div>
    </Menu>
  );
}

function SiteSwitcher() {
  const { site, setSite, sites } = useSite();
  return (
    <Menu label="Choose site" align="left"
      button={<><MapPin className="size-4 shrink-0" /><span className="truncate max-md:hidden">{site || "All sites"}</span><ChevronsUpDown className="size-3.5 shrink-0" /></>}>
      {(close) => (
        <>
          <Option on={!site} onClick={() => { setSite(""); close(); }}>All sites</Option>
          {sites.map((s) => <Option key={s} on={site === s} onClick={() => { setSite(s); close(); }}>{s}</Option>)}
          {!sites.length && <p className="muted px-2.5 py-1.5 text-xs">No sites yet. Give an agent a site under <Link className="link" to="/app/agents">Site Agents</Link>.</p>}
        </>
      )}
    </Menu>
  );
}

/** Whether what is on screen can be trusted as current. */
function Freshness() {
  const { agents: all, loaded, error } = useSite();
  const agents = all.filter((a) => !a.parent_id);
  if ((!loaded && !error) || error === "You do not have permission for this.") return null;
  const bad = agents.filter((a) => a.health !== "online");
  const [state, label] = error ? ["offline", "App unreachable"] : !agents.length ? ["idle", "No agents"]
    : bad.length === agents.length ? ["offline", "Data is stale"] : bad.length ? ["degraded", `${bad.length} agent${bad.length > 1 ? "s" : ""} need attention`]
      : ["online", "Data current"];
  const latest = agents.map((a) => a.last_seen).filter(Boolean).sort().at(-1);
  return <Link to="/app/agents" className="max-lg:hidden" title={latest ? `Last agent contact ${ago(latest)}` : undefined}><Pill state={state} label={label} /></Link>;
}

function Notifications() {
  const resource = useResource("/incidents", 30);
  const open = resource.data?.incidents.filter((i) => !i.resolved_at) ?? [];
  const unseen = open.filter((i) => !i.acknowledged_at).length;
  return (
    <Menu label={`Notifications, ${unseen} unacknowledged`} className="w-80"
      button={<span className="relative"><Bell className="size-4" />{unseen > 0 && <span className="absolute -top-2 -right-2 grid min-w-4 place-items-center rounded-full bg-bad px-1 text-[10px] font-semibold text-canvas">{unseen}</span>}</span>}>
      <p className="label px-2.5 py-1">Open alerts</p>
      {open.slice(0, 6).map((i) => (
        <Link key={i.id} to="/app/incidents" className="menu-item items-start">
          <Pill state={i.severity} label=" " />
          <span className="min-w-0"><span className="block">{i.title}</span><span className="muted block text-xs">{ago(i.opened_at)}</span></span>
        </Link>
      ))}
      {!open.length && <p className="muted px-2.5 py-2 text-xs">{resource.error ? "Could not load alerts." : "Nothing open."}</p>}
      <Link to="/app/incidents" className="menu-item link border-t border-line">All alerts</Link>
    </Menu>
  );
}

export const THEMES = [["system", "Match system", Monitor], ["dark", "Obsidian (dark)", Moon], ["light", "Platinum (light)", Sun]];

function ThemeMenu() {
  const { theme } = usePrefs();
  const Icon = THEMES.find(([k]) => k === theme)[2];
  return (
    <Menu label="Theme" button={<Icon className="size-4" />} className="w-48">
      {THEMES.map(([key, label, icon]) => <Option key={key} icon={icon} on={theme === key} onClick={() => setPref("theme", key)}>{label}</Option>)}
    </Menu>
  );
}

const signOut = async () => { await api("/auth/sign-out", {}); window.location.assign("/sign-in"); };

function AccountMenu({ me }) {
  return (
    <Menu label="Account menu" button={<span className="grid size-7 place-items-center rounded-md border border-line-strong bg-raised text-[11px] font-semibold text-ink">{initials(me.name)}</span>}>
      <div className="mb-1 border-b border-line px-2.5 pt-1 pb-2">
        <p className="truncate text-[13px] font-semibold">{me.name}</p>
        <p className="muted truncate text-xs" title={me.email}>{me.email}</p>
        <p className="muted mt-1 text-xs capitalize">{me.org.role}</p>
      </div>
      <Link to="/app/settings" className="menu-item"><Settings className="size-4 text-ink-3" />Settings</Link>
      <Option icon={LogOut} onClick={signOut}>Sign out</Option>
    </Menu>
  );
}

function Breadcrumb() {
  const found = useLocation().pathname.split("/")[2] ?? "";
  const section = found === "job-executions" ? "jobs" : found;
  const [group, links] = GROUPS.find(([, list]) => list.some(([path]) => path === section)) ?? GROUPS[0];
  const [, label] = links.find(([path]) => path === section) ?? links[0];
  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[13px]">
      <span className="muted max-xl:hidden">{group}</span><span className="muted max-xl:hidden">/</span>
      <span className="truncate font-medium" aria-current="page">{label}</span>
    </nav>
  );
}

export function Header({ me, expanded, onToggle, onSearch }) {
  const mac = /Mac/.test(navigator.platform);
  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-1 border-b border-line bg-side px-3">
      <button className="btn-icon" onClick={onToggle} aria-expanded={expanded} aria-label={expanded ? "Collapse sidebar" : "Expand sidebar"} title="Sidebar (Ctrl+B)">
        <PanelLeft className="size-[18px]" />
      </button>
      <div className="mr-2 min-w-0 max-sm:hidden"><Breadcrumb /></div>
      <span className="mx-1 h-5 w-px bg-line max-sm:hidden" />
      <OrgSwitcher me={me} />
      <SiteSwitcher />
      <div className="ml-auto flex items-center gap-1">
        <button className="flex h-9 cursor-pointer items-center gap-2 rounded-md border border-line-strong bg-surface px-2.5 text-[13px] text-ink-3 hover:bg-raised md:w-64" onClick={onSearch} aria-label="Search and commands">
          <Search className="size-4" /><span className="max-md:hidden">Search or jump to…</span>
          <kbd className="ml-auto rounded border border-line-strong px-1 font-mono text-[10px] max-md:hidden">{mac ? "⌘K" : "Ctrl K"}</kbd>
        </button>
        <Freshness />
        <Notifications />
        <ThemeMenu />
        <AccountMenu me={me} />
      </div>
    </header>
  );
}

/** `open` shows the drawer on small screens; `collapsed` shrinks it to icons on large ones. */
export default function Sidebar({ me, open, collapsed, onClose }) {
  const [tip, setTip] = useState(null);
  const hide = collapsed ? "lg:hidden" : "";
  const hint = (label) => {
    const show = (e) => {
      if (!collapsed || !matchMedia("(min-width: 64rem)").matches) return;
      const box = e.currentTarget.getBoundingClientRect();
      setTip({ label, top: box.top + box.height / 2 });
    };
    const clear = () => setTip(null);
    return { onMouseEnter: show, onFocus: show, onMouseLeave: clear, onBlur: clear };
  };
  return (
    <>
      {open && <button className="fixed inset-0 z-30 bg-black/60 lg:hidden" aria-label="Close menu" onClick={onClose} />}
      <aside className={`${open ? "translate-x-0" : "invisible -translate-x-full"} fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-line bg-side transition-[width,transform] duration-150 lg:visible lg:translate-x-0 ${collapsed ? "lg:w-14" : "lg:w-60"}`}>
        <Link to="/app" className={`flex h-14 shrink-0 items-center gap-2.5 border-b border-line px-4 ${collapsed ? "lg:justify-center lg:px-0" : ""}`} aria-label="BackupWrap home">
          <Mark className="size-7 shrink-0" />
          <span className={`text-[15px] font-semibold tracking-tight ${hide}`}>Backup<span className="text-accent">Wrap</span></span>
        </Link>
        <nav className="min-h-0 flex-1 overflow-y-auto py-2" aria-label="Main">
          {allowed(me).map(([title, links], group) => (
            <div key={title} className={group ? "mt-3" : ""}>
              <p className={`px-4 py-1 text-[11px] font-semibold tracking-wider text-ink-3 uppercase ${hide}`}>{title}</p>
              {collapsed && group > 0 && <hr className="mx-3 mb-2 hidden border-line lg:block" />}
              <ul>
                {links.map(([path, label, Icon]) => (
                  <li key={path}>
                    <NavLink end to={`/app${path && `/${path}`}`} aria-label={label} onClick={() => { setTip(null); onClose(); }} {...hint(label)}
                      className={({ isActive }) => `flex h-8 items-center gap-2.5 border-l-2 px-3.5 text-[13px] transition-colors duration-150 ${collapsed ? "lg:justify-center lg:px-0" : ""} ${isActive
                        ? "border-accent bg-raised font-medium text-ink" : "border-transparent text-ink-2 hover:bg-raised/60 hover:text-ink"}`}>
                      {({ isActive }) => <><Icon className={`size-4 shrink-0 ${isActive ? "text-accent" : ""}`} strokeWidth={1.75} /><span className={`truncate ${hide}`}>{label}</span></>}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <p className={`muted shrink-0 truncate border-t border-line px-4 py-2 text-xs ${hide}`} title={me.org.name}>{me.org.name} · <span className="capitalize">{me.org.role}</span></p>
      </aside>
      {collapsed && tip && (
        <div role="tooltip" style={{ top: tip.top }} className="popover pointer-events-none fixed left-16 z-50 hidden -translate-y-1/2 px-2.5 py-1 text-xs font-medium whitespace-nowrap lg:block">{tip.label}</div>
      )}
    </>
  );
}
