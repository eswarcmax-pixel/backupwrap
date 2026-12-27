import { Link } from "react-router-dom";
import { useResource } from "../api";
import { ago, Panel, PRODUCTS } from "../components/blocks";
import { Heading, View } from "../components/kit";
import { useSite } from "../components/shell";
import { Pill, when } from "../components/ui";

const NAMES = { jobs: "Job list", history: "Run history", logs: "Logs", start: "Start", stop: "Stop", retry: "Retry", enable: "Enable", disable: "Disable",
  suspend: "Suspend", resume: "Resume", infrastructure: "Infrastructure", capacity: "Capacity" };
const SUPPORT = { available: ["success", "Supported"], unverified: ["warning", "Unverified"], unavailable: ["disabled", "Not available"] };

/** The backup servers behind the agents, and what each one lets BackupWrap do. */
export default function Servers() {
  const resource = useResource("/infrastructure", 30);
  const { site } = useSite();
  return (
    <View resource={resource}>{({ servers }) => {
      const shown = servers.filter((s) => !site || s.site === site);
      return (
        <>
          <Heading title="Connected Servers" note="Backup servers read by your site agents, and what each connection supports." />
          {shown.map((s) => (
            <Panel key={s.agent_id + s.source} title={`${PRODUCTS[s.source].label} · ${s.agent}`} hint={`${s.site || "No site"}${s.api_version ? ` · API ${s.api_version}` : ""}`}
              aside={<Pill state={!s.ok ? "offline" : s.stale ? "stale" : "online"} label={!s.ok ? "Cannot be read" : s.stale ? "Stale" : "Connected"} />} flush>
              <p className="border-b border-line px-4 py-2 text-[13px]" title={when(s.last_success)}>
                Last successful read: {ago(s.last_success)}{s.error && <span className="text-bad"> · {s.error}</span>}
              </p>
              <table className="table">
                <thead><tr><th className="w-48">Capability</th><th className="w-36">Support</th><th>Restriction</th></tr></thead>
                <tbody>
                  {Object.entries(s.capabilities ?? {}).map(([key, c]) => (
                    <tr key={key}><td>{NAMES[key] ?? key}</td><td><Pill state={SUPPORT[c.status]?.[0]} label={SUPPORT[c.status]?.[1]} /></td><td className="muted">{c.reason}</td></tr>
                  ))}
                  {!Object.keys(s.capabilities ?? {}).length && <tr><td colSpan={3} className="muted !py-6 text-center">The agent has not reported capabilities. Update it.</td></tr>}
                </tbody>
              </table>
            </Panel>
          ))}
          {!shown.length && <p className="muted">No backup server is connected. <Link className="link" to="/app/agents">Add a site agent.</Link></p>}
        </>
      );
    }}</View>
  );
}
