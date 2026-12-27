import { CATEGORY_ICONS, RESOURCE_ICONS, TECHNOLOGY_ICONS, UNKNOWN_ICON } from "../lib/iconRegistry";
import { resolveTechnology } from "../lib/technologyResolver";

/** Icon for a reported technology. It is decoration: the text beside it carries the meaning. */
export function TechnologyIcon({ value, className = "size-4" }) {
  if (!value) return <span className={`shrink-0 ${className}`} aria-hidden="true" />; // nothing reported: keep the column aligned
  const t = resolveTechnology(value);
  const Icon = TECHNOLOGY_ICONS[t.id] ?? CATEGORY_ICONS[t.category];
  return <Icon className={`shrink-0 text-ink-3 ${className}`} aria-hidden="true" />;
}

export function ResourceIcon({ type, className = "size-4" }) {
  const Icon = (Object.hasOwn(RESOURCE_ICONS, type) && RESOURCE_ICONS[type]) || UNKNOWN_ICON;
  return <Icon className={`shrink-0 text-ink-3 ${className}`} aria-hidden="true" />;
}

export const WithIcon = ({ icon, children }) => <span className="inline-flex items-center gap-2">{icon}{children}</span>;
