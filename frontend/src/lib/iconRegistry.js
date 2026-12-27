/** Every icon that stands for a technology or a kind of resource. No vendor logos are bundled yet
 * (BRAND-ASSET-MANIFEST.md), so each is a neutral symbol from Lucide beside the technology's name. */
import { AppWindow, Archive, BadgeCheck, Boxes, CircleHelp, Cloud, Copy, Database, FolderSymlink, FolderTree, Gauge, HardDrive, Laptop, Layers, Monitor, Network, Server, ShieldAlert, ShieldCheck, Terminal, Waypoints } from "lucide-react";

export const CATEGORY_ICONS = { os: Terminal, hypervisor: Layers, database: Database, cloud: Cloud, storage: HardDrive, application: AppWindow, unknown: CircleHelp };
export const TECHNOLOGY_ICONS = { windows: AppWindow, fileshare: FolderTree, objectstorage: Boxes };

/** Infrastructure component types, as the collectors report them. */
export const RESOURCE_ICONS = {
  server: Server, client: Laptop, proxy: Waypoints, repository: HardDrive, scaleout: Boxes, protectiongroup: ShieldCheck,
  mountserver: FolderSymlink, wanaccelerator: Gauge, replica: Copy, license: BadgeCheck, malwareevent: ShieldAlert,
  mediaagent: Network, storagepool: Archive, tapedrive: HardDrive, vm: Monitor,
};
export const UNKNOWN_ICON = CircleHelp;
