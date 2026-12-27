import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { ago } from "../components/blocks";
import { Figures, Heading, View } from "../components/kit";
import { Pill, useUi, when } from "../components/ui";

export const Severity = ({ level }) => <Pill state={level === "critical" ? "failed" : "warning"} label={level === "critical" ? "Critical" : "Warning"} />;

export default function Incidents() {
  const me = useOutletContext();
  const resource = useResource("/incidents", 30);
  const agents = useResource("/agents");
  const { toast } = useUi();
  const [show, setShow] = useState("open");
  const run = (action, message) => action.then(() => { toast(message); resource.reload(); }).catch((e) => toast(e.message, false));

  return (
    <View resource={resource}>{({ incidents, windows }) => {
      const open = incidents.filter((i) => !i.resolved_at);
      const shown = show === "open" ? open : incidents.filter((i) => i.resolved_at);
      return (
        <div className="space-y-4">
          <Heading title="Incidents" note="One incident per problem. It closes itself when the problem clears. Slack and Teams are told about new ones." />
          <Figures items={[
            { label: "Open", value: open.length },
            { label: "Critical", value: open.filter((i) => i.severity === "critical").length, alert: true },
            { label: "Unacknowledged", value: open.filter((i) => !i.acknowledged_at).length },
            { label: "In maintenance", value: windows.length },
          ]} />
          <section className="card overflow-hidden">
            <div className="flex gap-1 border-b border-slate-200 p-3 dark:border-slate-800">
              {[["open", "Open"], ["resolved", "Resolved"]].map(([key, label]) => <button key={key} className={`btn btn-sm ${show === key ? "btn-primary" : ""}`} aria-pressed={show === key} onClick={() => setShow(key)}>{label}</button>)}
            </div>
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {shown.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center gap-3 p-4">
                  <Severity level={i.severity} />
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{i.title}</p>
                    <p className="muted text-xs">{i.detail}</p>
                    <p className="muted mt-1 text-xs" title={when(i.opened_at)}>
                      Opened {ago(i.opened_at)}
                      {i.acknowledged_at && ` · acknowledged by ${i.acknowledged_by}`}
                      {i.escalated_at && " · escalated"}
                      {i.resolved_at && ` · resolved ${ago(i.resolved_at)} by ${i.resolved_by}`}
                    </p>
                  </div>
                  {me.org.is_admin && !i.resolved_at && (
                    <div className="flex gap-2">
                      {!i.acknowledged_at && <button className="btn btn-sm" onClick={() => run(api(`/incidents/${i.id}/acknowledge`, {}), "Acknowledged.")}>Acknowledge</button>}
                      <button className="btn btn-sm" title="Stays closed for 24 hours even if the problem remains" onClick={() => run(api(`/incidents/${i.id}/resolve`, {}), "Resolved.")}>Resolve</button>
                    </div>
                  )}
                </li>
              ))}
              {!shown.length && <li className="muted py-12 text-center">{show === "open" ? "No open incidents." : "Nothing resolved yet."}</li>}
            </ul>
          </section>
          <section className="card p-4">
            <h2 className="font-semibold">Maintenance windows</h2>
            <p className="muted mb-3 text-xs">While a window is open, no new incidents are raised or sent for what it covers.</p>
            {windows.map((w) => (
              <p key={w.id} className="flex flex-wrap items-center gap-2 py-1">
                <span className="font-medium">{w.agent ?? "All sites"}</span><span className="muted">{w.reason} · until {when(w.ends_at)} · {w.created_by}</span>
                {me.org.is_admin && <button className="btn btn-sm ml-auto" onClick={() => run(api(`/maintenance/${w.id}`, {}, "DELETE"), "Window closed.")}>End now</button>}
              </p>
            ))}
            {!windows.length && <p className="muted">None active.</p>}
            {me.org.is_admin && (
              <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget, data = Object.fromEntries(new FormData(form));
                run(api("/maintenance", { agent_id: data.agent_id || null, hours: Number(data.hours), reason: data.reason }).then(() => form.reset()), "Maintenance started.");
              }}>
                <select className="input w-auto" name="agent_id" aria-label="What it covers"><option value="">All sites</option>{agents.data?.agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
                <input className="input w-28" name="hours" type="number" min="1" max="168" defaultValue="2" aria-label="Hours" required />
                <input className="input w-64" name="reason" placeholder="Reason" aria-label="Reason" maxLength={200} required />
                <button className="btn">Start maintenance</button>
              </form>
            )}
          </section>
        </div>
      );
    }}</View>
  );
}
