/** A page for each resource. The content is the same component the lists use, rendered in page mode. */
import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { useResource } from "../api";
import { BackButton, PageMode, Facts, Section, View } from "../components/kit";
import { can } from "../components/shell";
import { Notice, Pill, when } from "../components/ui";
import { componentPath, jobPath, pointPath, workloadPath } from "../paths";
import { PAGES, term } from "../terms";
import { ComponentDrawer } from "./infrastructure";
import { JobDrawer, LogLines, useJobActions } from "./jobs";
import { Workload } from "./protection";
import { Details } from "./servers";
import { Link } from "react-router-dom";

function Page({ back, to, children }) {
  return <PageMode.Provider value={{ back, to }}>{children}</PageMode.Provider>;
}

import { RecoveryActions } from "./recovery_center";
import { FileRestore } from "./files";
export function ComponentPage() {
  const { agent_id, source, component_id } = useParams();
  const navigate = useNavigate();
  return (
    <Page back={PAGES.infrastructure} to="/app/infrastructure">
      <ComponentDrawer key={component_id} component={{ agent_id, source, component_id }} onClose={() => navigate("/app/infrastructure")} onOpen={(c) => navigate(componentPath(c))} />
    </Page>
  );
}

export function JobPage() {
  const { agent_id, source, job_id } = useParams();
  const navigate = useNavigate();
  const me = useOutletContext();
  const { act } = useJobActions();
  return (
    <Page back={PAGES.jobs} to="/app/jobs">
      <JobDrawer key={job_id} job={{ agent_id, source, job_id }} admin={me.org.can.some((p) => p.startsWith("jobs.") && p !== "jobs.view")}
        onClose={() => navigate("/app/jobs")} onAct={act} />
    </Page>
  );
}

/** One run of a job, kept apart from the job's definition. */
export function ExecutionPage() {
  const { agent_id, source, job_id, run_id } = useParams();
  const resource = useResource(`/jobs/detail?${new URLSearchParams({ agent_id, source, job_id, run_id })}`, 5);
  return (
    <View resource={resource}>{({ job, runs, operations }) => {
      const run = runs.find((r) => r.run_id === run_id);
      if (!run) return <Notice tone="warning">No record of this run is kept for <Link className="link" to={jobPath(job)}>{job.name}</Link>.</Notice>;
      const seconds = run.started && run.ended ? Math.round((new Date(run.ended) - new Date(run.started)) / 1000) : null;
      const mine = operations.filter((o) => o.run_id === run_id);
      return (
        <article className="space-y-4">
          <BackButton to={jobPath(job)} label={job.name} />
          <nav aria-label="Breadcrumb" className="muted text-xs"><Link className="link" to="/app/jobs">{PAGES.jobs}</Link> / <Link className="link" to={jobPath(job)}>{job.name}</Link> / run</nav>
          <header><h1 className="text-lg font-semibold">{job.name}: run of {when(run.started)}</h1><div className="mt-1"><Pill state={run.state} /></div></header>
          <section className="panel space-y-5 p-5">
            <Section title="Execution">
              <Facts items={[["Execution id", <code className="text-xs">{run.run_id}</code>], ["Parent job", <Link className="link" to={jobPath(job)}>{job.name}</Link>],
                [term("vendor_status", source), run.raw_status], ["Progress", run.progress != null && `${run.progress}%`], ["Started", when(run.started)],
                ["Ended", run.ended && when(run.ended)], ["Duration", seconds != null && `${seconds} seconds`], [term("vendor_message", source), run.message]]} />
            </Section>
            <Section title="Tasks">
              {run.items.length ? (
                <table className="table"><thead><tr><th>Object</th><th>Result</th><th>State</th><th>{term("vendor_message", source)}</th></tr></thead>
                  <tbody>{run.items.map((o, i) => <tr key={i}><td className="font-medium">{o.name}</td><td>{o.result}</td><td>{o.state}</td><td className="break-words">{o.message}</td></tr>)}</tbody></table>
              ) : <p className="muted text-[13px]">No task results have been read for this run.</p>}
            </Section>
            <Section title="Logs">{run.logs.length ? <LogLines logs={run.logs} /> : <p className="muted text-[13px]">No log has been read for this run.</p>}</Section>
            {mine.length > 0 && <Section title="Requested from BackupWrap">{mine.map((o) => <p key={o.id} className="text-[13px]">{o.action} by {o.requested_by}: {o.status}</p>)}</Section>}
          </section>
        </article>
      );
    }}</View>
  );
}

export function WorkloadPage() {
  const { asset_id } = useParams();
  const navigate = useNavigate();
  const resource = useResource("/protection", 30);
  return (
    <View resource={resource}>{(data) => (
      <Page back={PAGES.workloads} to="/app/protection">
        <Workload key={asset_id} id={asset_id} data={data} reload={resource.reload} onClose={() => navigate("/app/protection")} />
      </Page>
    )}</View>
  );
}

export function RestorePointPage() {
  const { asset_id, point_id } = useParams();
  const resource = useResource(`/protection/assets/${asset_id}`, 30);
  return (
    <View resource={resource}>{({ asset, points, jobs, infrastructure }) => {
      const point = points.find((p) => p.point_id === point_id);
      if (!point) return <Notice tone="warning">The backup server no longer reports this restore point. <Link className="link" to={workloadPath(asset_id)}>{asset.name}</Link></Notice>;
      const job = jobs.find((j) => j.job_id === point.job_id);
      const repository = infrastructure.find((c) => c.component_id.split(":")[1] === point.repository_id);
      const older = points.filter((p) => p.backup_id === point.backup_id && p.point_id !== point_id).slice(0, 20);
      return (
        <article className="space-y-4">
          <BackButton to={workloadPath(asset_id)} label={asset.name} />
          <nav aria-label="Breadcrumb" className="muted text-xs"><Link className="link" to="/app/recovery">{PAGES.restore_points}</Link> / <Link className="link" to={workloadPath(asset_id)}>{asset.name}</Link> / {when(point.created)}</nav>
          <header><h1 className="text-lg font-semibold">{term("restore_point", asset.source)} of {asset.name}</h1><p className="muted text-xs">{when(point.created)}</p></header>
          <section className="panel space-y-5 p-5">
            <RecoveryActions asset={asset} point={point} />
            <FileRestore asset={asset} point={point} />
            <Section title="Restore point">
              <Facts items={[["Workload", <Link className="link" to={workloadPath(asset_id)}>{asset.name}</Link>], ["Created", when(point.created)], ["Type", point.type || "Not reported"],
                ["Backup", point.backup_name], ["Job", job ? <Link className="link" to={jobPath({ ...asset, job_id: job.job_id })}>{job.name}</Link> : "Not reported"],
                ["Repository", repository ? <Link className="link" to={componentPath({ ...asset, component_id: repository.component_id })}>{repository.name}</Link> : point.repository_name],
                ["Malware status", point.malware || "Not reported"], ["Vendor allows", point.operations?.join(", ")], ["Vendor id", <code className="text-xs">{point.point_id}</code>],
                ["Retention and immutability", "Not reported by the calls used here"]]} />
            </Section>
            <Section title="Others in the same backup">
              {older.map((p) => <p key={p.point_id} className="text-[13px]"><Link className="link" to={pointPath(asset_id, p.point_id)}>{when(p.created)}</Link> <span className="muted">{p.type}</span></p>)}
              {!older.length && <p className="muted text-[13px]">None.</p>}
            </Section>
          </section>
        </article>
      );
    }}</View>
  );
}

export function ServerPage() {
  const { connection_id } = useParams();
  const navigate = useNavigate();
  const me = useOutletContext();
  const resource = useResource("/connections", 10);
  return (
    <View resource={resource}>{(data) => (
      <Page back={PAGES.servers} to="/app/servers">
        <Details key={connection_id} id={connection_id} data={data} admin={can(me, "connections.manage")} onClose={() => navigate("/app/servers")} onChanged={resource.reload} />
      </Page>
    )}</View>
  );
}
