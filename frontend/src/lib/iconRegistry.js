/** Every icon that stands for a technology or a kind of resource. No vendor logos are bundled yet
 * (BRAND-ASSET-MANIFEST.md), so each is a neutral symbol from Lucide beside the technology's name. */
import { AppWindow, Archive, Boxes, CircleHelp, Cloud, Database, FolderTree, HardDrive, Laptop, Layers, Monitor, Network, Server, ShieldCheck, Terminal, Waypoints } from "lucide-react";

export const CATEGORY_ICONS = { os: Terminal, hypervisor: Layers, database: Database, cloud: Cloud, storage: HardDrive, application: AppWindow, unknown: CircleHelp };
export const TECHNOLOGY_ICONS = { windows: AppWindow, fileshare: FolderTree, objectstorage: Boxes };

/** Infrastructure component types, as the collectors report them. */
export const RESOURCE_ICONS = {
  server: Server, client: Laptop, proxy: Waypoints, repository: HardDrive, scaleout: Boxes, protectiongroup: ShieldCheck,
  mediaagent: Network, storagepool: Archive, vm: Monitor,
};
export const UNKNOWN_ICON = CircleHelp;
