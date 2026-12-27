import { Activity, BellRing, Database, FileBarChart, History, LayoutDashboard, ListChecks, LogOut, Network, Server, ShieldCheck, Siren, Users } from "lucide-react";
import { useState } from "react";
import { NavLink } from "react-router-dom";
import { api } from "../api";
import { initials } from "./blocks";
import { Mark } from "./ui";

export const GROUPS = [
  ["Monitor", [["", "Dashboard", LayoutDashboard], ["jobs", "Job Center", ListChecks], ["infrastructure", "Infrastructure", Network], ["storage", "Storage", Database], ["incidents", "Incidents", Siren], ["history", "History", History], ["activity", "Activity", Activity], ["reports", "Reports", FileBarChart]]],
  ["Manage", [["agents", "Agents", Server], ["alerts", "Alerts", BellRing], ["team", "Team", Users], ["security", "Security", ShieldCheck]]],
];

const signOut = async () => { await api("/auth/sign-out", {}); window.location.assign("/"); };

/** `open` shows the drawer on small screens; `collapsed` shrinks it to icons on large ones. */
export default function Sidebar({ me, open, collapsed, onClose }) {
  const [tip, setTip] = useState(null);  // label beside an icon in the collapsed rail
  const hide = collapsed ? "lg:hidden" : "";
  const centre = collapsed ? "lg:justify-center lg:px-0" : "";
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
      {open && <button className="fixed inset-0 z-30 bg-slate-950/60 lg:hidden" aria-label="Close menu" onClick={onClose} />}
      <aside className={`${open ? "translate-x-0" : "invisible -translate-x-full"} fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-white/[0.06] bg-[#0b0e0f] text-slate-400 transition-all duration-200 lg:visible lg:translate-x-0 ${collapsed ? "lg:w-20" : "lg:w-64"}`}>
        <div className={`flex h-16 shrink-0 items-center gap-3 border-b border-white/[0.06] px-5 ${centre}`}>
          <Mark className="size-8 shrink-0" />
          <div className={`min-w-0 leading-tight ${hide}`}>
            <div className="text-[15px] font-semibold tracking-tight text-white">Backup<span className="text-indigo-300">Wrap</span></div>
            <div className="text-[11px] text-slate-500">Backup operations</div>
          </div>
        </div>

        <nav className="min-h-0 flex-1 overflow-y-auto px-3 py-4" aria-label="Main">
          {GROUPS.map(([title, links], group) => (
            <div key={title} className={group ? "mt-6" : ""}>
              <p className={`mb-1.5 px-3 text-xs font-medium text-slate-500 ${hide}`}>{title}</p>
              {collapsed && group > 0 && <hr className="mx-3 -mt-3 mb-3 hidden border-white/10 lg:block" />}
              <ul className="space-y-1">
                {links.map(([path, label, Icon]) => (
                  <li key={path}>
                    <NavLink end to={`/app${path && `/${path}`}`} aria-label={label} onClick={() => { setTip(null); onClose(); }} {...hint(label)}
                      className={({ isActive }) => `group relative flex h-9 items-center gap-3 rounded-lg px-3 text-[13.5px] font-medium transition-colors ${centre} ${isActive
                        ? "bg-indigo-500/10 text-white"
                        : "hover:bg-white/[0.05] hover:text-slate-100"}`}>
                      {({ isActive }) => (
                        <>
                          {isActive && <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-indigo-400" />}
                          <Icon className={`size-[17px] shrink-0 ${isActive ? "text-indigo-300" : "text-slate-500 group-hover:text-slate-300"}`} strokeWidth={1.75} />
                          <span className={hide}>{label}</span>
                        </>
                      )}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>

        <div className={`flex shrink-0 items-center gap-3 border-t border-white/[0.06] px-4 py-3 ${collapsed ? "lg:flex-col lg:gap-2 lg:px-0" : ""}`}>
          <span {...hint(me.name)} className="grid size-9 shrink-0 place-items-center rounded-lg bg-indigo-500/15 text-xs font-semibold text-indigo-200">{initials(me.name)}</span>
          <div className={`min-w-0 flex-1 leading-tight ${hide}`}>
            <div className="truncate text-[13px] font-medium text-slate-100">{me.name}</div>
            <div className="truncate text-xs text-slate-500" title={me.email}>{me.email}</div>
          </div>
          <button className="cursor-pointer rounded-lg p-2 text-slate-500 transition-colors hover:bg-white/[0.06] hover:text-slate-100" aria-label="Sign out"
            {...hint("Sign out")} onClick={signOut}>
            <LogOut className="size-4" />
          </button>
        </div>
      </aside>
      {collapsed && tip && (
        <div role="tooltip" style={{ top: tip.top }} className="pointer-events-none fixed left-[5.5rem] z-50 hidden -translate-y-1/2 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-white shadow-lg lg:block">
          {tip.label}
        </div>
      )}
    </>
  );
}
