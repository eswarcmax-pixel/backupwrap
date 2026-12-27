import { ExternalLink, Pause, Pencil, Play, Plus, RefreshCw, Stethoscope, Unplug } from "lucide-react";
import { useState } from "react";
import { Link, useOutletContext, useNavigate } from "react-router-dom";
import { serverPath } from "../paths";
import { api, useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { Drawer, Facts, Figures, Heading, Section, Tabs, useTab, View } from "../components/kit";
import { can, useSite } from "../components/shell";
import { Notice, Pill, useUi, when } from "../components/ui";
import { PAGES, term } from "../terms";
import { CertificatePill, ServerAudit, ServerInfrastructure, ServerJobs, ServerSecurity, ServerStorage, ServerWorkloads } from "./server-tabs";

const HEALTH = {
  connected: ["success", "Connected"], offline: ["offline", "Offline"], auth_failed: ["failed", "Authentication failed"],
  permission_restricted: ["warning", "Permission restricted"], tls_failed: ["failed", "TLS validation failed"],
  unsupported_api: ["failed", "Unsupported API version"], sync_failed: ["failed", "Synchronization failed"], degraded: ["degraded", "Degraded"],
  needs_credentials: ["warning", "Needs credentials"], waiting: ["unknown", "Waiting for first sync"], paused: ["disabled", "Disabled"],
};
const METHODS = {
  veeam: [["password", "User account", "OAuth password sign-in; tokens are renewed automatically."], ["client", "Registered application", "OAuth client id and secret, without a user account."]],
  commvault: [["password", "User account", "POST Login; the session token is renewed by signing in again."], ["token", "Access token", "Created in Commvault Command Center, with its refresh token."]],
};
const DEFAULTS = { veeam: { port: 9419, path: "" }, commvault: { port: 443, path: "/commandcenter/api" } };
const ENVIRONMENTS = ["production", "disaster recovery", "test", "laboratory"];
const DISCOVERS = {
  veeam: "Backup jobs and job sessions, managed servers, backup proxies, backup repositories, scale-out repositories, protection groups and restore points.",
  commvault: "Jobs grouped by subclient, and the client computers they name. MediaAgents, libraries, storage pools, plans and recovery points are not collected yet.",
};
const NAMES = { full: "Full backup", suspend: "Suspend", resume: "Resume", clone: "Clone", jobs: "Job list", history: "Run history", logs: "Logs", start: "Start", stop: "Stop", retry: "Retry", enable: "Enable", disable: "Disable",
  infrastructure: "Infrastructure", capacity: "Capacity" };
const SUPPORT = { available: ["success", "Supported"], restricted: ["warning", "Restricted"], unverified: ["warning", "Not verified"],
  unavailable: ["disabled", "Unsupported"], configuration: ["idle", "Requires configuration"] };
const STEP = { pass: ["success", "Passed"], warn: ["warning", "Note"], fail: ["failed", "Failed"], skipped: ["disabled", "Skipped"] };
const BLANK = { username: "", secret: "", refresh: "", ca_pem: "" };
const FIELDS = ["vendor", "name", "host", "path", "agent_id", "site", "auth_method", "access_mode", "allow_configuration", "allow_infrastructure", "allow_recovery", "allow_failover", "verify_tls", "adopt", "console_url", "environment"];

const Health = ({ c }) => <Pill state={HEALTH[c.health]?.[0]} label={HEALTH[c.health]?.[1]} />;
const Simulator = () => <span className="rounded border border-info px-1.5 text-[11px] font-semibold text-info uppercase">Simulator</span>;
const address = (c) => `${c.host}:${c.port}${c.path}`;
const body = (form) => ({ ...Object.fromEntries(FIELDS.map((k) => [k, form[k] ?? ""])), adopt: !!form.adopt, verify_tls: form.verify_tls,
  port: Number(form.port), tags: String(form.tags ?? "").split(",").map((t) => t.trim()).filter(Boolean) });

function Field({ label, hint, value, onChange, children, ...props }) {
  return (
    <label className="label block">{label}
      {children ?? <input className="input mt-1" value={value} onChange={(e) => onChange(e.target.value)} {...props} />}
      {hint && <span className="muted mt-1 block text-xs font-normal">{hint}</span>}
    </label>
  );
}

function Choice({ name, value, selected, onSelect, title, note }) {
  return (
    <label className={`flex cursor-pointer gap-2 rounded-md border p-3 ${selected === value ? "border-accent bg-raised" : "border-line-strong"}`}>
      <input type="radio" name={name} checked={selected === value} onChange={() => onSelect(value)} />
      <span><span className="block text-[13px] font-medium">{title}</span><span className="muted text-xs">{note}</span></span>
    </label>
  );
}

const vendorChange = (vendor) => ({ vendor, auth_method: "password", ...DEFAULTS[vendor] });

function VendorStep({ form, set }) {
  return (
    <fieldset><legend className="label mb-1">Vendor</legend><div className="grid gap-2">
      <Choice name="vendor" value="veeam" selected={form.vendor} onSelect={(v) => set(vendorChange(v))} title={PRODUCTS.veeam.label} note="Backup Server REST API, port 9419" />
      <Choice name="vendor" value="commvault" selected={form.vendor} onSelect={(v) => set(vendorChange(v))} title={PRODUCTS.commvault.label} note="CommServe, through the Command Center REST API" />
    </div></fieldset>
  );
}

/** Where the server is and what it is called here. */
function ServerStep({ data, form, set, editing }) {
  return (
    <div className="space-y-4">
      <Field label="Display name" value={form.name} onChange={(name) => set({ name })} required maxLength={60} placeholder="Head office Veeam" />
      <div className="grid gap-3 sm:grid-cols-[1fr_7rem]">
        <Field label={`${term("backup_server", form.vendor)} FQDN or IP address`} value={form.host} onChange={(host) => set({ host })} required maxLength={253} placeholder="veeam01.corp.example" autoComplete="off" />
        <Field label="API port" value={form.port} onChange={(port) => set({ port })} required type="number" min={1} max={65535} />
      </div>
      {form.vendor === "commvault" && <Field label="API base path" value={form.path} onChange={(path) => set({ path })} placeholder="/commandcenter/api" maxLength={120} hint="Usually /commandcenter/api or /webconsole/api, depending on the installation." />}
      <Field label="Connect through">
        <select className="input mt-1" value={form.agent_id} disabled={editing} onChange={(e) => set({ agent_id: e.target.value })}>
          {data.direct.available && <option value="">This BackupWrap server (direct)</option>}
          {data.agents.map((a) => <option key={a.id} value={a.id}>Remote collector: {a.name}{a.online ? "" : " (offline)"}</option>)}
        </select>
      </Field>
      {!data.direct.available && <Notice>Direct connections are off: this server needs a credential key and a list of allowed networks. See DEPLOYMENT.md.</Notice>}
      <div className="grid gap-3 sm:grid-cols-2">
        {!form.adopt && <Field label="Datacenter" value={form.site} onChange={(site) => set({ site })} list="connection-sites" maxLength={80} placeholder="Not set" />}
        <Field label="Environment" value={form.environment} onChange={(environment) => set({ environment })} list="connection-environments" maxLength={40} placeholder="Not set" />
      </div>
      <Field label="Tags" value={form.tags} onChange={(tags) => set({ tags })} placeholder="tier-1, finance" hint="Separated by commas. Access policies can use environment and tags." />
      <Field label="Native console address (optional)" value={form.console_url} onChange={(console_url) => set({ console_url })} type="url" maxLength={300} placeholder="https://commandcenter.corp.example" />
      <datalist id="connection-sites">{data.sites.map((s) => <option key={s.id} value={s.name} />)}</datalist>
      <datalist id="connection-environments">{ENVIRONMENTS.map((e) => <option key={e} value={e} />)}</datalist>
    </div>
  );
}

function AccessMode({ data, form, set }) {
  return (
    <fieldset><legend className="label mb-1">Operating mode</legend><div className="grid gap-2 sm:grid-cols-2">
      <Choice name="access_mode" value="monitor" selected={form.access_mode} onSelect={(access_mode) => set({ access_mode })} title="Read only" note="BackupWrap signs in and reads. Anything else is refused before it is sent." />
      <Choice name="access_mode" value="operations" selected={form.access_mode} onSelect={(access_mode) => set({ access_mode })} title="Operations enabled"
        note={form.agent_id === "" && !data.direct.operations ? "Turned off on this server (BACKUPWRAP_DIRECT_OPERATIONS), so it stays read only." : "Job operations your role and the vendor account both allow."} />
    </div>
    {form.access_mode === "operations" && (
      <label className="mt-2 flex items-start gap-2 text-[13px]"><input type="checkbox" checked={!!form.allow_configuration} onChange={(e) => set({ allow_configuration: e.target.checked })} />
        <span>Also allow configuration changes (create, edit and clone jobs). Offered only on our simulators until validated on a real server.</span></label>
    )}
    {form.access_mode === "operations" && (
      <label className="mt-2 flex items-start gap-2 text-[13px]"><input type="checkbox" checked={!!form.allow_infrastructure} onChange={(e) => set({ allow_infrastructure: e.target.checked })} />
        <span>Also allow infrastructure operations (proxies, rescans, maintenance mode). Offered only on our simulators until validated.</span></label>
    )}
    {form.access_mode === "operations" && [["allow_recovery", "Also allow Instant Recovery (publishes a copy of a machine)."], ["allow_failover", "Also allow failover to replicas and undoing it."]].map(([key, text]) => (
      <label key={key} className="mt-2 flex items-start gap-2 text-[13px]"><input type="checkbox" checked={!!form[key]} onChange={(e) => set({ [key]: e.target.checked })} /><span>{text} Simulators only until validated.</span></label>
    ))}
    <p className="muted mt-1 text-xs">File, database and application restores are not available.</p>
    </fieldset>
  );
}

/** The secret fields of a direct connection. Sent once, over the app's own connection, and never shown again. */
function SecretFields({ method, secret, set, keepsCertificate }) {
  return (
    <div className="space-y-4">
      {method !== "token" && <Field label={method === "client" ? "Client id" : "Service account"} value={secret.username} onChange={(username) => set({ username })} required maxLength={200} autoComplete="off" hint="Use a dedicated account with the least privilege that can read." />}
      <Field label={{ password: "Password", client: "Client secret", token: "Access token" }[method]} value={secret.secret} onChange={(value) => set({ secret: value })} required type="password" autoComplete="new-password" />
      {method === "token" && <Field label="Refresh token" value={secret.refresh} onChange={(refresh) => set({ refresh })} type="password" autoComplete="new-password" hint="Lets the access token be renewed." />}
      <Field label="Trusted CA certificate (PEM, optional)" hint={keepsCertificate ? "Leave empty to keep the certificate already stored." : "Needed when your own authority signed the server's certificate, as Veeam does by default. Never paste a private key."}>
        <textarea className="input mt-1 !h-28 !py-2 font-mono text-xs" value={secret.ca_pem} onChange={(e) => set({ ca_pem: e.target.value })} placeholder="-----BEGIN CERTIFICATE-----" spellCheck={false} />
        <input type="file" accept=".pem,.crt,.cer" className="muted mt-1 block text-xs" aria-label="Certificate file" onChange={(e) => e.target.files[0]?.text().then((ca_pem) => set({ ca_pem }))} />
      </Field>
    </div>
  );
}

function Checks({ steps }) {
  return (
    <table className="table">
      <thead><tr><th>Check</th><th className="w-28">Result</th><th>Detail</th></tr></thead>
      <tbody>{steps.map((s) => <tr key={s.step}><td>{s.step}</td><td><Pill state={STEP[s.status]?.[0]} label={STEP[s.status]?.[1]} /></td>
        <td className="muted break-words">{s.detail}{s.category && <p className="mt-1 text-ink"><strong>{s.category}.</strong> {s.advice}</p>}</td></tr>)}</tbody>
    </table>
  );
}

function AddServer({ data, initial, onSaved, onCancel }) {
  const [form, setForm] = useState(() => ({ vendor: "veeam", name: "", host: "", port: 9419, path: "", agent_id: data.direct.available ? "" : data.agents[0]?.id ?? "",
    site: "", environment: "", tags: "", console_url: "", auth_method: "password", access_mode: "monitor", allow_configuration: false, allow_infrastructure: false, allow_recovery: false, allow_failover: false, verify_tls: true, adopt: false, ...initial }));
  const [secret, setSecret] = useState(BLANK);
  const [at, setAt] = useState(0);
  const [checked, setChecked] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const direct = form.agent_id === "";
  const steps = direct ? ["Vendor", "Server", "Sign-in", "Validate", "Review"] : ["Vendor", "Server", "Sign-in", "Review"];
  const step = steps[at];
  // Anything that changes what was checked makes the check out of date.
  const set = (patch) => { setForm((f) => ({ ...f, ...patch })); setChecked(null); setConfirmed(false); };
  const setSecrets = (patch) => { setSecret((s) => ({ ...s, ...patch })); setChecked(null); setConfirmed(false); };
  const request = (path, extra) => {
    setBusy(true);
    setError("");
    return api(path, { ...body(form), ...extra }).finally(() => setBusy(false));
  };
  const next = (e) => {
    e.preventDefault();
    if (at < steps.length - 1) return setAt(at + 1);
    request("/connections", direct ? { credential: secret } : {}).then((saved) => onSaved(saved.id)).catch((x) => setError(x.message));
  };
  const validate = () => request("/connections/validate", { credential: secret }).then(setChecked).catch((x) => setError(x.message));
  const discovery = checked?.steps.find((s) => s.step === "Read-only discovery");
  const permissions = checked?.steps.find((s) => s.step === "Read permissions");

  return (
    <form onSubmit={next} className="space-y-4">
      <ol className="flex flex-wrap gap-x-3 gap-y-1 text-xs" aria-label="Steps">
        {steps.map((s, i) => <li key={s} aria-current={i === at ? "step" : undefined} className={i === at ? "font-semibold text-accent" : i < at ? "" : "muted"}>{i + 1}. {s}</li>)}
      </ol>
      {error && <Notice tone="error">{error}</Notice>}
      {step === "Vendor" && <VendorStep form={form} set={set} />}
      {step === "Server" && <ServerStep data={data} form={form} set={set} />}
      {step === "Sign-in" && (
        <>
          <fieldset><legend className="label mb-1">Sign-in method</legend><div className="grid gap-2 sm:grid-cols-2">
            {METHODS[form.vendor].map(([value, title, note]) => <Choice key={value} name="auth_method" value={value} selected={form.auth_method} onSelect={(auth_method) => set({ auth_method })} title={title} note={note} />)}
          </div></fieldset>
          {direct ? <SecretFields method={form.auth_method} secret={secret} set={setSecrets} />
            : <Notice tone="info">This connection goes through a remote collector. You enter its credential on that computer after saving; BackupWrap never receives it.</Notice>}
          {direct && data.direct.insecure_tls && (
            <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5" checked={form.verify_tls} onChange={(e) => set({ verify_tls: e.target.checked })} />
              <span>Verify the server's TLS certificate (turning this off is for test laboratories only)</span></label>
          )}
          {direct && !data.direct.insecure_tls && <p className="muted text-xs">The server's certificate is always verified.</p>}
          <AccessMode data={data} form={form} set={set} />
        </>
      )}
      {step === "Validate" && (
        <Section title="Connection validation">
          <p className="muted mb-2 text-xs">Checks name resolution, network, certificate, sign-in, version and read permission. It only reads, and saves nothing.</p>
          <button type="button" className="btn" disabled={busy} onClick={validate}><Stethoscope className="size-3" />{busy ? "Checking…" : checked ? "Check again" : "Run checks"}</button>
          {checked && <div className="mt-3"><Checks steps={checked.steps} /></div>}
          {checked && !checked.ok && <Notice tone="error">Fix the failed check before continuing. You can go back to change the details.</Notice>}
        </Section>
      )}
      {step === "Review" && (
        <Section title="Review">
          <Facts items={[["Vendor", PRODUCTS[form.vendor].label], ["Display name", form.name], ["Address", <code className="text-xs">https://{address(form)}</code>],
            ["Connect through", direct ? "This BackupWrap server" : data.agents.find((a) => a.id === form.agent_id)?.name], ["Datacenter", form.site || "Not set"],
            ["Environment", form.environment || "Not set"], ["Tags", form.tags || "None"], ["Sign-in", METHODS[form.vendor].find((m) => m[0] === form.auth_method)?.[1]],
            ["Account", direct && secret.username], ["Operating mode", form.access_mode === "operations" ? "Operations enabled" : "Read only"], ["Certificate check", form.verify_tls ? "On" : "OFF"]]} />
          <h4 className="label mt-4 mb-1">What will be synchronized</h4>
          <p className="text-[13px]">{DISCOVERS[form.vendor]}</p>
          <Facts items={[["Jobs seen now", permissions?.detail], ["Infrastructure seen now", discovery?.detail]]} />
          {checked?.capabilities && <><h4 className="label mt-4 mb-1">Detected capabilities and limitations</h4><Capabilities capabilities={checked.capabilities} /></>}
          <label className="mt-4 flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-0.5" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            <span>I have reviewed this connection. Save it and start synchronization. {form.access_mode === "monitor" ? "Nothing on the backup server will change." : "Permitted users will be able to run job operations on it."}</span></label>
        </Section>
      )}
      <div className="flex justify-between gap-2">
        <button type="button" className="btn" onClick={at ? () => setAt(at - 1) : onCancel}>{at ? "Back" : "Cancel"}</button>
        <button className="btn btn-primary" disabled={busy || (step === "Validate" && !checked?.ok) || (step === "Server" && !direct && !form.agent_id) || (step === "Review" && !confirmed)}>
          {at === steps.length - 1 ? "Save connection" : "Continue"}
        </button>
      </div>
    </form>
  );
}

function EditServer({ data, connection, onSaved, onCancel }) {
  const [form, setForm] = useState(() => ({ ...connection, agent_id: connection.direct ? "" : connection.agent_id, site: connection.site ?? "",
    tags: (connection.tags ?? []).join(", "), adopt: connection.adopted }));
  const [error, setError] = useState("");
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const save = (e) => {
    e.preventDefault();
    setError("");
    api(`/connections/${connection.id}`, body(form), "PUT").then(onSaved).catch((x) => setError(x.message));
  };
  return (
    <form onSubmit={save} className="space-y-4">
      {error && <Notice tone="error">{error}</Notice>}
      <ServerStep data={data} form={form} set={set} editing />
      <fieldset><legend className="label mb-1">Sign-in method</legend><div className="grid gap-2 sm:grid-cols-2">
        {METHODS[form.vendor].map(([value, title, note]) => <Choice key={value} name="auth_method" value={value} selected={form.auth_method} onSelect={(auth_method) => set({ auth_method })} title={title} note={note} />)}
      </div></fieldset>
      <AccessMode data={data} form={form} set={set} />
      <p className="muted text-xs">Changing the address or sign-in method stops the stored credential being used until you enter it again.</p>
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button className="btn btn-primary">Save changes</button>
      </div>
    </form>
  );
}

/** A remote collector's secret is typed on its own computer, never here. */
function CollectorCredential({ c }) {
  const extra = c.verify_tls ? "" : " --allow-insecure-tls";
  return (
    <div className="space-y-2 text-[13px]">
      <p>Run this on the computer where the collector <strong>{c.agent}</strong> runs. It asks for the secret there, and nothing you type is sent to BackupWrap.</p>
      <code className="block rounded-md border border-line bg-raised p-3 text-xs break-all select-all">python -m backupwrap.agent credential set {c.id}{extra}</code>
      <p className="muted text-xs">In Docker: <code>docker compose exec agent python -m backupwrap.agent credential set {c.id} --state /state/agent.json{extra}</code></p>
      <p className="muted text-xs">If your own authority signed the server's certificate, add <code>--ca-file path/to/ca.pem</code>. To rotate a credential, run the same command again.</p>
    </div>
  );
}

function RotateCredential({ c, onDone }) {
  const [secret, setSecret] = useState(BLANK);
  const [error, setError] = useState("");
  const save = (e) => {
    e.preventDefault();
    setError("");
    api(`/connections/${c.id}/credential`, secret, "PUT").then(() => { setSecret(BLANK); onDone(); }).catch((x) => setError(x.message));
  };
  return (
    <form onSubmit={save} className="space-y-4">
      <p className="muted text-xs">The stored credential is encrypted and cannot be displayed. Saving replaces it and tests the connection.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <SecretFields method={c.auth_method} secret={secret} set={(patch) => setSecret((s) => ({ ...s, ...patch }))} keepsCertificate />
      <button className="btn btn-primary">Replace credential</button>
    </form>
  );
}

function Capabilities({ capabilities }) {
  return (
    <table className="table">
      <thead><tr><th className="w-40">Capability</th><th className="w-40">Support</th><th>Restriction</th></tr></thead>
      <tbody>
        {Object.entries(capabilities).map(([key, c]) => (
          <tr key={key}><td>{NAMES[key] ?? key}</td><td><Pill state={SUPPORT[c.status]?.[0]} label={SUPPORT[c.status]?.[1]} /></td><td className="muted">{c.reason}</td></tr>
        ))}
        {!Object.keys(capabilities).length && <tr><td colSpan={3} className="muted">Known after the first synchronization.</td></tr>}
      </tbody>
    </table>
  );
}

export function Details({ id, data, admin, onClose, onChanged }) {
  const resource = useResource(`/connections/${id}`, 5);
  const { toast, confirm } = useUi();
  const [tab, setTab] = useTab("overview");
  const [editing, setEditing] = useState(false);
  const c = resource.data;
  if (!c) return <Drawer title="Connection" onClose={onClose}>{resource.error ? <Notice tone="error">{resource.error}</Notice> : <p className="muted">Loading…</p>}</Drawer>;
  const refresh = () => { resource.reload(); onChanged(); };
  const run = (path, payload, method, done) => api(`/connections/${id}${path}`, payload, method)
    .then(() => { if (done) toast(done); refresh(); }).catch((e) => toast(e.message, false));
  const tabs = [["overview", "Overview"], ["connection", "Connection"], ["jobs", "Jobs"], ["infrastructure", "Infrastructure"], ["workloads", "Protected workloads"],
    ["storage", "Storage"], ["capabilities", "Capabilities"], ["history", "Synchronization history"], ["security", "Security"], ["test", "Diagnostics"],
    ...(admin ? [["audit", "Audit history"], ["credential", "Credential"]] : [])];
  return (
    <Drawer title={c.name} onClose={onClose} subtitle={<><Health c={c} />{c.simulator && <Simulator />}<span>{PRODUCTS[c.vendor].label}</span></>}
      tabs={<Tabs value={tab} onChange={setTab} tabs={tabs} />}>
      {editing ? <EditServer data={data} connection={c} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); refresh(); }} /> : (
        <>
          {c.why && <Notice tone={c.health === "paused" || c.health === "waiting" ? "info" : "warning"}>{c.why}</Notice>}
          <div className="flex flex-wrap gap-2">
            {admin && <>
              <button className="btn btn-sm btn-primary" onClick={() => { setTab("test"); run("/test", {}, "POST"); }}><Stethoscope className="size-3" />Test connection</button>
              {c.direct && <button className="btn btn-sm" onClick={() => run("/sync", {}, "POST", "Synchronization requested.")}><RefreshCw className="size-3" />Synchronize now</button>}
              <button className="btn btn-sm" onClick={() => { setTab("test"); run("/reconnect", {}, "POST"); }}>Reconnect and discover</button>
              <button className="btn btn-sm" onClick={() => run("/pause", { paused: !c.paused }, "POST", c.paused ? "Connection enabled." : "Connection disabled.")}>
                {c.paused ? <Play className="size-3" /> : <Pause className="size-3" />}{c.paused ? "Enable" : "Disable"}</button>
              <button className="btn btn-sm" onClick={() => setEditing(true)}><Pencil className="size-3" />Edit</button>
              <button className="btn btn-sm btn-danger" onClick={async () => {
                if (!await confirm({ title: `Remove ${c.name}?`, body: `BackupWrap removes what it has collected from this server${c.direct ? " and its stored credential" : ""}. Nothing changes on the backup server: its jobs, schedules and backups stay as they are.${c.direct ? "" : " The credential stays on the collector until you remove it there."}`, action: "Remove", danger: true })) return;
                await api(`/connections/${id}`, {}, "DELETE").then(() => { onChanged(); onClose(); }).catch((e) => toast(e.message, false));
              }}><Unplug className="size-3" />Remove</button>
            </>}
            {c.console_url && <a className="btn btn-sm" href={c.console_url} target="_blank" rel="noreferrer noopener"><ExternalLink className="size-3" />Native console</a>}
          </div>
          {tab === "overview" && (
            <>
              <Section title="Status">
                <Facts items={[["Health", <Health c={c} />], ["Problem", c.diagnosis && <><strong>{c.diagnosis.category}.</strong> {c.diagnosis.advice}</>],
                  ["Certificate", <CertificatePill certificate={c.certificate} />], ["API version", c.api_version ?? "Not detected"],
                  ["Last attempt", c.last_attempt && `${ago(c.last_attempt)} (${when(c.last_attempt)})`],
                  ["Last good sync", c.last_success ? `${ago(c.last_success)} (${when(c.last_success)})` : "Never"]]} />
              </Section>
              <Section title="Known resources">
                <Figures items={[["Jobs", "jobs", "/app/jobs"], ["Workloads", "workloads", "/app/protection"], ["Components", "components", "/app/infrastructure"], ["Storage", "storage", "/app/storage"]]
                  .map(([label, key, to]) => ({ label, value: c.counts[key], note: <Link className="link" to={to}>Open</Link> }))} />
              </Section>
              {c.problems.length > 0 && <Section title="Parts that could not be read">{c.problems.map((p) => <p key={p.part} className="text-[13px]">{p.part}: <span className="muted">{p.error ?? p.kind}</span></p>)}</Section>}
            </>
          )}
          {tab === "connection" && (
              <Section title="Connection">
                <Facts items={[["Address", <code className="text-xs">https://{address(c)}</code>], ["Connects through", c.direct ? "This BackupWrap server" : c.agent],
                  ["Datacenter", c.site ?? "Not set"], ["Environment", c.environment || "Not set"], ["Tags", c.tags?.join(", ") || "None"],
                  ["Sign-in", METHODS[c.vendor].find((m) => m[0] === c.auth_method)?.[1]],
                  ["Operating mode", c.access_mode === "operations" ? (c.actions_allowed ? "Operations enabled" : "Operations requested; turned off where the connection runs") : "Read only"],
                  ["Certificate check", c.verify_tls ? "On" : "OFF"], ["API version", c.api_version ?? "Not detected"], ["Last good sync", c.last_success ? `${ago(c.last_success)} (${when(c.last_success)})` : "Never"],
                  ["Migrated", c.adopted && "Taken over from the collector's config file"], ["Id", <code className="text-xs">{c.id}</code>]]} />
              </Section>
          )}
          {tab === "jobs" && <ServerJobs server={c} />}
          {tab === "infrastructure" && <ServerInfrastructure server={c} />}
          {tab === "workloads" && <ServerWorkloads server={c} />}
          {tab === "storage" && <ServerStorage server={c} />}
          {tab === "security" && <ServerSecurity server={c} />}
          {tab === "audit" && admin && <ServerAudit server={c} />}
          {tab === "test" && (
            <Section title="Connection diagnostics">
              {c.test_requested ? <Notice tone="info">Waiting for the checks to run. This usually takes under a minute.</Notice>
                : c.test_result ? <Checks steps={c.test_result} /> : <p className="muted text-[13px]">Not tested since the last change.</p>}
              {c.tested_at && !c.test_requested && <p className="muted mt-2 text-xs">Run {when(c.tested_at)}.</p>}
            </Section>
          )}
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
          {tab === "credential" && (
            <Section title={c.credential === "present" ? "Rotate the credential" : "Enter the credential"}>
              {c.direct ? <RotateCredential c={c} onDone={() => { toast("Credential replaced."); setTab("test"); refresh(); }} /> : <CollectorCredential c={c} />}
            </Section>
          )}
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
  const navigate = useNavigate();
  const open = (id) => navigate(serverPath(id));
  const [adding, setAdding] = useState();
  return (
    <View resource={resource}>{(data) => {
      const shown = data.connections.filter((c) => !site || c.site === site);
      const possible = data.direct.available || data.agents.length > 0;
      return (
        <>
          <Heading title={PAGES.servers} note="Veeam and Commvault environments connected to BackupWrap.">
            {admin && data.platform_admin && <button className="btn btn-primary" disabled={!possible} onClick={() => setAdding({})}><Plus className="size-4" />Add Server</button>}
          </Heading>
          {!possible && <Notice>To add a server, set a credential key for direct connections (see DEPLOYMENT.md) or <Link className="link" to="/app/agents">connect a remote collector</Link>.</Notice>}
          <Figures items={[{ label: "Connections", value: shown.length }, { label: "Connected", value: shown.filter((c) => c.health === "connected").length },
            { label: "Need attention", value: shown.filter((c) => !["connected", "paused"].includes(c.health)).length, tone: "bad" },
            { label: "Disabled", value: shown.filter((c) => c.health === "paused").length }]} />
          <Panel title="Servers" flush>
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>Server</th><th>Health</th><th>Datacenter</th><th>Connects through</th><th>Mode</th><th className="text-right">Jobs</th><th className="text-right">Workloads</th><th>Last good sync</th><th /></tr></thead>
                <tbody>
                  {shown.map((c) => (
                    <tr key={c.id ?? c.agent_id + c.vendor}>
                      <td>
                        {c.managed ? <Link className="link font-medium" to={serverPath(c.id)}>{c.name}</Link> : <span className="font-medium">{c.name}</span>}
                        {c.simulator && <span className="ml-2"><Simulator /></span>}
                        <p className="muted text-xs">{PRODUCTS[c.vendor].label} · {c.managed ? address(c) : "set in the collector's config file"}</p>
                      </td>
                      <td title={c.why}><Health c={c} /></td>
                      <td>{c.site ?? "—"}</td><td>{c.direct ? "Direct" : c.agent}</td>
                      <td className="whitespace-nowrap">{c.access_mode === "operations" ? "Operations" : c.access_mode === "monitor" ? "Read only" : "—"}</td>
                      <td className="text-right tabular-nums">{c.counts.jobs}</td><td className="text-right tabular-nums">{c.counts.workloads}</td>
                      <td title={c.last_success ? when(c.last_success) : undefined}>{ago(c.last_success)}</td>
                      <td className="text-right">{c.managed
                        ? <Link className="btn btn-sm" to={serverPath(c.id)}>Open</Link>
                        : admin && data.platform_admin && <button className="btn btn-sm" onClick={() => setAdding({ vendor: c.vendor, agent_id: c.agent_id, adopt: true, name: c.name, ...DEFAULTS[c.vendor] })}>Manage here</button>}</td>
                    </tr>
                  ))}
                  {!shown.length && <tr><td colSpan={9} className="muted !py-8 text-center">No backup server is connected.</td></tr>}
                </tbody>
              </table>
            </div>
          </Panel>
          {adding && (
            <Drawer title={adding.adopt ? "Manage an existing server" : "Add Server"} subtitle={adding.adopt && "Its history is kept."} onClose={() => setAdding()}>
              <AddServer data={data} initial={adding} onCancel={() => setAdding()} onSaved={(id) => { setAdding(); open(id); }} />
            </Drawer>
          )}
        </>
      );
    }}</View>
  );
}
