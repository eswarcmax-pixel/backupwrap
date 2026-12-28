import { CornerDownLeft, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { setPref } from "../prefs";
import { PRODUCTS } from "./blocks";
import { allowed, THEMES, useSite } from "./shell";
import { componentPath, workloadPath } from "../paths";
import { actionLabel, componentName } from "../terms";

const PER_GROUP = 6;

/** Everything here comes from the same organization-scoped endpoints as the screens themselves. */
export default function Palette({ me, onClose }) {
  const navigate = useNavigate();
  const { sites, setSite } = useSite();
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const [found, setFound] = useState({ jobs: [], components: [], incidents: [], operations: [], workloads: [] });
  const [failed, setFailed] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    ref.current.showModal();
    const load = (path, key, field = key) => api(path).then((data) => setFound((f) => ({ ...f, [key]: data[field] }))).catch(() => setFailed(true));
    load("/jobs", "jobs");
    load("/incidents", "incidents");
    load("/activity", "operations", "actions");
    load("/protection", "workloads", "assets");
  }, []);

  useEffect(() => {
    const q = query.trim();
    let current = true;
    if (q.length < 2) setFound((f) => ({ ...f, components: [] }));
    else api(`/infrastructure/list?${new URLSearchParams({ q, size: PER_GROUP })}`)
      .then((data) => current && setFound((f) => ({ ...f, components: data.rows }))).catch(() => current && setFailed(true));
    return () => { current = false; };
  }, [query]);

  const go = (path) => () => navigate(path);
  const items = [
    ...allowed(me).flatMap(([, links]) => links).map(([path, label]) => ({ group: "Go to", label, run: go(`/app${path && `/${path}`}`) })),
    ...found.jobs.map((j) => ({ group: "Jobs", label: j.name, detail: `${PRODUCTS[j.source].label} · ${j.agent}`, extra: j.workload, run: go(`/app/jobs?open=${encodeURIComponent(`${j.agent_id}|${j.source}|${j.job_id}`)}`) })),
    ...found.components.map((c) => ({ group: "Backup Infrastructure", label: c.name, detail: `${componentName(c.type, c.source)} · ${c.agent}`, extra: c.meta.host, run: go(componentPath(c)), matched: true })),
    ...found.workloads.map((a) => ({ group: "Protected workloads", label: a.name, detail: `${a.kind || a.platform || "Workload"}${a.agent ? ` · ${a.agent}` : ""}`, extra: a.platform, run: go(workloadPath(a.id)) })),
    ...found.incidents.filter((i) => !i.resolved_at).map((i) => ({ group: "Alerts", label: i.title, run: go("/app/incidents") })),
    ...found.operations.map((o) => ({ group: "Operations", label: `${actionLabel(o.action, o.source)} · ${o.job_name}`, detail: o.status, run: go("/app/live") })),
    ...sites.map((s) => ({ group: "Sites", label: s, detail: "Show only this site", run: () => setSite(s) })),
    ...THEMES.map(([key, label]) => ({ group: "Preferences", label: `Theme: ${label}`, run: () => setPref("theme", key) })),
  ];
  const q = query.trim().toLowerCase();
  const matching = items.filter((i) => (i.matched ? q.length >= 2 : q ? `${i.label} ${i.detail ?? ""} ${i.extra ?? ""}`.toLowerCase().includes(q) : i.group === "Go to"));
  const groups = [...new Set(matching.map((i) => i.group))].map((g) => [g, matching.filter((i) => i.group === g).slice(0, g === "Go to" ? 20 : PER_GROUP)]);
  const flat = groups.flatMap(([, list]) => list);
  const choose = (item) => { onClose(); item.run(); };

  function keys(e) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      const next = (at + step + flat.length) % (flat.length || 1);
      setAt(next);
      document.getElementById(`result-${next}`)?.scrollIntoView({ block: "nearest" });
    }
    if (e.key === "Enter" && flat[at]) { e.preventDefault(); choose(flat[at]); }
  }

  let index = -1;
  return (
    <dialog ref={ref} aria-label="Search and commands" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}
      className="popover mx-auto mt-[12vh] w-[min(38rem,calc(100%-2rem))] !rounded-xl p-0 text-ink backdrop:bg-black/60">
      <label className="flex items-center gap-2.5 border-b border-line px-4">
        <Search className="muted size-4" />
        <input autoFocus className="h-12 flex-1 bg-transparent text-sm outline-none" placeholder="Search jobs, workloads, infrastructure, alerts, pages…"
          role="combobox" aria-expanded="true" aria-controls="results" aria-activedescendant={flat.length ? `result-${at}` : undefined}
          value={query} onChange={(e) => { setQuery(e.target.value); setAt(0); }} onKeyDown={keys} />
      </label>
      <div id="results" role="listbox" className="max-h-[50vh] overflow-y-auto p-1.5">
        {groups.map(([group, list]) => (
          <div key={group} role="group" aria-label={group}>
            <p className="label px-2.5 pt-2 pb-1">{group}</p>
            {list.map((item) => {
              const n = ++index;
              return (
                <button key={n} id={`result-${n}`} role="option" aria-selected={n === at} tabIndex={-1} className={`menu-item ${n === at ? "bg-raised" : ""}`}
                  onMouseMove={() => setAt(n)} onClick={() => choose(item)}>
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                  {item.detail && <span className="muted text-xs">{item.detail}</span>}
                  {n === at && <CornerDownLeft className="muted size-3.5" />}
                </button>
              );
            })}
          </div>
        ))}
        {!flat.length && <p className="muted px-3 py-8 text-center">Nothing matches “{query}”.</p>}
      </div>
      {failed && <p className="border-t border-line px-4 py-2 text-xs text-warn">Some results could not be loaded.</p>}
    </dialog>
  );
}
