# BackupWrap Obsidian

Tokens live in `frontend/src/index.css`. Screens use semantic names only (`surface`, `ink`, `line`,
`accent`, `ok`, `bad` …), never raw colours. **Obsidian** is the dark theme, **Platinum** the light one;
"Match system" follows the computer.

## Colour changes from the brief, for WCAG AA

| Token | Brief | Used | Why |
|---|---|---|---|
| Muted text, dark | `#748492` | `#8e9dab` | 3.6–4.4:1 on the surfaces |
| Muted text, light | `#647586` | `#5a6b7b` | 4.2–4.4:1 on tinted surfaces |
| Accent as text, light | `#0d9488` | `#0f766e` | 3.3–3.7:1 |

Primary buttons: dark text on teal (dark theme), white on dark teal (light theme).

## Rules

- Type: IBM Plex Sans; Plex Mono for ids, times, logs and figures. Page title 24px, table text 13px.
- Spacing on a 4px grid. Radius: controls 6px, panels 10px, dialogs 12px. Borders, not shadows;
  shadows only on floating layers.
- A status is always colour, icon and word (`STATUS` in `components/ui.jsx`).
- Motion 150ms, off under reduced motion.
- Show "—", "Not reported" or "Stale" for missing data; never a zero or a healthy state.

## Components

| Component | File |
|---|---|
| Shell, navigation, site switcher, notifications | `components/shell.jsx` |
| Command palette (Ctrl/Cmd+K) | `components/palette.jsx` |
| Data table, column menu, CSV export | `components/grid.jsx` |
| Heading, Figures, filters, Tabs, Drawer, Facts, Timeline, saved views, error boundary | `components/kit.jsx` |
| Status pill, notice, skeleton, toast, confirm dialog, form | `components/ui.jsx` |
| Panel, simple table | `components/blocks.jsx` |

Keys: Ctrl+K search, Ctrl+B sidebar, `/` focus search, arrows and Enter in tables, Shift-click a heading
to sort by several columns.
