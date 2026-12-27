import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { api, useResource } from "../api";
import { ago } from "../components/blocks";
import { Figures, Heading, View } from "../components/kit";
import { can, useSite } from "../components/shell";
import { Pill, useUi, when } from "../components/ui";
import { PAGES } from "../terms";

export const Severity = ({ level }) => <Pill state={level} />;

export default function Incidents() {
  const me = useOutletContext();
  const resource = useResource("/incidents", 30);
  const agents = useResource("/agents");
  const { toast } = useUi();
  const [show, setShow] = useState("open");
  const { site, agents: siteAgents } = useSite();
  const run = (action, message) => action.then(() => { toast(message); resource.reload(); }).catch((e) => toast(e.message, false));

  return (
    <View resource={resource}>{({ incidents: all, windows }) => {
      const incidents = all.filter((i) => !site || siteAgents.some((a) => a.id === i.agent_id && a.site === site));
      const open = incidents.filter((i) => !i.resolved_at);
      const shown = show === "open" ? open : incidents.filter((i) => i.resolved_at);
      return (
        <>
          <Heading title={PAGES.alerts} note="One alert per problem. It closes itself when the problem clears. Slack and Teams are told about new ones." />
          <Figures items={[
            { label: "Open", value: open.length },
            { label: "Critical", value: open.filter((i) => i.severity === "critical").length, tone: "crit" },
            { label: "Unacknowledged", value: open.filter((i) => !i.acknowledged_at).length },
            { label: "In maintenance", value: windows.length },
          ]} />
          <section className="panel overflow-hidden">
            <div className="flex gap-1 border-b border-line p-3">
              {[["open", "Open"], ["resolved", "Resolved"]].map(([key, label]) => <button key={key} className={`btn btn-sm ${show === key ? "border-accent text-accent" : ""}`} aria-pressed={show === key} onClick={() => setShow(key)}>{label}</button>)}
            </div>
            <ul className="divide-y divide-line">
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
                  {can(me, "incidents.manage") && !i.resolved_at && (
                    <div className="flex gap-2">
                      {!i.acknowledged_at && <button className="btn btn-sm" onClick={() => run(api(`/incidents/${i.id}/acknowledge`, {}), "Acknowledged.")}>Acknowledge</button>}
                      <button className="btn btn-sm" title="Stays closed for 24 hours even if the problem remains" onClick={() => run(api(`/incidents/${i.id}/resolve`, {}), "Resolved.")}>Resolve</button>
                    </div>
                  )}
                </li>
              ))}
              {!shown.length && <li className="muted py-12 text-center">{show === "open" ? "No open alerts." : "Nothing resolved yet."}</li>}
            </ul>
          </section>
          <section className="panel p-4">
            <h2 className="font-semibold">Maintenance windows</h2>
            <p className="muted mb-3 text-xs">While a window is open, no new alerts are raised or sent for what it covers.</p>
            {windows.map((w) => (
              <p key={w.id} className="flex flex-wrap items-center gap-2 py-1">
                <span className="font-medium">{w.agent ?? "All sites"}</span><span className="muted">{w.reason} · until {when(w.ends_at)} · {w.created_by}</span>
                {can(me, "incidents.manage") && <button className="btn btn-sm ml-auto" onClick={() => run(api(`/maintenance/${w.id}`, {}, "DELETE"), "Window closed.")}>End now</button>}
              </p>
            ))}
            {!windows.length && <p className="muted">None active.</p>}
            {can(me, "incidents.manage") && (
              <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget, data = Object.fromEntries(new FormData(form));
                run(api("/maintenance", { agent_id: data.agent_id || null, hours: Number(data.hours), reason: data.reason }).then(() => form.reset()), "Maintenance started.");
              }}>
                <select className="input w-auto" name="agent_id" aria-label="What it covers"><option value="">All sites</option>{agents.data?.agents.filter((a) => !a.parent_id).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
                <input className="input w-28" name="hours" type="number" min="1" max="168" defaultValue="2" aria-label="Hours" required />
                <input className="input w-64" name="reason" placeholder="Reason" aria-label="Reason" maxLength={200} required />
                <button className="btn">Start maintenance</button>
              </form>
            )}
          </section>
        </>
      );
    }}</View>
  );
}
