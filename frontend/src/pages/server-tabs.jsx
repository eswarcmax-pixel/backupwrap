/** The tabs of one server's page. Lists come from the same endpoints as their own pages, so the same access rules apply. */
import { Link } from "react-router-dom";
import { useResource } from "../api";
import { ago } from "../components/blocks";
import { Facts, Section, View } from "../components/kit";
import { TechnologyIcon, WithIcon } from "../components/icons";
import { Notice, Pill, when } from "../components/ui";
import { componentPath, jobPath, workloadPath } from "../paths";

const bytes = (n) => (n == null ? "Not read" : `${(n / 1024 ** 4).toFixed(2)} TiB`);

function List({ path, server, pick, head, row, empty }) {
  const resource = useResource(path, 30);
  return (
    <View resource={resource}>{(data) => {
      const rows = pick(data).filter((x) => x.agent_id === server.data_agent_id && x.source === server.vendor);
      if (!rows.length) return <p className="muted text-[13px]">{empty}</p>;
      return (
        <div className="overflow-x-auto">
          <table className="table"><thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map(row)}</tbody></table>
        </div>
      );
    }}</View>
  );
}

export const ServerJobs = ({ server }) => (
  <Section title="Jobs on this server">
    <List path="/jobs" server={server} pick={(d) => d.jobs} head={["Job", "Type", "State", "Last run"]} empty="No jobs have been read from this server."
      row={(j) => <tr key={j.job_id}><td><Link className="link" to={jobPath(j)}>{j.name}</Link></td><td>{j.type || "—"}</td><td><Pill state={j.state} /></td><td title={j.last_run ? when(j.last_run) : undefined}>{ago(j.last_run)}</td></tr>} />
  </Section>
);

export function ServerInfrastructure({ server }) {
  const resource = useResource(`/infrastructure/list?${new URLSearchParams({ agent_id: server.data_agent_id, vendor: server.vendor, sort: "type,name", size: 200 })}`, 30);
  return (
    <Section title="Infrastructure">
      <View resource={resource}>{({ rows, total }) => (!rows.length ? <p className="muted text-[13px]">No components have been read from this server.</p> : (
        <div className="overflow-x-auto">
          <table className="table"><thead><tr>{["Component", "Type", "Status"].map((h) => <th key={h}>{h}</th>)}</tr></thead>
            <tbody>{rows.map((c) => <tr key={c.component_id}><td><Link className="link" to={componentPath(c)}>{c.name}</Link></td><td>{c.meta?.vendorType || c.type}</td><td><Pill state={c.status} /></td></tr>)}</tbody></table>
          {total > rows.length && <p className="muted text-xs">{rows.length} of {total.toLocaleString()}. <Link className="link" to="/app/infrastructure">Open Backup Infrastructure</Link> to see the rest.</p>}
        </div>
      ))}</View>
    </Section>
  );
}

export const ServerStorage = ({ server }) => (
  <Section title="Storage">
    <List path="/storage" server={server} pick={(d) => d.resources} head={["Resource", "Capacity", "Used", "Free"]} empty="No storage capacity has been read from this server."
      row={(c) => <tr key={c.component_id}><td><Link className="link" to={componentPath(c)}>{c.name}</Link></td><td>{bytes(c.total_bytes)}</td><td>{bytes(c.used_bytes)}</td><td>{bytes(c.free_bytes)}</td></tr>} />
  </Section>
);

export const ServerWorkloads = ({ server }) => (
  <Section title="Protected workloads">
    <List path="/protection" server={server} pick={(d) => d.assets} head={["Workload", "Type", "State", "Jobs"]} empty="No workloads have been read from this server."
      row={(a) => <tr key={a.id}><td><Link className="link" to={workloadPath(a.id)}>{a.name}</Link></td><td><WithIcon icon={<TechnologyIcon value={a.platform} />}>{a.kind}</WithIcon></td><td><Pill state={a.state} /></td><td className="muted">{a.jobs.join(", ") || "None"}</td></tr>} />
  </Section>
);

const CERTIFICATE = { valid: ["success", "Valid"], expiring: ["warning", "Expires soon"], expired: ["failed", "Expired"],
  not_verified: ["failed", "Not checked"], unknown: ["unknown", "Not seen yet"] };

export const CertificatePill = ({ certificate }) => <Pill state={CERTIFICATE[certificate?.status]?.[0]} label={CERTIFICATE[certificate?.status]?.[1]} />;

export function ServerSecurity({ server: c }) {
  const cert = c.certificate ?? {};
  return (
    <>
      <Section title="Server certificate">
        {cert.status === "not_verified" && <Notice tone="warning">Certificate checking is off for this connection. Use this only in a test laboratory.</Notice>}
        <Facts items={[["Status", <CertificatePill certificate={cert} />], ["Issued to", cert.subject], ["Issued by", cert.issuer],
          ["Valid until", cert.expires && `${when(cert.expires)} (${cert.days_left} days)`]]} />
      </Section>
      <Section title="Access">
        <Facts items={[["Operating mode", c.access_mode === "operations" ? "Operations enabled" : "Read only: only reading and signing in are sent"],
          ["Credential", c.direct ? (c.credential === "present" ? "Stored encrypted. It is never shown again." : "Not stored") : "Held by the remote collector, not by BackupWrap"],
          ["Certificate check", c.verify_tls ? "On" : "OFF"]]} />
      </Section>
    </>
  );
}

export function ServerAudit({ server }) {
  const resource = useResource(`/audit?${new URLSearchParams({ resource: server.id, name: server.name })}`, 30);
  return (
    <Section title="Audit history">
      <View resource={resource}>{({ events }) => (events.length ? (
        <div className="overflow-x-auto">
          <table className="table"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Outcome</th><th>Detail</th></tr></thead>
            <tbody>{events.map((e, i) => <tr key={i}><td className="whitespace-nowrap">{when(e.at)}</td><td>{e.actor}</td><td>{e.action}</td><td>{e.outcome}</td><td className="muted break-words">{e.detail}</td></tr>)}</tbody></table>
        </div>
      ) : <p className="muted text-[13px]">Nothing has been recorded for this server.</p>)}</View>
    </Section>
  );
}
