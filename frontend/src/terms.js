/** Every vendor-facing word comes from the registry, which the server reads too. See TERMINOLOGY.md. */
import registry from "../../backend/app/terminology.json";

export const PAGES = registry.pages;

/** The vendor's own word, else the unified one. Unknown keys are shown as they are. */
export function term(key, vendor) {
  const entry = registry.entities[key];
  return entry ? entry[vendor] || entry.unified || entry.commvault || entry.veeam : key;
}

/** Explanation for a tooltip. */
export const tip = (key) => registry.entities[key]?.description;

export const componentKey = (type) => registry.components[type];
export const componentName = (type, vendor) => (registry.components[type] ? term(registry.components[type], vendor) : type);

export const actionLabel = (action, vendor) => registry.actions[action]?.[vendor]?.label ?? registry.actions[action]?.unified ?? action;
export const actionRisk = (action) => registry.actions[action]?.risk ?? "";
export const actionEffect = (action, vendor) => registry.actions[action]?.[vendor]?.effect ?? "";
export const isDestructive = (action, vendor) => !!registry.actions[action]?.[vendor]?.destructive;

const PRODUCT = { veeam: "Veeam", commvault: "Commvault" };

/** For one button covering jobs of several vendors: every label, and what each does. */
export function actionFor(action, vendors) {
  const found = [...new Set(vendors)];
  return {
    label: found.map((v) => actionLabel(action, v)).join(" / "),
    effect: found.map((v) => (found.length > 1 ? `${PRODUCT[v]}: ${actionEffect(action, v)}` : actionEffect(action, v))).join(" "),
    danger: found.some((v) => isDestructive(action, v)),
  };
}
