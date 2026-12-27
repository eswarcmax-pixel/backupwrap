import { useResource } from "../api";
import { Heading, Section, View } from "../components/kit";
import { Pill, when } from "../components/ui";
import { PAGES } from "../terms";

const STATE = { ok: ["success", "Working"], attention: ["warning", "Attention"], failed: ["failed", "Failed"], unknown: ["unknown", "Unknown"] };

export default function SystemHealth() {
  const resource = useResource("/system", 20);
  return (
    <View resource={resource}>{({ checks, servers }) => (
      <div className="space-y-4">
        <Heading title={PAGES.system} note="Whether BackupWrap itself is working. This is not the health of your backups." />
        <div className="panel overflow-x-auto"><table className="table"><tbody>{checks.map((c) => (
          <tr key={c.name}><td className="font-medium">{c.name}</td><td><Pill state={STATE[c.state][0]} label={STATE[c.state][1]} /></td><td className="muted">{c.detail}</td></tr>
        ))}</tbody></table></div>
        <Section title="Collection by source">
          <div className="panel overflow-x-auto"><table className="table"><thead><tr>{["Server", "Source", "Last successful read", "Certificate", "Error"].map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{servers.map((s) => (
            <tr key={s.server + s.source}><td>{s.server}</td><td>{s.source === "veeam" ? "Veeam" : "Commvault"}</td><td className="muted whitespace-nowrap">{s.last_success ? when(s.last_success) : "Never"}{s.stale && " (stale)"}</td>
              <td>{s.certificate.days_left == null ? "Unknown" : `${s.certificate.days_left} days left`}</td><td className="muted">{s.ok ? "" : s.error}</td></tr>
          ))}</tbody></table></div>
        </Section>
      </div>
    )}</View>
  );
}
