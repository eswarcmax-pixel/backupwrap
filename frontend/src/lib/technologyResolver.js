/** Which technology a reported value names. Only values a backup server states for that purpose (platform,
 * object type, operating system) belong here: a host or job name is never evidence. No imports, so it can be
 * tested with plain Node. */

const technology = (id, label, category, aliases) => ({ id, label, category, aliases });

export const TECHNOLOGIES = [
  technology("windows", "Windows", "os", ["windows", "windows server", "microsoft windows", "microsoft windows server", "windowsphysical"]),
  technology("linux", "Linux", "os", ["linux", "linuxphysical"]),
  technology("rhel", "Red Hat Enterprise Linux", "os", ["rhel", "red hat enterprise linux", "red hat"]),
  technology("ubuntu", "Ubuntu", "os", ["ubuntu"]),
  technology("vmware", "VMware vSphere", "hypervisor", ["vmware", "vsphere", "esxi", "vmware esxi", "vmware vsphere"]),
  technology("hyperv", "Microsoft Hyper-V", "hypervisor", ["hyperv", "hyper-v", "microsoft hyper-v"]),
  technology("nutanix", "Nutanix", "hypervisor", ["nutanix", "ahv", "nutanix ahv"]),
  technology("mssql", "Microsoft SQL Server", "database", ["microsoftsql", "mssql", "sql server", "microsoft sql server"]),
  technology("postgresql", "PostgreSQL", "database", ["postgresql", "postgres"]),
  technology("oracle", "Oracle Database", "database", ["oracle", "oracle database"]),
  technology("saphana", "SAP HANA", "database", ["saphana", "sap hana"]),
  technology("aws", "Amazon Web Services", "cloud", ["aws", "amazon", "amazons3", "amazon s3", "amazonec2"]),
  technology("azure", "Microsoft Azure", "cloud", ["azure", "azurecompute", "azureblob", "azure blob"]),
  technology("gcp", "Google Cloud", "cloud", ["gce", "gcp", "google cloud"]),
  // S3-compatible says nothing about who runs it
  technology("objectstorage", "Object storage", "storage", ["s3compatible", "s3-compatible", "s3 compatible", "object storage"]),
  technology("entraid", "Microsoft Entra ID", "application", ["entraid", "entra id"]),
  technology("fileshare", "File share", "storage", ["unstructureddata", "file share", "nas"]),
];

export const UNKNOWN = technology("unknown", "Unknown technology", "unknown", []);

const BY_ALIAS = new Map(TECHNOLOGIES.flatMap((t) => t.aliases.map((a) => [a, t])));

/** "Windows Server 2025" is Windows, version 2025. Anything not listed is unknown; there is no guessing. */
export function resolveTechnology(value) {
  const text = String(value ?? "").trim().toLowerCase().replace(/\s+/g, " ");
  const exact = BY_ALIAS.get(text);
  if (exact) return { ...exact, version: "" };
  const versioned = /^(.*?)[ -]v?(\d+(?:\.\d+)*(?: ?r\d)?)$/.exec(text);
  const base = versioned && BY_ALIAS.get(versioned[1]);
  return base ? { ...base, version: versioned[2].toUpperCase() } : { ...UNKNOWN, version: "" };
}
