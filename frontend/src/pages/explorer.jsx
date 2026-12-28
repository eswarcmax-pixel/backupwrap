import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ago, PRODUCTS } from "../components/blocks";
import { ResourceIcon } from "../components/icons";
import { Pill, when } from "../components/ui";
import { componentPath } from "../paths";
import { componentName } from "../terms";

const BAD = ["offline", "degraded"];

/** The grouping (site, vendor, backup server, type) is BackupWrap's. Only what appears under a resource's
 *  "vendor relationships" is something the backup software states. */
export function Explorer({ components, shown, filtering }) {
  const byId = new Map(components.map((c) => [`${c.agent_id}|${c.source}|${c.component_id}`, c]));
  const levels = [
    (c) => c.site || "No site",
    (c) => PRODUCTS[c.source].label,
    (c) => `Backup server: ${c.agent}`,
    (c) => componentName(c.type, c.source),
  ];
  if (!shown.length) return <p className="muted panel p-4">{components.length ? "No resources match these filters." : "Nothing collected yet."}</p>;
  return (
    <section className="panel p-3">
      <p className="muted mb-2 text-xs">Sites, vendors, servers and types are groupings made by BackupWrap. Relationships listed under a resource are the ones the backup software reports.</p>
      <Branch items={shown} levels={levels} depth={0} byId={byId} open={filtering} />
    </section>
  );
}

function Branch({ items, levels, depth, byId, open }) {
  if (depth === levels.length) return <ul>{items.map((c) => <Leaf key={c.agent_id + c.source + c.component_id} c={c} byId={byId} />)}</ul>;
  return Object.entries(Object.groupBy(items, levels[depth])).sort().map(([name, group]) => (
    <Node key={name} name={name} group={group} initial={open || depth < 2}>
      <Branch items={group} levels={levels} depth={depth + 1} byId={byId} open={open} />
    </Node>
  ));
}

function Node({ name, group, initial, children }) {
  const [expanded, setExpanded] = useState(null);
  const open = expanded ?? initial;
  const bad = group.filter((c) => BAD.includes(c.status)).length;
  return (
    <div>
      <button type="button" aria-expanded={open} onClick={() => setExpanded(!open)} className="flex w-full cursor-pointer items-center gap-2 rounded px-1 py-1 text-left hover:bg-raised">
        <ChevronRight className={`muted size-4 transition-transform ${open ? "rotate-90" : ""}`} />
        <span className="font-medium">{name}</span>
        <span className="muted text-xs">{group.length}{bad > 0 && <span className="font-semibold text-bad"> · {bad} need attention</span>}</span>
      </button>
      {open && <div className="ml-3 border-l border-line pl-3">{children}</div>}
    </div>
  );
}

function Leaf({ c, byId }) {
  const [open, setOpen] = useState(false);
  const links = c.links.map((l) => ({ ...l, target: byId.get(`${c.agent_id}|${c.source}|${l.to}`) })).filter((l) => l.target);
  return (
    <li>
      <div className="flex items-center gap-2 py-1">
        <button type="button" disabled={!links.length} aria-expanded={open} aria-label={`Vendor relationships of ${c.name}`} onClick={() => setOpen(!open)} className="muted cursor-pointer disabled:invisible">
          <ChevronRight className={`size-4 transition-transform ${open ? "rotate-90" : ""}`} />
        </button>
        <ResourceIcon type={c.type} />
        <Link className="link truncate font-medium" to={componentPath(c)}>{c.name}</Link>
        <Pill state={c.status} />{c.stale && <Pill state="stale" />}
        {links.length > 0 && <span className="muted text-xs">{links.length} {links.length === 1 ? "relationship" : "relationships"}</span>}
      </div>
      {open && (
        <ul className="muted ml-10 text-xs">
          {links.map((l, i) => (
            <li key={i} className="py-0.5" title={l.seen ? `From ${l.via || "vendor data"}, read ${when(l.seen)}` : undefined}>
              {l.kind} <Link className="link" to={componentPath(l.target)}>{l.target.name}</Link> · reported by {PRODUCTS[c.source].label}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** Each category of each server succeeds or fails on its own. */
export function CategorySync({ servers, categories }) {
  if (!categories.length) return <p className="muted panel p-4">No collection has been recorded yet.</p>;
  return servers.map((s) => {
    const rows = categories.filter((c) => c.agent_id === s.agent_id && c.source === s.source);
    if (!rows.length) return null;
    return (
      <section key={s.agent_id + s.source} className="panel overflow-x-auto">
        <h2 className="border-b border-line p-3 font-semibold">{PRODUCTS[s.source].label} · {s.agent}</h2>
        <table className="w-full text-left text-[13px]">
          <thead><tr>{["Category", "Last collection", "Last success", "Found", "New", "Removed", "Requests", "Seconds"].map((h) => <th key={h} className="label px-3 py-2">{h}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.category} className="border-t border-line align-top">
                <td className="px-3 py-1.5">{r.category}{r.error && <p className="text-xs text-bad">{r.error}</p>}{r.parents_total > r.parents_read && <p className="muted text-xs">Read in turns: {r.parents_read.toLocaleString()} of {r.parents_total.toLocaleString()} parents so far in this pass.</p>}{r.ok && !r.complete && !r.parents_total && <p className="muted text-xs">Partial list: nothing is marked as removed from it.</p>}</td>
                <td className="px-3 py-1.5"><span className="flex items-center gap-2"><Pill state={r.ok ? "success" : "failed"} /><span className="muted" title={when(r.at)}>{ago(r.at)}</span></span></td>
                <td className="px-3 py-1.5" title={r.last_success ? when(r.last_success) : undefined}>{r.last_success ? ago(r.last_success) : <span className="muted">Never</span>}</td>
                <td className="px-3 py-1.5">{r.found}</td><td className="px-3 py-1.5">{r.added}</td><td className="px-3 py-1.5">{r.removed}</td>
                <td className="px-3 py-1.5">{r.requests ?? "—"}</td><td className="px-3 py-1.5">{r.seconds ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    );
  });
}
