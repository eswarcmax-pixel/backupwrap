/** One address per resource. Ids are BackupWrap's connection row plus the vendor's own id, never a name. */
const part = encodeURIComponent;
const at = (x) => `${part(x.agent_id)}/${part(x.source)}`;

export const componentPath = (c) => `/app/infrastructure/${at(c)}/${part(c.component_id)}`;
export const jobPath = (j) => `/app/jobs/${at(j)}/${part(j.job_id)}`;
export const executionPath = (j, runId) => `/app/job-executions/${at(j)}/${part(j.job_id)}/${part(runId)}`;
export const workloadPath = (id) => `/app/protection/${part(id)}`;
export const pointPath = (assetId, pointId) => `/app/recovery/${part(assetId)}/${part(pointId)}`;
export const serverPath = (id) => `/app/servers/${part(id)}`;
