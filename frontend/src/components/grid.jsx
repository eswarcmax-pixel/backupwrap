import { ChevronDown, ChevronsUpDown, ChevronUp, Columns3 } from "lucide-react";
import { useEffect, useState } from "react";

const PAGE = 25;

/** Table settings kept in the browser: sort, column widths and hidden columns. */
export function useGridSettings(name, sort, hidden = []) {
  const [settings, setSettings] = useState(() => {
    try {
      return { sort, widths: {}, hidden, ...JSON.parse(localStorage.getItem(`grid:${name}`)) };
    } catch {
      return { sort, widths: {}, hidden };
    }
  });
  useEffect(() => localStorage.setItem(`grid:${name}`, JSON.stringify(settings)), [name, settings]);
  return [settings, setSettings, { sort, widths: {}, hidden }];
}

export function ColumnMenu({ columns, settings, onChange, defaults }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative" onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <button className="btn btn-sm h-9" aria-expanded={open} onClick={() => setOpen(!open)}><Columns3 className="size-4" />Columns</button>
      {open && (
        <>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close column list" onClick={() => setOpen(false)} />
          <div className="card absolute right-0 z-30 mt-1 w-52 p-2 shadow-xl">
            {columns.filter((c) => !c.fixed).map((c) => (
              <label key={c.key} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800">
                <input type="checkbox" className="accent-indigo-600" checked={!settings.hidden.includes(c.key)}
                  onChange={(e) => onChange({ ...settings, hidden: e.target.checked ? settings.hidden.filter((k) => k !== c.key) : [...settings.hidden, c.key] })} />
                {c.label}
              </label>
            ))}
            <button className="btn btn-sm mt-2 w-full" onClick={() => onChange(defaults)}>Reset columns</button>
          </div>
        </>
      )}
    </div>
  );
}

/**
 * columns: {key, label, width, render(row), value(row) for sorting, fixed}.
 * Pass `selected` (a Set) and `onSelect` to get checkboxes.
 */
export function Grid({ columns, rows, rowKey, settings, onSettings, onOpen, selected, onSelect, actions, empty }) {
  const [page, setPage] = useState(0);
  const shown = columns.filter((c) => !settings.hidden.includes(c.key));
  const by = columns.find((c) => c.key === settings.sort?.key && c.value);
  const sorted = !by ? rows : [...rows].sort((a, b) => {
    const x = by.value(a) ?? "", y = by.value(b) ?? "";
    return settings.sort.direction * (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y)));
  });
  const pages = Math.max(1, Math.ceil(sorted.length / PAGE));
  const current = Math.min(page, pages - 1);
  const visible = sorted.slice(current * PAGE, (current + 1) * PAGE);
  const width = (c) => settings.widths[c.key] ?? c.width;
  const allOn = visible.length > 0 && visible.every((r) => selected?.has(rowKey(r)));

  function resize(column, start, from) {
    const move = (e) => onSettings((s) => ({ ...s, widths: { ...s.widths, [column.key]: Math.max(80, from + e.clientX - start) } }));
    const stop = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", stop); };
    addEventListener("pointermove", move);
    addEventListener("pointerup", stop);
  }

  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full table-fixed text-left" style={{ minWidth: shown.reduce((sum, c) => sum + width(c), (onSelect ? 44 : 0) + (actions ? 56 : 0)) }}>
          <thead>
            <tr className="bg-slate-50 dark:bg-slate-800/30">
              {onSelect && (
                <th className="w-11 px-4">
                  <input type="checkbox" className="accent-indigo-600" aria-label="Select all on this page" checked={allOn}
                    onChange={() => onSelect(new Set(allOn ? [] : visible.map(rowKey)))} />
                </th>
              )}
              {shown.map((c) => {
                const active = settings.sort?.key === c.key;
                const Arrow = !active ? ChevronsUpDown : settings.sort.direction > 0 ? ChevronUp : ChevronDown;
                return (
                  <th key={c.key} style={{ width: width(c) }} className="muted relative px-4 py-2 text-xs font-medium"
                    aria-sort={active ? (settings.sort.direction > 0 ? "ascending" : "descending") : undefined}>
                    {c.value ? (
                      <button className={`flex max-w-full cursor-pointer items-center gap-1 truncate hover:text-slate-900 dark:hover:text-white ${active ? "text-slate-900 dark:text-white" : ""}`}
                        onClick={() => onSettings({ ...settings, sort: { key: c.key, direction: active ? -settings.sort.direction : 1 } })}>
                        {c.label}<Arrow className="size-3 shrink-0" />
                      </button>
                    ) : c.label}
                    <span role="separator" aria-orientation="vertical" aria-label={`Resize ${c.label}`} tabIndex={0}
                      className="absolute inset-y-1.5 right-0 w-1.5 cursor-col-resize border-r border-slate-200 hover:border-indigo-500 focus:border-indigo-500 dark:border-slate-700"
                      onPointerDown={(e) => { e.preventDefault(); resize(c, e.clientX, width(c)); }}
                      onKeyDown={(e) => {
                        const step = { ArrowLeft: -20, ArrowRight: 20 }[e.key];
                        if (step) onSettings({ ...settings, widths: { ...settings.widths, [c.key]: Math.max(80, width(c) + step) } });
                      }} />
                  </th>
                );
              })}
              {actions && <th className="sticky right-0 w-14 bg-slate-50 dark:bg-slate-900" aria-label="Actions" />}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/70">
            {visible.map((row) => (
              <tr key={rowKey(row)} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                {onSelect && (
                  <td className="px-4">
                    <input type="checkbox" className="accent-indigo-600" aria-label="Select row" checked={selected.has(rowKey(row))}
                      onChange={(e) => {
                        const next = new Set(selected);
                        next[e.target.checked ? "add" : "delete"](rowKey(row));
                        onSelect(next);
                      }} />
                  </td>
                )}
                {shown.map((c, i) => (
                  <td key={c.key} className="truncate px-4 py-2">
                    {i === 0 && onOpen
                      ? <button className="w-full cursor-pointer text-left hover:text-indigo-500" onClick={() => onOpen(row)}>{c.render(row)}</button>
                      : c.render(row)}
                  </td>
                ))}
                {actions && <td className="sticky right-0 bg-white px-2 text-right dark:bg-slate-900">{actions(row)}</td>}
              </tr>
            ))}
            {!visible.length && <tr><td colSpan={shown.length + (onSelect ? 1 : 0) + (actions ? 1 : 0)} className="muted px-4 py-12 text-center">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-4 py-2.5 text-xs dark:border-slate-800">
        <p className="muted">{sorted.length ? `${current * PAGE + 1}–${Math.min((current + 1) * PAGE, sorted.length)} of ${sorted.length}` : "Nothing to show"}</p>
        {pages > 1 && (
          <div className="flex items-center gap-2">
            <button className="btn btn-sm" disabled={!current} onClick={() => setPage(current - 1)}>Previous</button>
            <span className="muted tabular-nums">Page {current + 1} of {pages}</span>
            <button className="btn btn-sm" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>Next</button>
          </div>
        )}
      </div>
    </>
  );
}
