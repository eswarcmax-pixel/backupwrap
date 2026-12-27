import { Activity, BellRing, CheckCircle2, Clock, Copy, Download, FileBarChart, History as HistoryIcon, KeyRound, Plus, Server, ShieldCheck, ShieldOff, Trash2, UserCheck, Users, Wifi, WifiOff, XCircle, Zap } from "lucide-react";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { ago, DataCard, Hero, Panel, Person, PRODUCTS, ProductCell, Stat, stateTabs } from "../components/blocks";
import { Form, Loading, Notice, Pill, STATE, useUi, when } from "../components/ui";

const BRAND = STATE.running.color;
const QUIET = STATE.idle.color;
const RED = STATE.failed.color;

const View = ({ resource, children }) =>
  resource.data ? children(resource.data) : resource.error ? <Notice tone="error">{resource.error}</Notice> : <Loading />;

const Time = ({ value }) => <span className="muted whitespace-nowrap" title={when(value)}>{ago(value)}</span>;
const matches = (query, ...values) => values.join(" ").toLowerCase().includes(query.toLowerCase());
const Stats = ({ children }) => <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">{children}</div>;

function Command({ text }) {
  const { toast } = useUi();
  return (
    <div className="flex items-center gap-2 rounded-xl bg-slate-950 p-3 text-slate-100 ring-1 ring-white/10">
      <code className="flex-1 text-xs break-all">{text}</code>
      <button className="cursor-pointer text-slate-400 hover:text-white" aria-label="Copy"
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
          <Hero icon={HistoryIcon} eyebrow="History" title="Every run, on record" meta={`Status changes and new runs from the last ${days} days`} />
          <Stats>
            <Stat icon={Clock} color={QUIET} value={events.length} label="Entries shown" />
            <Stat icon={CheckCircle2} color={BRAND} value={count("success")} label="Successful" />
            <Stat icon={Zap} color={STATE.warning.color} value={count("warning")} label="Warnings" />
            <Stat icon={XCircle} color={RED} value={count("failed")} label="Failures" />
          </Stats>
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

const RESULT = {
  completed: "bg-indigo-500/10 text-indigo-600 dark:text-indigo-300", running: "bg-indigo-500/10 text-indigo-600 dark:text-indigo-300",
  failed: "bg-red-500/10 text-red-600 dark:text-red-300", unknown: "bg-orange-500/10 text-orange-600 dark:text-orange-300",
  queued: "bg-slate-500/10 text-slate-600 dark:text-slate-300", dispatched: "bg-slate-500/10 text-slate-600 dark:text-slate-300",
  accepted: "bg-slate-500/10 text-slate-600 dark:text-slate-300", expired: "bg-slate-500/10 text-slate-500",
};

export function ActivityLog() {
  const me = useOutletContext();
  const resource = useResource("/activity", 10);
  const [query, setQuery] = useState("");
  return (
    <View resource={resource}>{({ actions }) => {
      const count = (...states) => actions.filter((a) => states.includes(a.status)).length;
      return (
        <div className="space-y-5">
          <Hero icon={Activity} eyebrow="Operations" title="Who did what, and what came of it" meta="An operation is completed only when the backup server shows it took effect" />
          <Stats>
            <Stat icon={Activity} color={BRAND} value={actions.length} label="Operations" />
            <Stat icon={CheckCircle2} color={BRAND} value={count("completed")} label="Completed" />
            <Stat icon={Clock} color={QUIET} value={count("queued", "dispatched", "accepted", "running")} label="In progress" />
            <Stat icon={XCircle} color={RED} value={count("failed", "expired", "unknown")} label="Failed or unknown" />
          </Stats>
          <DataCard title="Operations" search={query} onSearch={setQuery} columns={["Requested by", "Action", "Job", "Result", "When"]} empty="No operations yet."
            rows={actions.filter((a) => matches(query, a.requested_by, a.job_name, a.action, a.status)).map((r) => (
              <tr key={r.id}>
                <td><Person name={r.requested_by.split("@")[0].replace(/[._-]+/g, " ")} detail={r.requested_by} /></td>
                <td className="font-medium capitalize">{r.action}</td><td>{r.job_name}</td>
                <td><span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${RESULT[r.status]}`}>{r.status}</span><div className="muted mt-1 text-xs">{r.detail}</div></td>
                <td><Time value={r.created_at} /></td>
              </tr>
            ))} />
          {me.org.is_admin && <AuditLog />}
        </div>
      );
    }}</View>
  );
}

function AuditLog() {
  const resource = useResource("/audit", 30);
  const [query, setQuery] = useState("");
  return (
    <View resource={resource}>{({ events }) => (
      <DataCard title="Audit log" search={query} onSearch={setQuery} columns={["When", "Who", "Event", "Target", "Outcome"]} empty="Nothing recorded yet."
        footer={events.length >= 500 && "Showing the latest 500 entries."}
        rows={events.filter((e) => matches(query, e.actor, e.action, e.target, e.outcome)).slice(0, 100).map((e, i) => (
          <tr key={i}><td><Time value={e.at} /></td><td>{e.actor}</td><td><code className="text-xs">{e.action}</code></td><td>{e.target}</td>
            <td><span className={e.outcome === "ok" ? "" : "font-semibold text-red-600 dark:text-red-400"}>{e.outcome}</span><div className="muted text-xs">{e.detail}</div></td></tr>
        ))} />
    )}</View>
  );
}

export function Reports() {
  const resource = useResource("/reports");
  return (
    <View resource={resource}>{({ days, sources }) => {
      const total = sources.reduce((sum, s) => sum + s.results, 0);
      const good = sources.reduce((sum, s) => sum + s.good, 0);
      return (
        <div className="space-y-5">
          <Hero icon={FileBarChart} eyebrow="Reports" title={total ? `${Math.round((100 * good) / total)}% of runs succeeded` : "No finished runs yet"}
            meta={`${total} finished results in the last ${days} days`}>
            <a className="btn btn-primary" href="/api/reports/export.csv"><Download className="size-4" />Download CSV</a>
          </Hero>
          <div className="grid gap-5 md:grid-cols-2">
            {Object.entries(PRODUCTS).map(([key, { label, icon: Icon, badge }]) => {
              const row = sources.find((s) => s.source === key);
              const rate = row ? Math.round((100 * row.good) / row.results) : null;
              return (
                <Panel key={key} title={`${label} success rate`} hint="Warnings count as success"
                  aside={<span className={`grid size-10 place-items-center rounded-xl ${badge}`}><Icon className="size-5" /></span>}>
                  <div className="text-5xl font-semibold tracking-tight tabular-nums">{rate === null ? "—" : `${rate}%`}</div>
                  <div className="my-4 h-2.5 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                    <div className="h-full rounded-full bg-indigo-500" style={{ width: `${rate ?? 0}%` }} />
                  </div>
                  <dl className="grid grid-cols-3 gap-3">
                    {[["Results", row?.results ?? 0], ["Succeeded", row?.good ?? 0], ["Failed", row ? row.results - row.good : 0]].map(([name, value]) => (
                      <div key={name} className="rounded-xl bg-slate-50 p-3 dark:bg-slate-800/50"><dt className="muted text-xs">{name}</dt><dd className="text-lg font-semibold tabular-nums">{value}</dd></div>
                    ))}
                  </dl>
                </Panel>
              );
            })}
          </div>
        </div>
      );
    }}</View>
  );
}

export function Agents() {
  const me = useOutletContext();
  const resource = useResource("/agents", 15);
  const { toast, confirm } = useUi();
  const [pairing, setPairing] = useState();
  return (
    <View resource={resource}>{({ agents, sites }) => {
      const online = agents.filter((a) => a.online).length;
      return (
        <div className="space-y-5">
          <Hero icon={Server} tone={agents.length && online === agents.length ? "emerald" : "amber"} eyebrow="Site agents"
            title={!agents.length ? "No sites connected" : `${online} of ${agents.length} online`} meta="The programs at your sites that read your backup servers">
            {me.org.is_admin && <button className="btn btn-primary" onClick={() => api("/agents/pairing-code", {}).then(setPairing).catch((e) => toast(e.message, false))}><Plus className="size-4" />Add an agent</button>}
          </Hero>
          {pairing && (
            <Panel title="Connect the new agent" hint="Run these on a computer that can reach your backup servers. The code works once and expires in 15 minutes.">
              <div className="space-y-3">
                <Command text={`python -m backupwrap.agent pair --url ${pairing.url} --code ${pairing.code}`} />
                <Command text="python -m backupwrap.agent run" />
                <p className="muted text-xs">Add <code>--actions</code> to allow start, stop, retry, enable and disable.</p>
              </div>
            </Panel>
          )}
          <Stats>
            <Stat icon={Server} color={BRAND} value={agents.length} label="Agents" />
            <Stat icon={Wifi} color={BRAND} value={online} label="Online" />
            <Stat icon={WifiOff} color={RED} value={agents.length - online} label="Offline" />
            <Stat icon={Zap} color={QUIET} value={agents.filter((a) => a.actions_allowed).length} label="Allow actions" />
          </Stats>
          <datalist id="sites">{sites.map((s) => <option key={s.id} value={s.name} />)}</datalist>
          <DataCard title="Agents" columns={["Agent", "Health", "Backup servers", "Site", "Job actions", "Last seen", ""]} empty="No agents yet."
            rows={agents.map((a) => (
              <tr key={a.id}>
                <td><div className="flex items-center gap-3"><span className="grid size-9 place-items-center rounded-xl bg-indigo-500/10 text-indigo-500"><Server className="size-4" /></span><span className="font-medium">{a.name}</span></div></td>
                <td><Pill state={{ online: "success", degraded: "warning", offline: "failed" }[a.health]} label={{ online: "Online", degraded: "Degraded", offline: "Offline" }[a.health]} /></td>
                <td>{a.servers.map((s) => (
                  <p key={s.source} className="text-xs" title={s.error ?? ""}>
                    <span className="font-medium">{PRODUCTS[s.source].label}</span>{" "}
                    <span className={!s.ok || s.stale || !a.online ? "text-red-600 dark:text-red-400" : "muted"}>
                      {!s.ok ? (s.error_kind === "auth" ? "sign-in refused" : s.error_kind === "permission" ? "permission denied" : s.error_kind === "tls" ? "certificate rejected" : "cannot be read") : s.stale || !a.online ? "stale" : "read"} · {ago(s.last_success)}
                    </span>
                  </p>
                ))}</td>
                <td>{me.org.is_admin ? (
                  <input className="input h-8 w-32 text-xs" list="sites" aria-label={`Site of ${a.name}`} placeholder="No site" defaultValue={a.site ?? ""} key={a.site ?? ""} maxLength={80}
                    onBlur={(e) => e.target.value.trim() !== (a.site ?? "") && api(`/agents/${a.id}/site`, { site: e.target.value }, "PUT").then(resource.reload).catch((x) => toast(x.message, false))}
                    onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
                ) : a.site ?? "—"}</td>
                <td>{a.actions_allowed ? "Allowed by the site" : "Off"}</td>
                <td><Time value={a.last_seen} /></td>
                <td className="text-right">{me.org.is_admin && (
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

export function Alerts() {
  const me = useOutletContext();
  return (
    <div className="space-y-5">
      <Hero icon={BellRing} eyebrow="Alerts" title="Hear about failures first" meta="A Slack or Microsoft Teams message when a job newly fails" />
      {me.org.is_admin ? <AlertForm /> : <Notice>Only owners and admins can change alerts.</Notice>}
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
          <Form submit="Save" fields={[{ name: "url", label: "Webhook URL (leave empty to turn off)", type: "url", required: false, defaultValue: setting.webhook_url, placeholder: "https://hooks.slack.com/services/…" }]}
            onSubmit={async (values) => {
              const reply = await api("/alerts", { url: values.url, on_failed: "failed" in values, on_warning: "warning" in values, test: "test" in values }, "PUT");
              toast(reply.message);
              resource.reload();
            }}>
            <div className="grid gap-3 sm:grid-cols-3">
              {[["failed", "Failed jobs", setting.on_failed], ["warning", "Warnings", setting.on_warning], ["test", "Send a test message", false]].map(([name, label, checked]) => (
                <label key={name} className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 p-3 font-medium has-checked:border-indigo-500 has-checked:bg-indigo-500/5 dark:border-slate-700">
                  <input type="checkbox" name={name} defaultChecked={checked} className="size-4 accent-indigo-600" />{label}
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

export function Team() {
  const me = useOutletContext();
  const resource = useResource("/team");
  const { toast, confirm } = useUi();
  const [link, setLink] = useState("");
  const [query, setQuery] = useState("");
  return (
    <View resource={resource}>{({ members }) => (
      <div className="space-y-5">
        <Hero icon={Users} eyebrow="Team" title={me.org.name} meta="Members can view. Admins can also run job actions and change settings." />
        <Stats>
          <Stat icon={Users} color={BRAND} value={members.length} label="People" />
          <Stat icon={KeyRound} color={QUIET} value={members.filter((m) => m.role !== "member").length} label="Owners and admins" />
          <Stat icon={UserCheck} color={BRAND} value={members.filter((m) => m.two_factor).length} label="With two-factor" />
          <Stat icon={ShieldOff} color={STATE.warning.color} value={members.filter((m) => !m.two_factor).length} label="Without two-factor" />
        </Stats>
        <div className={`grid items-start gap-5 ${me.org.is_admin ? "xl:grid-cols-3" : ""}`}>
          <div className="min-w-0 xl:col-span-2">
            <DataCard title="Members" search={query} onSearch={setQuery} columns={["Person", "Role", "Two-factor", ""]} empty="No members."
              rows={members.filter((m) => matches(query, m.name, m.email, m.role)).map((m) => (
                <tr key={m.id}><td><Person name={m.name} detail={m.email} /></td><td className="capitalize">{m.role}</td>
                  <td><Pill state={m.two_factor ? "success" : "idle"} label={m.two_factor ? "On" : "Off"} /></td>
                  <td className="text-right">{m.removable && (
                    <button className="btn btn-sm" onClick={async () => {
                      if (!await confirm({ title: "Remove this member?", body: m.email, action: "Remove", danger: true })) return;
                      await api(`/team/members/${m.id}`, {}, "DELETE").then(resource.reload).catch((e) => toast(e.message, false));
                    }}><Trash2 className="size-3" />Remove</button>
                  )}</td></tr>
              ))} />
          </div>
          {me.org.is_admin && (
            <Panel title="Invite a teammate" hint="Creates a one-time link you send them">
              <Form submit="Create invitation link" fields={[{ name: "email", label: "Email", type: "email" }]}
                onSubmit={async (values) => setLink((await api("/team/invitations", values)).link)}>
                <label className="block"><span className="mb-1.5 block font-medium">Role</span>
                  <select name="role" className="input"><option value="member">Member (view only)</option><option value="admin">Admin (actions and settings)</option></select></label>
              </Form>
              {link && <div className="mt-4 space-y-2"><p className="muted text-xs">Send them this link. It expires in 7 days.</p><Command text={link} /></div>}
            </Panel>
          )}
        </div>
      </div>
    )}</View>
  );
}

export function Security() {
  const me = useOutletContext();
  const [setup, setSetup] = useState();
  const on = me.two_factor;
  return (
    <div className="space-y-5">
      <Hero icon={ShieldCheck} tone={on ? "emerald" : "amber"} eyebrow="Account security" title={on ? "Two-factor sign-in is on" : "Add a second step to sign-in"} meta={me.email} />
      <div className="grid items-start gap-5 xl:grid-cols-3">
        <Panel title="Authenticator app" hint="A 6-digit code on top of your password" className="xl:col-span-2">
          {on ? <Pill state="success" label="Enabled" /> : !setup ? (
            <div className="max-w-sm">
              <Form submit="Turn on two-factor sign-in" fields={[{ name: "password", label: "Confirm your password", type: "password" }]}
                onSubmit={async (values) => setSetup(await api("/auth/2fa/setup", values))} />
            </div>
          ) : (
            <div className="grid gap-6 md:grid-cols-[auto_1fr]">
              <div><p className="mb-3 font-medium">1. Scan the code</p><img src={setup.qr} alt="Two-factor setup QR code" className="rounded-xl" width={190} height={190} /></div>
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
        <Panel title="Your account">
          <Person name={me.name} detail={me.email} />
          <p className="muted mt-4 capitalize">Role: {me.org.role}</p>
        </Panel>
      </div>
    </div>
  );
}
