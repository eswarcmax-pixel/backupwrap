import { Pause, Pencil, Play, Plus, RefreshCw, Stethoscope, Unplug } from "lucide-react";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { Drawer, Facts, Figures, Heading, Section, Tabs, View } from "../components/kit";
import { can, useSite } from "../components/shell";
import { Notice, Pill, useUi, when } from "../components/ui";
import { PAGES, term } from "../terms";

const HEALTH = {
  connected: ["success", "Connected"], offline: ["offline", "Offline"], auth_failed: ["failed", "Authentication failed"],
  permission_restricted: ["warning", "Permission restricted"], tls_failed: ["failed", "TLS validation failed"],
  unsupported_api: ["failed", "Unsupported API version"], sync_failed: ["failed", "Synchronization failed"], degraded: ["degraded", "Degraded"],
  needs_credentials: ["warning", "Needs credentials"], waiting: ["unknown", "Waiting for first sync"], paused: ["disabled", "Paused"],
};
const METHODS = {
  veeam: [["password", "User account", "OAuth password sign-in; tokens are renewed automatically."], ["client", "Registered application", "OAuth client id and secret, without a user account."]],
  commvault: [["password", "User account", "POST Login; the session token is renewed by signing in again."], ["token", "Access token", "Created in Commvault Command Center, with its refresh token."]],
};
const DEFAULTS = { veeam: { port: 9419, path: "" }, commvault: { port: 443, path: "/commandcenter/api" } };
const NAMES = { jobs: "Job list", history: "Run history", logs: "Logs", start: "Start", stop: "Stop", retry: "Retry", enable: "Enable", disable: "Disable",
  suspend: "Suspend", resume: "Resume", infrastructure: "Infrastructure", capacity: "Capacity" };
const SUPPORT = { available: ["success", "Supported"], unverified: ["warning", "Unverified"], unavailable: ["disabled", "Not available"] };
const STEP = { pass: ["success", "Passed"], warn: ["warning", "Note"], fail: ["failed", "Failed"], skipped: ["disabled", "Skipped"] };

const Health = ({ c }) => <Pill state={HEALTH[c.health]?.[0]} label={HEALTH[c.health]?.[1]} />;
const Simulator = () => <span className="rounded border border-info px-1.5 text-[11px] font-semibold text-info uppercase">Simulator</span>;
const address = (c) => `${c.host}:${c.port}${c.path}`;

/** Where the secret is typed: on the agent's machine, never here. */
function CredentialSteps({ c }) {
  const extra = c.verify_tls ? "" : " --allow-insecure-tls";
  return (
    <div className="space-y-2 text-[13px]">
      <p>Run this on the computer where the agent <strong>{c.agent}</strong> runs. It asks for the secret there, and nothing you type is sent to BackupWrap.</p>
      <code className="block rounded-md border border-line bg-raised p-3 text-xs break-all select-all">python -m backupwrap.agent credential set {c.id}{extra}</code>
      <p className="muted text-xs">In Docker: <code>docker compose exec agent python -m backupwrap.agent credential set {c.id} --state /state/agent.json{extra}</code></p>
      <p className="muted text-xs">If your own authority signed the server's certificate, add <code>--ca-file path/to/ca.pem</code>. To rotate a credential, run the same command again.</p>
    </div>
  );
}

function TestResult({ c }) {
  if (c.test_requested) return <Notice tone="info">Waiting for the site agent to run the checks. This takes one sync, usually under a minute.</Notice>;
  if (!c.test_result) return <p className="muted text-[13px]">Not tested since the last change.</p>;
  return (
    <table className="table">
      <thead><tr><th>Check</th><th className="w-28">Result</th><th>Detail</th></tr></thead>
      <tbody>{c.test_result.map((s) => <tr key={s.step}><td>{s.step}</td><td><Pill state={STEP[s.status]?.[0]} label={STEP[s.status]?.[1]} /></td><td className="muted break-words">{s.detail}</td></tr>)}</tbody>
    </table>
  );
}

function ConnectionForm({ data, initial, onSaved, onCancel }) {
  const editing = !!initial?.id;
  const [form, setForm] = useState(() => initial?.id
    ? { ...initial, site: initial.site ?? "", adopt: initial.adopted }
    : { vendor: "veeam", name: "", host: "", port: 9419, path: "", agent_id: data.agents[0]?.id ?? "", site: "", auth_method: "password", access_mode: "monitor", verify_tls: true, adopt: false, ...initial });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = Object.fromEntries(["vendor", "name", "host", "path", "agent_id", "site", "auth_method", "access_mode", "verify_tls", "adopt"].map((k) => [k, form[k]]));
    try {
      const saved = await api(editing ? `/connections/${initial.id}` : "/connections", { ...body, port: Number(form.port) }, editing ? "PUT" : "POST");
      onSaved(saved.id ?? initial.id);
    } catch (x) {
      setError(x.message);
      setBusy(false);
    }
  };
  const choice = (name, value, title, note) => (
    <label key={value} className={`flex cursor-pointer gap-2 rounded-md border p-3 ${form[name] === value ? "border-accent bg-raised" : "border-line-strong"}`}>
      <input type="radio" name={name} checked={form[name] === value} onChange={() => set(name === "vendor" ? { vendor: value, auth_method: "password", ...DEFAULTS[value] } : { [name]: value })} />
      <span><span className="block text-[13px] font-medium">{title}</span><span className="muted text-xs">{note}</span></span>
    </label>
  );
  const field = (label, name, props) => (
    <label className="label">{label}<input className="input mt-1" value={form[name]} onChange={(e) => set({ [name]: e.target.value })} {...props} /></label>
  );
  return (
    <form onSubmit={save} className="space-y-4">
      {error && <Notice tone="error">{error}</Notice>}
      {!editing && <fieldset><legend className="label mb-1">Vendor</legend><div className="grid gap-2 sm:grid-cols-2">
        {choice("vendor", "veeam", PRODUCTS.veeam.label, "Backup Server REST API, port 9419")}
        {choice("vendor", "commvault", PRODUCTS.commvault.label, "CommServe, through the Command Center REST API")}
      </div></fieldset>}
      {field("Connection name", "name", { required: true, maxLength: 60, placeholder: "Head office Veeam" })}
      <div className="grid gap-3 sm:grid-cols-[1fr_7rem]">
        {field(`${term("backup_server", form.vendor)} host name or IP address`, "host", { required: true, maxLength: 253, placeholder: "veeam01.corp.example", autoComplete: "off" })}
        {field("HTTPS port", "port", { required: true, type: "number", min: 1, max: 65535 })}
      </div>
      {form.vendor === "commvault" && field("API entry point", "path", { placeholder: "/commandcenter/api", maxLength: 120 })}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="label">Site agent<select className="input mt-1" value={form.agent_id} disabled={editing} onChange={(e) => set({ agent_id: e.target.value })}>
          {data.agents.map((a) => <option key={a.id} value={a.id}>{a.name}{a.online ? "" : " (offline)"}</option>)}</select></label>
        {!form.adopt && field("Site", "site", { list: "connection-sites", maxLength: 80, placeholder: "No site" })}
        <datalist id="connection-sites">{data.sites.map((s) => <option key={s.id} value={s.name} />)}</datalist>
      </div>
      <fieldset><legend className="label mb-1">Sign-in method</legend><div className="grid gap-2 sm:grid-cols-2">{METHODS[form.vendor].map(([value, title, note]) => choice("auth_method", value, title, note))}</div></fieldset>
      <fieldset><legend className="label mb-1">Access mode</legend><div className="grid gap-2 sm:grid-cols-2">
        {choice("access_mode", "monitor", "Monitor only", "BackupWrap reads and never changes anything.")}
        {choice("access_mode", "operations", "Monitor and operate jobs", "Also needs an agent started with --actions. The vendor account's permissions still apply.")}
      </div></fieldset>
      <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5" checked={form.verify_tls} onChange={(e) => set({ verify_tls: e.target.checked })} />
        <span>Verify the server's TLS certificate</span></label>
      {!form.verify_tls && <Notice tone="error">Anyone on the network path could read the credential. Use this only in a test laboratory; the agent must also be told to allow it.</Notice>}
      <p className="muted text-xs">Passwords, secrets and tokens are not entered here. After saving, you enter them on the site agent.</p>
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary" disabled={busy || !form.agent_id}>{editing ? "Save changes" : "Save connection"}</button>
      </div>
    </form>
  );
}

function Capabilities({ capabilities }) {
  return (
    <table className="table">
      <thead><tr><th className="w-40">Capability</th><th className="w-32">Support</th><th>Restriction</th></tr></thead>
      <tbody>
        {Object.entries(capabilities).map(([key, c]) => (
          <tr key={key}><td>{NAMES[key] ?? key}</td><td><Pill state={SUPPORT[c.status]?.[0]} label={SUPPORT[c.status]?.[1]} /></td><td className="muted">{c.reason}</td></tr>
        ))}
        <tr><td>Provisioning</td><td><Pill state="disabled" label="Not available" /></td><td className="muted">BackupWrap does not create or change backup configuration.</td></tr>
        <tr><td>Recovery</td><td><Pill state="disabled" label="Not available" /></td><td className="muted">BackupWrap does not start restores.</td></tr>
      </tbody>
    </table>
  );
}

function Details({ id, data, admin, onClose, onChanged }) {
  const resource = useResource(`/connections/${id}`, 5);
  const { toast, confirm } = useUi();
  const [tab, setTab] = useState("overview");
  const [editing, setEditing] = useState(false);
  const c = resource.data;
  if (!c) return <Drawer title="Connection" onClose={onClose}>{resource.error ? <Notice tone="error">{resource.error}</Notice> : <p className="muted">Loading…</p>}</Drawer>;
  const run = (path, body, method, done) => api(`/connections/${id}${path}`, body, method)
    .then(() => { if (done) toast(done); resource.reload(); onChanged(); }).catch((e) => toast(e.message, false));
  const tabs = [["overview", "Overview"], ["test", "Connection test"], ["capabilities", "Capabilities"], ["history", "History"], ["credential", "Credential"]];
  return (
    <Drawer title={c.name} onClose={onClose} subtitle={<><Health c={c} />{c.simulator && <Simulator />}<span>{PRODUCTS[c.vendor].label}</span></>}
      tabs={<Tabs value={tab} onChange={setTab} tabs={tabs} />}>
      {editing ? <ConnectionForm data={data} initial={c} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); resource.reload(); onChanged(); }} /> : (
        <>
          {c.why && <Notice tone={c.health === "paused" || c.health === "waiting" ? "info" : "warning"}>{c.why}</Notice>}
          {admin && (
            <div className="flex flex-wrap gap-2">
              <button className="btn btn-sm btn-primary" onClick={() => { setTab("test"); run("/test", {}, "POST"); }}><Stethoscope className="size-3" />Test connection</button>
              <button className="btn btn-sm" onClick={() => { setTab("test"); run("/reconnect", {}, "POST"); }}><RefreshCw className="size-3" />Reconnect</button>
              <button className="btn btn-sm" onClick={() => run("/pause", { paused: !c.paused }, "POST", c.paused ? "Synchronization resumed." : "Synchronization paused.")}>
                {c.paused ? <Play className="size-3" /> : <Pause className="size-3" />}{c.paused ? "Resume" : "Pause"} sync</button>
              <button className="btn btn-sm" onClick={() => setEditing(true)}><Pencil className="size-3" />Edit</button>
              <button className="btn btn-sm btn-danger" onClick={async () => {
                if (!await confirm({ title: `Disconnect ${c.name}?`, body: "BackupWrap removes what it has collected from this server. Nothing changes on the backup server: its jobs, schedules and backups stay as they are. The credential stays on the agent until you remove it there.", action: "Disconnect", danger: true })) return;
                await api(`/connections/${id}`, {}, "DELETE").then(() => { onChanged(); onClose(); }).catch((e) => toast(e.message, false));
              }}><Unplug className="size-3" />Disconnect</button>
            </div>
          )}
          {tab === "overview" && (
            <>
              <Section title="Connection">
                <Facts items={[["Address", <code className="text-xs">https://{address(c)}</code>], ["Site agent", c.agent], ["Site", c.site ?? "No site"],
                  ["Sign-in", METHODS[c.vendor].find((m) => m[0] === c.auth_method)?.[1]], ["Access", c.access_mode === "operations" ? (c.actions_allowed ? "Monitor and operate" : "Operate requested; the agent allows monitoring only") : "Monitor only"],
                  ["Certificate check", c.verify_tls ? "On" : "OFF"], ["API version", c.api_version ?? "Not detected"], ["Last good sync", c.last_success ? `${ago(c.last_success)} (${when(c.last_success)})` : "Never"],
                  ["Migrated", c.adopted && "Taken over from the agent's config file"], ["Id", <code className="text-xs">{c.id}</code>]]} />
              </Section>
              <Section title="Known resources">
                <Figures items={[["Jobs", "jobs", "/app/jobs"], ["Workloads", "workloads", "/app/protection"], ["Components", "components", "/app/infrastructure"], ["Storage", "storage", "/app/storage"]]
                  .map(([label, key, to]) => ({ label, value: c.counts[key], note: <Link className="link" to={to}>Open</Link> }))} />
              </Section>
              {c.problems.length > 0 && <Section title="Parts that could not be read">{c.problems.map((p) => <p key={p.part} className="text-[13px]">{p.part}: <span className="muted">{p.error ?? p.kind}</span></p>)}</Section>}
            </>
          )}
          {tab === "test" && <Section title="Preflight checks"><TestResult c={c} />{c.tested_at && !c.test_requested && <p className="muted mt-2 text-xs">Run {when(c.tested_at)}.</p>}</Section>}
          {tab === "capabilities" && <Section title="What this connection can do"><Capabilities capabilities={c.capabilities ?? {}} /></Section>}
          {tab === "history" && (
            <Section title="Synchronization history">
              {c.history.length ? (
                <table className="table"><thead><tr><th>When</th><th>Outcome</th><th>Detail</th></tr></thead>
                  <tbody>{c.history.map((h) => <tr key={h.at}><td className="whitespace-nowrap">{when(h.at)}</td><td><Pill state={h.ok ? "success" : "failed"} label={h.ok ? "Read" : "Failed"} /></td><td className="muted break-words">{h.detail}</td></tr>)}</tbody></table>
              ) : <p className="muted text-[13px]">No synchronization yet.</p>}
              <p className="muted mt-2 text-xs">A line is added when the outcome changes, and every 15 minutes.</p>
            </Section>
          )}
          {tab === "credential" && <Section title={c.credential === "present" ? "Rotate the credential" : "Enter the credential"}><CredentialSteps c={c} /></Section>}
        </>
      )}
    </Drawer>
  );
}

export default function Servers() {
  const me = useOutletContext();
  const admin = can(me, "connections.manage");
  const resource = useResource("/connections", 10);
  const { site } = useSite();
  const [open, setOpen] = useState();
  const [adding, setAdding] = useState();
  return (
    <View resource={resource}>{(data) => {
      const shown = data.connections.filter((c) => !site || c.site === site);
      return (
        <>
          <Heading title={PAGES.servers} note="Veeam and Commvault installations read by your site agents.">
            {admin && <button className="btn btn-primary" disabled={!data.agents.length} onClick={() => setAdding({})}><Plus className="size-4" />Add backup server</button>}
          </Heading>
          {!data.agents.length && <Notice>Connect a site agent first. <Link className="link" to="/app/agents">Site Agents</Link></Notice>}
          <Figures items={[{ label: "Connections", value: shown.length }, { label: "Connected", value: shown.filter((c) => c.health === "connected").length },
            { label: "Need attention", value: shown.filter((c) => !["connected", "paused"].includes(c.health)).length, tone: "bad" },
            { label: "Paused", value: shown.filter((c) => c.health === "paused").length }]} />
          <Panel title="Servers" flush>
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>Connection</th><th>Health</th><th>Site</th><th>Agent</th><th className="text-right">Jobs</th><th className="text-right">Workloads</th><th>Last good sync</th><th /></tr></thead>
                <tbody>
                  {shown.map((c) => (
                    <tr key={c.id ?? c.agent_id + c.vendor}>
                      <td>
                        {c.managed ? <button className="link cursor-pointer font-medium" onClick={() => setOpen(c.id)}>{c.name}</button> : <span className="font-medium">{c.name}</span>}
                        {c.simulator && <span className="ml-2"><Simulator /></span>}
                        <p className="muted text-xs">{PRODUCTS[c.vendor].label} · {c.managed ? address(c) : "set in the agent's config file"}</p>
                      </td>
                      <td title={c.why}><Health c={c} /></td>
                      <td>{c.site ?? "—"}</td><td>{c.agent}</td>
                      <td className="text-right tabular-nums">{c.counts.jobs}</td><td className="text-right tabular-nums">{c.counts.workloads}</td>
                      <td title={c.last_success ? when(c.last_success) : undefined}>{ago(c.last_success)}</td>
                      <td className="text-right">{c.managed
                        ? <button className="btn btn-sm" onClick={() => setOpen(c.id)}>Details</button>
                        : admin && <button className="btn btn-sm" onClick={() => setAdding({ vendor: c.vendor, agent_id: c.agent_id, adopt: true, name: c.name, ...DEFAULTS[c.vendor] })}>Manage here</button>}</td>
                    </tr>
                  ))}
                  {!shown.length && <tr><td colSpan={8} className="muted !py-8 text-center">No backup server is connected.</td></tr>}
                </tbody>
              </table>
            </div>
          </Panel>
          {adding && (
            <Drawer title={adding.adopt ? "Manage an existing server" : "Add backup server"} subtitle={adding.adopt && "Its history is kept."} onClose={() => setAdding()}>
              <ConnectionForm data={data} initial={adding} onCancel={() => setAdding()} onSaved={(id) => { setAdding(); setOpen(id); resource.reload(); }} />
            </Drawer>
          )}
          {open && <Details id={open} data={data} admin={admin} onClose={() => setOpen()} onChanged={resource.reload} />}
        </>
      );
    }}</View>
  );
}
