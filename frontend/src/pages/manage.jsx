import { Copy, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { ago, DataCard, Panel, Person, PRODUCTS, ProductCell, stateTabs } from "../components/blocks";
import { Figures, Heading, View } from "../components/kit";
import { can, THEMES } from "../components/shell";
import { MyAccess } from "./access";
import { Form, Notice, Pill, useUi, when } from "../components/ui";
import { setPref, usePrefs } from "../prefs";
import { PAGES } from "../terms";

const Time = ({ value }) => <span className="muted whitespace-nowrap" title={when(value)}>{ago(value)}</span>;
const matches = (query, ...values) => values.join(" ").toLowerCase().includes(query.toLowerCase());

function Command({ text }) {
  const { toast } = useUi();
  return (
    <div className="flex items-center gap-2 rounded-md border border-line bg-canvas p-3">
      <code className="flex-1 text-xs break-all">{text}</code>
      <button className="cursor-pointer text-ink-3 hover:text-ink" aria-label="Copy"
        onClick={() => navigator.clipboard.writeText(text).then(() => toast("Copied."))}><Copy className="size-4" /></button>
    </div>
  );
}

export function History() {
  const resource = useResource("/history", 30);
  const [state, setState] = useState("");
  const [query, setQuery] = useState("");
  return (
    <View resource={resource}>{({ days, events }) => {
      const count = (s) => events.filter((e) => e.state === s).length;
      const shown = events.filter((e) => (!state || e.state === state) && matches(query, e.name, e.source));
      return (
        <div className="space-y-5">
          <Heading title={PAGES.history} note={`Status changes and new runs from the last ${days} days.`} />
          <Figures items={[{ label: "Entries shown", value: events.length }, { label: "Successful", value: count("success") },
            { label: "Warnings", value: count("warning"), tone: "warn" }, { label: "Failures", value: count("failed"), tone: "bad" }]} />
          <DataCard title="Timeline" tabs={stateTabs(events, state)} tab={state} onTab={setState} search={query} onSearch={setQuery}
            columns={["Job", "Status", "Run started", "Recorded"]} empty="Nothing recorded yet."
            footer={events.length >= 500 && "Showing the latest 500 entries."}
            rows={shown.map((e) => (
              <tr key={e.id}><td><ProductCell source={e.source} name={e.name} /></td><td><Pill state={e.state} /></td>
                <td><Time value={e.last_run} /></td><td><Time value={e.at} /></td></tr>
            ))} />
        </div>
      );
    }}</View>
  );
}

export function Audit() {
  const me = useOutletContext();
  if (!can(me, "audit.view")) return <Notice>You do not have permission to read the audit log.</Notice>;
  return <AuditEvents />;
}

function AuditEvents() {
  const resource = useResource("/audit", 30);
  const [query, setQuery] = useState("");
  return (
    <View resource={resource}>{({ events }) => (
      <>
        <Heading title={PAGES.audit} note="Sign-ins, operations and settings changes in this organization." />
        <DataCard title="Events" search={query} onSearch={setQuery} columns={["When", "Who", "Event", "Target", "Outcome"]} empty="Nothing recorded yet."
          footer={events.length >= 500 && "Showing the latest 500 entries."}
          rows={events.filter((e) => matches(query, e.actor, e.action, e.target, e.outcome)).map((e, i) => (
            <tr key={i}><td><Time value={e.at} /></td><td>{e.actor}</td><td><code className="text-xs">{e.action}</code></td><td>{e.target}</td>
              <td><span className={e.outcome === "ok" ? "" : "font-semibold text-bad"}>{e.outcome}</span><div className="muted text-xs">{e.detail}</div></td></tr>
          ))} />
      </>
    )}</View>
  );
}

export function Agents() {
  const me = useOutletContext();
  const resource = useResource("/agents", 15);
  const { toast, confirm } = useUi();
  const [pairing, setPairing] = useState();
  return (
    <View resource={resource}>{({ agents: all, sites }) => {
      const agents = all.filter((a) => !a.parent_id && !a.direct);  // the rest stand for connections, listed under Connected Servers
      const online = agents.filter((a) => a.online).length;
      return (
        <div className="space-y-5">
          <Heading title="Site Agents" note="The programs at your sites that read your backup servers. They connect outwards only.">
            {can(me, "agents.manage") && <button className="btn btn-primary" onClick={() => api("/agents/pairing-code", {}).then(setPairing).catch((e) => toast(e.message, false))}><Plus className="size-4" />Add an agent</button>}
          </Heading>
          {pairing && (
            <Panel title="Connect the new agent" hint="Run these on a computer that can reach your backup servers. The code works once and expires in 15 minutes.">
              <div className="space-y-3">
                <Command text={`python -m backupwrap.agent pair --url ${pairing.url} --code ${pairing.code}`} />
                <Command text="python -m backupwrap.agent run" />
                <p className="muted text-xs">Add <code>--actions</code> to allow start, stop, retry, enable and disable.</p>
              </div>
            </Panel>
          )}
          <Figures items={[{ label: "Agents", value: agents.length }, { label: "Online", value: online }, { label: "Offline", value: agents.length - online, tone: "bad" },
            { label: "Allow actions", value: agents.filter((a) => a.actions_allowed).length }]} />
          <datalist id="sites">{sites.map((s) => <option key={s.id} value={s.name} />)}</datalist>
          <DataCard title="Agents" columns={["Agent", "Health", "Backup servers", "Site", "Job actions", "Last seen", ""]} empty="No agents yet."
            rows={agents.map((a) => (
              <tr key={a.id}>
                <td className="font-medium">{a.name}</td>
                <td><Pill state={a.health} /></td>
                <td>{a.servers.map((s) => (
                  <p key={s.source} className="text-xs" title={s.error ?? ""}>
                    <span className="font-medium">{PRODUCTS[s.source].label}</span>{" "}
                    <span className={!s.ok || s.stale || !a.online ? "text-bad" : "muted"}>
                      {!s.ok ? (s.error_kind === "auth" ? "sign-in refused" : s.error_kind === "permission" ? "permission denied" : s.error_kind === "tls" ? "certificate rejected" : "cannot be read") : s.stale || !a.online ? "stale" : "read"} · {ago(s.last_success)}
                    </span>
                  </p>
                ))}</td>
                <td>{can(me, "agents.manage") ? (
                  <input className="input !h-7 !w-32 !text-xs" list="sites" aria-label={`Site of ${a.name}`} placeholder="No site" defaultValue={a.site ?? ""} key={a.site ?? ""} maxLength={80}
                    onBlur={(e) => e.target.value.trim() !== (a.site ?? "") && api(`/agents/${a.id}/site`, { site: e.target.value }, "PUT").then(resource.reload).catch((x) => toast(x.message, false))}
                    onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
                ) : a.site ?? "—"}</td>
                <td>{a.actions_allowed ? "Allowed by the site" : "Off"}</td>
                <td><Time value={a.last_seen} /></td>
                <td className="text-right">{can(me, "agents.manage") && (
                  <button className="btn btn-sm" onClick={async () => {
                    if (!await confirm({ title: "Remove this agent?", body: `${a.name} and its jobs will be removed.`, action: "Remove", danger: true })) return;
                    await api(`/agents/${a.id}`, {}, "DELETE").then(resource.reload).catch((e) => toast(e.message, false));
                  }}><Trash2 className="size-3" />Remove</button>
                )}</td>
              </tr>
            ))} />
        </div>
      );
    }}</View>
  );
}

export function Integrations() {
  const me = useOutletContext();
  return (
    <div className="space-y-4">
      <Heading title="Integrations" note="A Slack or Microsoft Teams message when a job newly fails or an alert is raised." />
      {can(me, "integrations.manage") ? <AlertForm /> : <Notice>You do not have permission to change integrations.</Notice>}
    </div>
  );
}

function AlertForm() {
  const resource = useResource("/alerts");
  const { toast } = useUi();
  return (
    <View resource={resource}>{(setting) => (
      <div className="grid items-start gap-5 xl:grid-cols-3">
        <Panel title="Webhook" hint="Where alerts are sent" className="xl:col-span-2">
          <Form submit="Save" fields={[{ name: "url", label: "Webhook URL (leave empty to turn off)", type: "text", required: false, defaultValue: setting.webhook_url, placeholder: "https://hooks.slack.com/services/…" }]}
            onSubmit={async (values) => {
              const reply = await api("/alerts", { url: values.url, on_failed: "failed" in values, on_warning: "warning" in values, test: "test" in values }, "PUT");
              toast(reply.message);
              resource.reload();
            }}>
            <div className="grid gap-3 sm:grid-cols-3">
              {[["failed", "Failed jobs", setting.on_failed], ["warning", "Warnings", setting.on_warning], ["test", "Send a test message", false]].map(([name, label, checked]) => (
                <label key={name} className="flex cursor-pointer items-center gap-3 rounded-md border border-line p-3 font-medium has-checked:border-accent">
                  <input type="checkbox" name={name} defaultChecked={checked} className="size-4 accent-[var(--accent-fill)]" />{label}
                </label>
              ))}
            </div>
          </Form>
        </Panel>
        <Panel title="Status">
          <Pill state={setting.webhook_url ? "success" : "idle"} label={setting.webhook_url ? "Alerts on" : "Alerts off"} />
          <p className="muted mt-3">Only https Slack and Microsoft Teams webhook addresses are accepted.</p>
        </Panel>
      </div>
    )}</View>
  );
}

export function Settings() {
  const me = useOutletContext();
  const { theme, density } = usePrefs();
  const [setup, setSetup] = useState();
  const [codes, setCodes] = useState();
  const on = me.two_factor;
  const { toast } = useUi();
  return (
    <div className="space-y-5">
      <Heading title="Settings" note="Your appearance preferences and sign-in security." />
      <Panel title="Appearance" hint="Kept in this browser">
        <div className="flex flex-wrap gap-6">
          <fieldset><legend className="label mb-1.5">Theme</legend><div className="flex flex-wrap gap-1">{THEMES.map(([key, label]) => <button key={key} className={`btn ${theme === key ? "border-accent text-accent" : ""}`} aria-pressed={theme === key} onClick={() => setPref("theme", key)}>{label}</button>)}</div></fieldset>
          <fieldset><legend className="label mb-1.5">Table density</legend><div className="flex gap-1">{["comfortable", "compact"].map((key) => <button key={key} className={`btn capitalize ${density === key ? "border-accent text-accent" : ""}`} aria-pressed={density === key} onClick={() => setPref("density", key)}>{key}</button>)}</div></fieldset>
        </div>
      </Panel>
      <div className="grid items-start gap-5 xl:grid-cols-3">
        <Panel title="Authenticator app" hint="A 6-digit code on top of your password" className="xl:col-span-2">
          {on ? (
            <div className="max-w-sm space-y-4">
              <Pill state="success" label="Enabled" />
              {codes ? <><p className="font-medium">Save these new backup codes. The old ones no longer work.</p><Command text={codes.join("  ")} /></>
                : <Form submit="Replace backup codes" fields={[{ name: "password", label: "Confirm your password", type: "password" }]}
                  onSubmit={async (values) => setCodes((await api("/auth/2fa/backup-codes", values)).backup_codes)} />}
            </div>
          ) : !setup ? (
            <div className="max-w-sm">
              <Form submit="Turn on two-factor sign-in" fields={[{ name: "password", label: "Confirm your password", type: "password" }]}
                onSubmit={async (values) => setSetup(await api("/auth/2fa/setup", values))} />
            </div>
          ) : (
            <div className="grid gap-6 md:grid-cols-[auto_1fr]">
              <div><p className="mb-3 font-medium">1. Scan the code</p><img src={setup.qr} alt="Two-factor setup QR code" className="rounded-md" width={190} height={190} /></div>
              <div className="space-y-4">
                <p className="font-medium">2. Save these backup codes. Each works once.</p>
                <Command text={setup.backup_codes.join("  ")} />
                <p className="font-medium">3. Enter the 6-digit code to finish.</p>
                <Form submit="Verify" fields={[{ name: "code", label: "Code", autoComplete: "one-time-code" }]} onSubmit={async (values) => {
                  await api("/auth/2fa/enable", values);
                  window.location.reload();
                }} />
              </div>
            </div>
          )}
        </Panel>
        <Panel title="Your account" hint="Veeam and Commvault are trademarks of their owners. BackupWrap is not affiliated with either.">
          <Person name={me.name} detail={me.email} />
          <p className="muted mt-4">Your roles are listed below.</p>
        </Panel>
      </div>
      <Panel title="Password" hint="At least 12 characters. Changing it signs you out everywhere else.">
        <div className="max-w-sm">
          <Form submit="Change password" fields={[{ name: "current", label: "Current password", type: "password" }, { name: "password", label: "New password", type: "password", autoComplete: "new-password" }]}
            onSubmit={async (values) => {
              await api("/auth/password", values);
              toast("Password changed. Other sign-ins were ended.");
            }} />
        </div>
      </Panel>
      <MyAccess />
    </div>
  );
}
