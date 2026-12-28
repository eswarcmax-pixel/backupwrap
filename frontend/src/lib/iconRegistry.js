/** Every icon that stands for a technology or a kind of resource. No vendor logos are bundled yet
 * (BRAND-ASSET-MANIFEST.md), so each is a neutral symbol from Lucide beside the technology's name. */
import { AppWindow, Archive, BadgeCheck, Boxes, CircleHelp, Cloud, Copy, Database, FolderSymlink, FolderTree, Gauge, HardDrive, Laptop, Layers, Monitor, Network, Server, ShieldAlert, ShieldCheck, Terminal, Waypoints, Building2, Clock, KeyRound, User, Users, Workflow } from "lucide-react";

export const CATEGORY_ICONS = { os: Terminal, hypervisor: Layers, database: Database, cloud: Cloud, storage: HardDrive, application: AppWindow, unknown: CircleHelp };
export const TECHNOLOGY_ICONS = { windows: AppWindow, fileshare: FolderTree, objectstorage: Boxes };

/** Infrastructure component types, as the collectors report them. */
export const RESOURCE_ICONS = {
  server: Server, client: Laptop, proxy: Waypoints, repository: HardDrive, scaleout: Boxes, protectiongroup: ShieldCheck,
  mountserver: FolderSymlink, wanaccelerator: Gauge, replica: Copy, license: BadgeCheck, malwareevent: ShieldAlert,
  mediaagent: Network, storagepool: Archive, tapedrive: HardDrive, vm: Monitor,
  cvuser: User, cvusergroup: Users, cvrole: KeyRound, organization: Building2, cvworkflow: Workflow,
  keyprovider: KeyRound, cvlicense: BadgeCheck, replicationgroup: Copy, failovergroup: Copy, recoverygroup: Boxes,
  recoverytarget: Server, drdestination: Archive, operationwindow: Clock,
};
export const UNKNOWN_ICON = CircleHelp;
