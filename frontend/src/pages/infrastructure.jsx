import { CommvaultFiles } from "./files";
import { ResourceIcon } from "../components/icons";
import { useState } from "react";
import { Link, useSearchParams, useNavigate } from "react-router-dom";
import { componentPath, jobPath } from "../paths";
import { Download } from "lucide-react";
import { useResource } from "../api";
import { ago, PRODUCTS } from "../components/blocks";
import { ColumnMenu, Grid, PAGE, useGridSettings } from "../components/grid";
import { bytes, Drawer, Facts, Figures, Heading, SavedViews, SearchBox, Section, Select, Tabs, unique, useTab, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Loading, Notice, Pill, STATE, useUi, when } from "../components/ui";
import { api } from "../api";
import { actionFor, actionLabel } from "../terms";
import { CategorySync, Explorer } from "./explorer";
import { CapacityChart, ForecastNote, Meter } from "./storage";
import { componentKey, componentName, PAGES, term, tip } from "../terms";

export const HEALTH = {
  online: ["success", "Online"], offline: ["failed", "Offline"], degraded: ["warning", "Degraded"],
  maintenance: ["idle", "Maintenance"], unknown: ["unknown", "Unknown"],
};
export const Health = ({ status }) => <Pill state={status} />;
const TYPES_BY_VENDOR = { veeam: ["server", "proxy", "repository", "scaleout", "protectiongroup", "mountserver", "wanaccelerator", "replica", "license", "malwareevent"], commvault: ["commserve", "client", "clientgroup", "mediaagent", "library", "tapedrive", "storagepool", "storagepolicy", "storagecopy", "ddb", "ddbpartition", "plan", "ida", "instance", "backupset", "subclient", "subclientpolicy", "hypervisor", "accessnode", "indexserver", "schedulepolicy", "schedule", "alertrule", "consolealert", "cvevent", "cvuser", "cvusergroup", "cvrole", "organization", "cvworkflow", "keyprovider", "cvlicense", "replicationgroup", "failovergroup", "recoverygroup", "recoverytarget", "drdestination", "operationwindow", "vm"] };
const typeOptions = (vendor) => (vendor ? TYPES_BY_VENDOR[vendor] : Object.values(TYPES_BY_VENDOR).flat()).map((t) => [t, componentName(t, vendor || TYPE_VENDOR[t])]);
const TYPE_VENDOR = Object.fromEntries(Object.entries(TYPES_BY_VENDOR).flatMap(([vendor, types]) => types.map((t) => [t, vendor])));
const TYPE_FACTS = {
  platform: "Platform", restorePoints: "Restore points", sizeBytes: "Size in bytes", created: "Created", streams: "Streams",
  trafficPort: "Traffic port", cacheSize: "Cache size", default: "Default", licensedInstances: "Licensed instances",
  usedInstances: "Used instances", expires: "Expires", supportExpires: "Support expires", detected: "Detected",
  machine: "Machine", detectedBy: "Detected by", os: "Operating system", displayName: "Display name", commcellId: "CommCell ID", version: "Version", servicePack: "Service pack", release: "Release", timeZone: "Time zone", networkReadiness: "Network readiness", agentType: "Agent type", members: "Members", activeStreams: "Active streams", highWatermark: "Stream high watermark", hypervisorType: "Hypervisor type", reportedStatus: "Reported status", poolType: "Pool type", precedence: "Copy precedence", primary: "Primary copy", snapCopy: "Snapshot copy", retentionDays: "Retention (days)", retentionCycles: "Retention (cycles)", sourceCopy: "Source copy", active: "Active", archiverDays: "Archive retention (days)", dataSizeGB: "Data size (GB)", dataWrittenGB: "Data written (GB)", oldestJob: "Oldest job", partitions: "Partitions", savingPercent: "Deduplication saving (%)", sizeOnMedia: "Size on media", applicationSize: "Application size", jobs: "Jobs", path: "Path", offlineReason: "Offline reason", content: "Content", exclusions: "Exclusions", backupEnabled: "Backup enabled", streams: "Streams", disabled: "Disabled", pattern: "Pattern", alertType: "Alert type", category: "Category", severity: "Severity", description: "Description", job: "Job", host: "Host",
};
const RANK = ["offline", "degraded", "unknown", "maintenance", "online"];
const keyOf = (c) => `${c.agent_id}|${c.source}|${c.component_id}`;
const NONE = { q: "", vendor: "", site: "", type: "", status: "" };

const COLUMNS = [
  { key: "name", label: "Component", width: 240, fixed: true, value: (c) => c.name.toLowerCase(), render: (c) => <Link className="link block truncate font-medium" title={c.name} to={componentPath(c)} onClick={(e) => e.stopPropagation()}>{c.name}</Link> },
  { key: "status", label: "Health", width: 150, value: (c) => RANK.indexOf(c.status), render: (c) => <span className="flex items-center gap-1.5"><Health status={c.status} />{c.stale && <Pill state="stale" />}</span> },
  { key: "type", label: "Type", width: 170, value: (c) => c.type, render: (c) => <span className="inline-flex items-center gap-2" title={tip(componentKey(c.type))}><ResourceIcon type={c.type} />{componentName(c.type, c.source)}</span> },
  { key: "vendorType", label: "Vendor type", width: 150, value: (c) => c.meta.vendorType, render: (c) => c.meta.vendorType || <span className="muted">—</span> },
  { key: "vendor", label: "Vendor", width: 110, value: (c) => c.source, render: (c) => PRODUCTS[c.source].label },
  { key: "agent", label: "Backup server", width: 170, value: (c) => c.agent, render: (c) => c.agent },
  { key: "site", label: "Site", width: 120, value: (c) => c.site, render: (c) => c.site || <span className="muted">Not set</span> },
  { key: "raw", label: "Vendor status", width: 170, render: (c) => <span className="muted">{c.raw_status}</span> },
  { key: "seen", label: "Last read", width: 120, value: (c) => c.last_seen, render: (c) => <span title={when(c.last_seen)}>{ago(c.last_seen)}</span> },
];

function Operations({ agent_id, source, component_id, name }) {
  const resource = useResource(`/infrastructure/operations?${new URLSearchParams({ agent_id, source, component_id })}`, 10);
  const { toast, confirm } = useUi();
  const data = resource.data;
  const [form, setForm] = useState(null);
  if (!data || (!data.offered.length && !data.history.length)) return null;
  async function create(e) {
    e.preventDefault();
    const paths = form.paths.split("\n").map((p) => p.trim()).filter(Boolean);
    const { label } = actionFor(form.operation, [source]);
    const what = form.operation === "cv_assign_plan" ? `${actionFor(form.operation, [source]).effect} Plan: ${form.plan}.` : form.operation === "cv_create_subclient" ? `Content: ${paths.join(", ")}. Storage policy: ${form.policy}.` : `In ${name}.`;
    if (!await confirm({ title: `${label}: ${form.name || name}?`, body: `${what} A second person approves it.`, action: "Request" })) return;
    try { toast((await api("/infrastructure/operations", { agent_id, source, component_id, operation: form.operation, name: form.name, paths, policy: form.policy, plan: form.plan })).message, "success"); setForm(null); resource.reload(); }
    catch (err) { toast(err.message, "error"); }
  }
  async function run(operation) {
    if (operation.startsWith("cv_create") || operation === "cv_assign_plan") return setForm({ operation, name: "", paths: "", policy: "", plan: "" });
    const { label, effect } = actionFor(operation, [source]);
    const affected = data.jobs.length ? ` Jobs writing here: ${data.jobs.join(", ")}.` : "";
    if (!await confirm({ title: `${label}: ${name}?`, body: `${effect}${affected}`, action: label, danger: data.approval.includes(operation) })) return;
    try { toast((await api("/infrastructure/operations", { agent_id, source, component_id, operation })).message, "success"); resource.reload(); }
    catch (e) { toast(e.message, "error"); }
  }
  return (
    <Section title="Operations">
      {data.reason ? <p className="muted text-[13px]">{data.reason}</p> : (
        <div className="flex flex-wrap gap-2">{data.offered.map((op) => <button key={op} className="btn" onClick={() => run(op)}>{actionLabel(op, source)}{data.approval.includes(op) ? " (needs approval)" : ""}</button>)}</div>
      )}
      {form && (
        <form className="mt-2 space-y-2" onSubmit={create}>
          {form.operation === "cv_assign_plan" ? (
            <select className="input" required aria-label="Plan" value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value })}>
              <option value="">Choose a plan</option>{data.plans.map((p) => <option key={p}>{p}</option>)}
            </select>
          ) : <input className="input" required maxLength={80} aria-label="Name" placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}
          {form.operation === "cv_create_subclient" && <>
            <textarea className="input" required rows={3} aria-label="Content, one path per line" placeholder="Content, one path per line" value={form.paths} onChange={(e) => setForm({ ...form, paths: e.target.value })} />
            <select className="input" required aria-label="Storage policy" value={form.policy} onChange={(e) => setForm({ ...form, policy: e.target.value })}>
              <option value="">Choose a storage policy</option>{data.policies.map((p) => <option key={p}>{p}</option>)}
            </select>
          </>}
          <div className="flex gap-2"><button className="btn btn-primary">Review</button><button type="button" className="btn" onClick={() => setForm(null)}>Cancel</button></div>
        </form>
      )}
      {data.history.length > 0 && <ul className="mt-2 space-y-1 text-[13px]">{data.history.map((h, n) => <li key={n}><strong>{actionLabel(h.action, source)}</strong> · {h.status} · <span className="muted">{when(h.created_at)}, {h.requested_by}. {h.detail}</span></li>)}</ul>}
    </Section>
  );
}

export function ComponentDrawer({ component, onClose, onOpen }) {
  const { agent_id, source, component_id } = component;
  const resource = useResource(`/infrastructure/component?${new URLSearchParams({ agent_id, source, component_id })}`, 30);
  const data = resource.data;
  const c = data?.component ?? component;
  const [tab, setTab] = useTab("overview");
  const tabs = data && [["overview", "Overview"], ...(data.forecast ? [["capacity", "Capacity"]] : []), ["relationships", "Relationships", data.related.length],
    ["jobs", "Jobs", data.jobs.length], ["alerts", "Alerts", data.incidents.length], ["history", "Health history"]];
  return (
    <Drawer title={c.name ?? "Component"} onClose={onClose} tabs={data && <Tabs value={tab} onChange={setTab} tabs={tabs} />}
      subtitle={data && <><Health status={c.status} /><ResourceIcon type={c.type} /><span>{componentName(c.type, c.source)} · {PRODUCTS[c.source].label} · {c.agent}{c.site ? ` · ${c.site}` : ""}</span></>}>
      {!data ? (resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />) : (
        <>
          {c.stale && <Notice>This was last read {ago(c.last_seen)}. It may no longer be true.</Notice>}
          {tab === "overview" && (
          <Section title="Identity">
            <Facts items={[["Site", c.site], ["Host", c.meta.host], ["Path", c.meta.path], ["Vendor type", c.meta.vendorType], ["Vendor status", c.raw_status],
              ["Description", c.meta.description], ["Immutability", c.meta.immutability], ["Capacity tier", c.meta.capacityTier], ["Archive tier", c.meta.archiveTier],
              ...Object.entries(TYPE_FACTS).filter(([key]) => c.meta[key] != null).map(([key, label]) => [label, String(c.meta[key])]),
              ["Vendor id", <code key="id" className="text-xs">{component_id}</code>], ["First seen", when(c.first_seen)], ["Last read", when(c.last_seen)]]} />
          </Section>
          )}
          {tab === "capacity" && data.forecast && (
            <Section title="Capacity">
              <Meter used={c.total_bytes - c.free_bytes} total={c.total_bytes} />
              <p className="muted mt-1 text-xs">{bytes(c.total_bytes - c.free_bytes)} used of {bytes(c.total_bytes)} · {bytes(c.free_bytes)} free{c.backup_bytes != null && ` · ${bytes(c.backup_bytes)} of backup data`}</p>
              <ForecastNote forecast={data.forecast} />
              <CapacityChart data={data.capacity} total={c.total_bytes} thresholds={data.thresholds} />
            </Section>
          )}
          {tab === "overview" && source === "commvault" && c.type === "subclient" && <CommvaultFiles agent_id={agent_id} component_id={component_id} />}
          {tab === "overview" && <Operations agent_id={agent_id} source={source} component_id={component_id} name={component.name} />}
          {tab === "relationships" && (
          <Section title="Connected components">
            {data.related.map((r, i) => (
              <button key={i} className="flex w-full cursor-pointer items-center gap-2 rounded px-1 py-1 text-left hover:bg-raised" onClick={() => onOpen(r.component)}>
                <span className="muted w-28 shrink-0 text-xs">{r.direction === "to" ? r.kind : `has ${componentName(r.component.type, r.component.source).toLowerCase()}`}</span>
                <span className="flex-1 truncate font-medium">{r.component.name}</span><Health status={r.component.status} />
              </button>
            ))}
            {!data.related.length && <p className="muted">The vendor data does not link this to other components.</p>}
          </Section>
          )}
          {tab === "jobs" && (
          <Section title="Related backup jobs">
            {data.jobs.map((j) => (
              <Link key={j.job_id} to={jobPath({ agent_id, source, job_id: j.job_id })} className="flex items-center gap-2 py-1 hover:text-accent">
                <span className="flex-1 truncate">{j.name}</span><Pill state={j.state} />
              </Link>
            ))}
            {!data.jobs.length && <p className="muted">No job is linked to this component by the vendor.</p>}
          </Section>
          )}
          {tab === "alerts" && (
          <Section title="Alerts">
            {data.incidents.map((i) => <p key={i.id} className="py-0.5"><span className="font-medium">{i.title}</span> <span className="muted text-xs">{when(i.opened_at)} · {i.resolved_at ? "resolved" : "open"}</span></p>)}
            {!data.incidents.length && <p className="muted">None recorded.</p>}
          </Section>
          )}
          {tab === "history" && (
          <Section title="Health history">
            <ol className="space-y-1">{data.health.map((h, i) => <li key={i} className="flex items-center gap-3"><span className="muted w-44 text-xs">{when(h.at)}</span><Health status={h.status} /><span className="muted text-xs">{h.raw_status}</span></li>)}</ol>
          </Section>
          )}
        </>
      )}
    </Drawer>
  );
}

const ROW = 46, BOX = 34, WIDTH = 190, GAP = 58;

/** Only links the vendor data states are drawn. */
function Topology({ servers, onOpen }) {
  const resource = useResource("/infrastructure/list?type=server,proxy,repository,scaleout&sort=type,name&size=500", 30);
  if (!resource.data) return resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;
  const { rows: components, total } = resource.data;
  const drawn = servers.map((server) => {
    const mine = components.filter((c) => c.agent_id === server.agent_id && c.source === server.source);
    const columns = [
      [term("backup_server", server.source), [{ component_id: "backupserver", name: `${PRODUCTS[server.source].label} · ${server.agent}`, status: !server.ok ? "offline" : server.stale ? "unknown" : "online", links: [] }]],
      ["Managed Servers", mine.filter((c) => c.type === "server")],
      ["Backup Proxies and Repositories", mine.filter((c) => c.type === "proxy" || c.type === "repository")],
      ["Scale-out Backup Repositories", mine.filter((c) => c.type === "scaleout")],
    ];
    if (!mine.some((c) => ["server", "proxy", "repository", "scaleout"].includes(c.type))) {
      return (
        <section key={server.agent_id + server.source} className="panel p-4">
          <h3 className="font-semibold">{PRODUCTS[server.source].label} · {server.agent}</h3>
          <p className="muted mt-1">No infrastructure relationships are available from this server, so no diagram is drawn.</p>
        </section>
      );
    }
    const at = new Map();
    columns.forEach(([, list], x) => list.forEach((c, y) => at.set(c.component_id, { x: x * (WIDTH + GAP), y: 24 + y * ROW })));
    const height = 24 + Math.max(...columns.map(([, list]) => list.length)) * ROW;
    const width = columns.length * WIDTH + (columns.length - 1) * GAP;
    const edges = mine.flatMap((c) => c.links.filter((l) => at.has(l.to) && at.has(c.component_id)).map((l) => [at.get(c.component_id), at.get(l.to), `${c.name} ${l.kind}`]));
    return (
      <section key={server.agent_id + server.source} className="panel overflow-x-auto p-4">
        <svg width={width} height={height} role="img" aria-label={`Topology of ${server.agent}`} className="text-ink">
          {columns.map(([title], x) => <text key={title} x={x * (WIDTH + GAP)} y={12} fill="var(--ink-3)" className="text-[11px]">{title}</text>)}
          {edges.map(([a, b, label], i) => {
            const [left, right] = a.x < b.x ? [a, b] : [b, a];
            const x1 = left.x + WIDTH, x2 = right.x, y1 = left.y + BOX / 2, y2 = right.y + BOX / 2;
            return <path key={i} d={`M${x1} ${y1} C${x1 + GAP / 2} ${y1} ${x2 - GAP / 2} ${y2} ${x2} ${y2}`} fill="none" stroke="var(--line-strong)" strokeWidth="1.5"><title>{label}</title></path>;
          })}
          {columns.flatMap(([, list]) => list.map((c) => {
            const { x, y } = at.get(c.component_id);
            const click = c.type ? () => onOpen(c) : undefined;
            return (
              <g key={c.component_id} transform={`translate(${x} ${y})`} onClick={click} tabIndex={click ? 0 : undefined} role={click ? "button" : undefined}
                onKeyDown={(e) => click && e.key === "Enter" && click()} className={click ? "cursor-pointer" : ""}>
                <rect width={WIDTH} height={BOX} rx="6" fill="var(--raised)" stroke="var(--line)" />
                <circle cx="14" cy={BOX / 2} r="4" fill={STATE[HEALTH[c.status][0]].color} />
                <text x="26" y={BOX / 2 + 4} fill="currentColor" className="text-xs">{c.name.length > 24 ? `${c.name.slice(0, 23)}…` : c.name}</text>
                <title>{`${c.name}: ${HEALTH[c.status][1]}`}</title>
              </g>
            );
          }))}
        </svg>
      </section>
    );
  });
  return <>{total > components.length && <Notice>The diagram shows the first {components.length} of {total.toLocaleString()} servers, proxies and repositories.</Notice>}{drawn}</>;
}

export default function Infrastructure() {
  const resource = useResource("/infrastructure", 30);
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState("inventory");
  const filters = { ...NONE, ...Object.fromEntries(params) };
  const setFilters = (next) => setParams(Object.fromEntries(Object.entries({ ...NONE, ...next }).filter(([, v]) => v)), { replace: true });
  const set = (key) => (value) => setFilters({ ...filters, [key]: value });
  const [settings, setSettings, defaults] = useGridSettings("infrastructure", { key: "status", direction: 1 }, ["vendorType", "site", "raw"]);
  const navigate = useNavigate();
  const open = (c) => navigate(componentPath(c));
  const { site } = useSite();
  const wanted = Object.fromEntries(Object.entries({ ...filters, site: filters.site || site,
    sort: settings.sorts.map((s) => (s.direction < 0 ? "-" : "") + s.key).join(",") }).filter(([, v]) => v));
  const query = new URLSearchParams(wanted).toString();
  const [paged, setPaged] = useState({ query, page: 0 });
  const page = paged.query === query ? paged.page : 0;  // other filters or order: back to the first page
  const list = useResource(`/infrastructure/list?${query}&page=${page}&size=${PAGE}`, 30);

  return (
    <View resource={resource}>{(data) => {
      const { syncs } = data;
      const servers = data.servers.filter((s) => !site || s.site === site);
      const components = data.summary.filter((c) => !site || c.site === site);  // counts, not the resources
      const count = (rows) => rows.reduce((total, r) => total + r.n, 0);
      const all = count(components);
      const narrowed = components.filter((c) => (!filters.vendor || c.source === filters.vendor) && (!filters.site || c.site === filters.site)
        && (!filters.type || c.type === filters.type) && (!filters.status || c.status === filters.status));
      const figure = (status, label, tone) => ({ label, tone, value: count(components.filter((c) => c.status === status)),
        active: filters.status === status, onClick: () => set("status")(filters.status === status ? "" : status) });
      const problems = syncs.flatMap((s) => s.problems.map((p) => ({ ...p, source: s.source, agent: servers.find((x) => x.agent_id === s.agent_id)?.agent })));
      const groups = (get) => Object.entries(Object.groupBy(components, get));
      return (
        <>
          <Heading title={PAGES.infrastructure} note={`${site || "All sites"} · what your backup servers report, read-only.`}>
            {tab === "inventory" && <><a className="btn" href={`/api/infrastructure/export.csv?${query}`} title="The rows matching your filters" download><Download className="size-4" />CSV</a><SavedViews page="infrastructure" current={filters} onApply={setFilters} /><ColumnMenu columns={COLUMNS} settings={settings} onChange={setSettings} defaults={defaults} /></>}
          </Heading>
          {servers.filter((s) => s.stale || !s.ok).map((s) => <Notice key={s.agent_id + s.source} tone={s.ok ? "warning" : "error"}>{PRODUCTS[s.source].label} at {s.agent}: {s.ok ? "data is stale" : s.error}. Last successful read: {ago(s.last_success)}.</Notice>)}
          {problems.map((p, i) => <Notice key={i}>{PRODUCTS[p.source].label} at {p.agent}: {p.part} could not be read, so earlier results are kept. {p.error}</Notice>)}
          {servers.some((s) => s.source === "commvault") && <Notice>Commvault is read as its API pages and Python SDK describe, and has not been tried on a real CommServe. Health is not judged, and mount paths and data paths are not collected.</Notice>}
          <Figures items={[figure("online", "Online"), figure("offline", "Offline", "bad"), figure("degraded", "Degraded", "warn"), figure("maintenance", "Maintenance"), figure("unknown", "Unknown")]} />
          <div className="grid gap-4 md:grid-cols-2">
            {[["By vendor", groups((c) => PRODUCTS[c.source].label)], ["By site", groups((c) => c.site || "No site")]].map(([title, list]) => (
              <section key={title} className="panel p-4">
                <h2 className="mb-2 font-semibold">{title}</h2>
                {list.map(([name, items]) => {
                  const bad = count(items.filter((c) => c.status === "offline" || c.status === "degraded"));
                  return <p key={name} className="flex justify-between py-0.5"><span>{name}</span><span className="muted">{count(items).toLocaleString()} components · <span className={bad ? "font-semibold text-bad" : ""}>{bad} need attention</span></span></p>;
                })}
                {!list.length && <p className="muted">Nothing collected yet.</p>}
              </section>
            ))}
          </div>
          <Tabs value={tab} onChange={setTab} tabs={[["inventory", "Inventory", all], ["explorer", "Explorer"], ["topology", "Topology"], ["sync", "Collection", data.categories.filter((c) => !c.ok).length || undefined]]} />
          {tab === "inventory" ? (
            <section className="panel overflow-hidden">
              <div className="flex flex-wrap gap-2 border-b border-line p-3">
                <SearchBox label="Search name, host, type or id" value={filters.q} onChange={set("q")} />
                <Select label="Vendor" value={filters.vendor} onChange={(vendor) => setFilters({ ...filters, vendor, type: "" })} options={Object.entries(PRODUCTS).map(([k, p]) => [k, p.label])} />
                <Select label="Site" value={filters.site} onChange={set("site")} options={unique(components, (c) => c.site)} />
                <Select label="Type" value={filters.type} onChange={set("type")} options={typeOptions(filters.vendor)} />
                <Select label="Health" value={filters.status} onChange={set("status")} options={Object.entries(HEALTH).map(([k, v]) => [k, v[1]])} />
                {Object.values(filters).some(Boolean) && <button className="btn" onClick={() => setFilters(NONE)}>Clear</button>}
              </div>
              {list.error && <Notice tone="error">{list.error}</Notice>}
              <Grid columns={COLUMNS} rows={list.data?.rows ?? []} rowKey={keyOf} settings={settings} onSettings={setSettings} onOpen={open}
                server={{ total: list.data?.total ?? 0, page, onPage: (next) => setPaged({ query, page: next }) }}
                empty={!list.data ? "Loading…" : all ? "No components match these filters." : "Nothing collected yet. The agent reads infrastructure every few minutes."} />
            </section>
          ) : tab === "explorer" ? (
            <>
              <div className="flex flex-wrap gap-2">
                <SearchBox label="Search resources" value={filters.q} onChange={set("q")} />
                <Select label="Health" value={filters.status} onChange={set("status")} options={Object.entries(HEALTH).map(([k, v]) => [k, v[1]])} />
              </div>
              <Explorer key={query} summary={narrowed} filters={wanted} />
            </>
          ) : tab === "sync" ? (
            <div className="space-y-4"><CategorySync servers={servers} categories={data.categories} /></div>
          ) : (
            <div className="space-y-4">
              <Topology servers={servers} onOpen={open} />
              {!servers.length && <p className="muted">No backup servers are connected.</p>}
            </div>
          )}
        </>
      );
    }}</View>
  );
}
