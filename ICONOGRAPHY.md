# Iconography

Icons come from [Lucide](https://lucide.dev) (already a dependency, ISC licence). Colour is never the only
signal: every status has a word beside it, and technology icons are decoration next to the name.

| Use | Where defined |
|---|---|
| Status (successful, warning, failed, running, queued, paused, disabled, offline, unknown, stale) | `STATUS` in `frontend/src/components/ui.jsx` |
| Technology (operating system, hypervisor, database, cloud, storage) | `lib/technologyResolver.js`, `lib/iconRegistry.js` |
| Infrastructure resource types | `RESOURCE_ICONS` in `lib/iconRegistry.js` |
| Components | `TechnologyIcon`, `ResourceIcon` in `components/icons.jsx` |

Sizes: 12 px inside status pills, 16 px in tables and headers. Icons take the theme's muted text colour, so
dark and light need no filters.

## Applied so far

Workload type and platform, infrastructure type column and detail header, and the status icons everywhere.
**Not yet:** official logos, onboarding, search results, topology and the remaining screens.
