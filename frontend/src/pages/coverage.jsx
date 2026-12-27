import { useState } from "react";
import { Link } from "react-router-dom";
import { useResource } from "../api";
import { PRODUCTS } from "../components/blocks";
import { Heading, SearchBox, Select, unique, View } from "../components/kit";
import { Notice } from "../components/ui";
import { serverPath } from "../paths";
import { PAGES } from "../terms";

const count = (list, classification) => list.filter((f) => f.classification === classification).length;
const sum = (list, key) => list.reduce((total, f) => total + f[key], 0);
const reads = (list) => list.reduce((total, f) => total + f.implemented.filter((o) => o.startsWith("GET ")).length, 0);
const CLASSES = ["Partially supported", "Monitoring only", "Unverified", "Native console required"];

export default function Coverage() {
  const resource = useResource("/coverage");
  const [filters, setFilters] = useState({ q: "", vendor: "", classification: "", domain: "" });
  const set = (key) => (value) => setFilters((f) => ({ ...f, [key]: value }));
  return (
    <View resource={resource}>{({ features, connections }) => {
      const shown = features.filter((f) => (!filters.vendor || f.vendor === filters.vendor) && (!filters.classification || f.classification === filters.classification) && (!filters.domain || f.domain === filters.domain)
        && `${f.id} ${f.domain} ${f.name}`.toLowerCase().includes(filters.q.toLowerCase()));
      return (
        <div className="space-y-4">
          <Heading title={PAGES.coverage} note="What BackupWrap can do against each vendor's documented features. Counted from the audited inventory." />
          <Notice tone="warning">No feature has been validated against a real Veeam or Commvault server. "Built" means written and, where run at all, run against the simulators.</Notice>
          <section className="panel overflow-x-auto">
            <table className="table">
              <thead><tr><th>Connected server</th><th>Vendor</th><th>Features listed</th>{CLASSES.map((c) => <th key={c}>{c}</th>)}<th>API operations built</th><th>Of which reads (GET)</th><th>Other requests</th><th>Real-server validated</th></tr></thead>
              <tbody>
                {connections.map((c) => {
                  const mine = features.filter((f) => f.vendor === c.vendor);
                  return (
                    <tr key={c.id}>
                      <td><Link className="link" to={serverPath(c.id)}>{c.name}</Link>{c.simulator && <span className="muted text-xs"> (simulator)</span>}</td>
                      <td>{PRODUCTS[c.vendor].label}</td><td>{mine.length}</td>{CLASSES.map((name) => <td key={name}>{count(mine, name)}</td>)}
                      <td>{sum(mine, "built")} of {sum(mine, "documented")}</td><td>{reads(mine)}</td><td>{sum(mine, "built") - reads(mine)}</td><td>0</td>
                    </tr>
                  );
                })}
                {!connections.length && <tr><td colSpan={11} className="muted !py-6 text-center">No server is connected.</td></tr>}
              </tbody>
            </table>
          </section>
          <section className="panel overflow-x-auto">
            <table className="table">
              <thead><tr><th>Commvault area</th><th>Listed operations</th><th>Built</th><th>Reads built</th><th>Other requests built</th><th>Features needing the native console or unverified</th><th>Real-server validated</th></tr></thead>
              <tbody>
                {unique(features.filter((f) => f.vendor === "commvault"), (f) => f.domain).map(([domain]) => {
                  const mine = features.filter((f) => f.vendor === "commvault" && f.domain === domain);
                  return (
                    <tr key={domain}>
                      <td><button className="link" onClick={() => setFilters({ q: "", classification: "", vendor: "commvault", domain })}>{domain}</button></td>
                      <td>{sum(mine, "documented")}</td><td>{sum(mine, "built")}</td><td>{reads(mine)}</td><td>{sum(mine, "built") - reads(mine)}</td>
                      <td>{count(mine, "Native console required") + count(mine, "Unverified")}</td><td>0</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="muted border-t border-line p-3 text-xs">The Commvault operation list is incomplete, so these are not a share of everything Commvault can do.</p>
          </section>
          <section className="panel overflow-hidden">
            <div className="flex flex-wrap gap-2 border-b border-line p-3">
              <SearchBox label="Search feature, area or id" value={filters.q} onChange={set("q")} />
              <Select label="Area" value={filters.domain} onChange={set("domain")} options={unique(features, (f) => f.domain)} />
              <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={Object.entries(PRODUCTS).map(([k, p]) => [k, p.label])} />
              <Select label="Support" value={filters.classification} onChange={set("classification")} options={unique(features, (f) => f.classification)} />
            </div>
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th>Id</th><th>Area</th><th>Feature</th><th>Vendor</th><th>Support</th><th>Built</th></tr></thead>
                <tbody>
                  {shown.map((f) => (
                    <tr key={f.id}>
                      <td><code className="text-xs">{f.id}</code></td><td>{f.domain}</td>
                      <td><details><summary className="cursor-pointer font-medium">{f.name}</summary>
                        <p className="muted mt-1 text-xs">{f.fallback}</p>
                        {f.operations.length > 0 && <ul className="mt-1 font-mono text-xs">{f.operations.map((o) => <li key={o}>{f.implemented.includes(o) ? "built  " : "       "}{o}</li>)}</ul>}
                      </details></td>
                      <td>{PRODUCTS[f.vendor].label}</td><td>{f.classification}</td><td className="tabular-nums">{f.built} of {f.documented}</td>
                    </tr>
                  ))}
                  {!shown.length && <tr><td colSpan={6} className="muted !py-6 text-center">No feature matches.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      );
    }}</View>
  );
}
