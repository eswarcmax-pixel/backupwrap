import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { pointPath, workloadPath } from "../paths";
import { useResource } from "../api";
import { ago, PRODUCTS } from "../components/blocks";
import { ColumnMenu, ExportButton, Grid, useGridSettings } from "../components/grid";
import { Heading, SearchBox, Select, unique, View } from "../components/kit";
import { Notice, when } from "../components/ui";
import { PAGES } from "../terms";

const COLUMNS = [
  { key: "workload", label: "Workload", width: 180, fixed: true, value: (p) => p.workload, render: (p) => <Link className="link" to={workloadPath(p.asset_id)}>{p.workload}</Link>, text: (p) => p.workload },
  { key: "created", label: "Created", width: 190, value: (p) => p.created, render: (p) => <span title={ago(p.created)}>{when(p.created)}</span> },
  { key: "type", label: "Type", width: 110, value: (p) => p.type, render: (p) => p.type || "—" },
  { key: "vendor", label: "Vendor", width: 100, value: (p) => PRODUCTS[p.source].label, render: (p) => PRODUCTS[p.source].label },
  { key: "server", label: "Backup server", width: 140, value: (p) => p.agent, render: (p) => p.agent },
  { key: "repository", label: "Repository", width: 180, value: (p) => p.repository_name, render: (p) => p.repository_name || "—" },
  { key: "backup", label: "Backup", width: 170, value: (p) => p.backup_name, render: (p) => p.backup_name || "—" },
  { key: "malware", label: "Malware status", width: 130, value: (p) => p.malware, render: (p) => p.malware || "Not reported" },
  { key: "operations", label: "Vendor allows", width: 240, value: (p) => p.operations.join(", "), render: (p) => <span title={p.operations.join(", ")}>{p.operations.join(", ") || "Not reported"}</span> },
];

export default function RecoveryPoints() {
  const navigate = useNavigate();
  const resource = useResource("/recovery-points", 60);
  const [filters, setFilters] = useState({ q: "", vendor: "", repository: "", type: "", malware: "" });
  const [settings, setSettings, defaults] = useGridSettings("points", { key: "created", direction: -1 }, ["server", "operations"]);
  const set = (key) => (value) => setFilters((f) => ({ ...f, [key]: value }));
  return (
    <View resource={resource}>{({ points, limit }) => {
      const rows = points.filter((p) =>
        (!filters.q || `${p.workload} ${p.backup_name}`.toLowerCase().includes(filters.q.toLowerCase())) &&
        (!filters.vendor || PRODUCTS[p.source].label === filters.vendor) && (!filters.repository || p.repository_name === filters.repository) &&
        (!filters.type || p.type === filters.type) && (!filters.malware || p.malware === filters.malware));
      return (
        <>
          <Heading title={PAGES.restore_points} note="Points your backup servers report, newest first. Read only.">
            <ExportButton name="recovery-points" columns={COLUMNS} rows={rows} />
            <ColumnMenu columns={COLUMNS} settings={settings} onChange={setSettings} defaults={defaults} />
          </Heading>
          <Notice tone="info">Veeam only: Commvault restore points are not collected yet. Restores are started in your backup product.{points.length >= limit && ` Showing the newest ${limit}.`}</Notice>
          <div className="panel">
            <div className="flex flex-wrap gap-2 border-b border-line p-3">
              <SearchBox value={filters.q} onChange={set("q")} label="Search workload or backup" />
              <Select label="Vendor" value={filters.vendor} onChange={set("vendor")} options={unique(points, (p) => PRODUCTS[p.source].label)} />
              <Select label="Repository" value={filters.repository} onChange={set("repository")} options={unique(points, (p) => p.repository_name)} />
              <Select label="Type" value={filters.type} onChange={set("type")} options={unique(points, (p) => p.type)} />
              <Select label="Malware" value={filters.malware} onChange={set("malware")} options={unique(points, (p) => p.malware)} />
            </div>
            <Grid columns={COLUMNS} rows={rows} rowKey={(p) => p.asset_id + p.point_id} onOpen={(p) => navigate(pointPath(p.asset_id, p.point_id))} settings={settings} onSettings={setSettings} empty="No restore point matches." />
          </div>
        </>
      );
    }}</View>
  );
}
