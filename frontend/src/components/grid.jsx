import { ChevronDown, ChevronsUpDown, ChevronUp, Columns3, Download } from "lucide-react";
import { useEffect, useState } from "react";
import { setPref, usePrefs } from "../prefs";

export const PAGE = 50;

/** Table settings kept in the browser: sort order, column widths and hidden columns. */
export function useGridSettings(name, sort, hidden = []) {
  const defaults = { sorts: [sort], widths: {}, hidden };
  const [settings, setSettings] = useState(() => {
    try {
      return { ...defaults, ...JSON.parse(localStorage.getItem(`grid2:${name}`)) };
    } catch {
      return defaults;
    }
  });
  useEffect(() => localStorage.setItem(`grid2:${name}`, JSON.stringify(settings)), [name, settings]);
  return [settings, setSettings, defaults];
}

export function ColumnMenu({ columns, settings, onChange, defaults }) {
  const [open, setOpen] = useState(false);
  const { density } = usePrefs();
  return (
    <div className="relative" onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <button className="btn" aria-expanded={open} onClick={() => setOpen(!open)}><Columns3 className="size-4" />Columns</button>
      {open && (
        <>
          <button className="fixed inset-0 z-20 cursor-default" aria-label="Close column list" onClick={() => setOpen(false)} />
          <div className="popover absolute right-0 z-30 mt-1 w-56 p-2">
            {columns.filter((c) => !c.fixed).map((c) => (
              <label key={c.key} className="menu-item">
                <input type="checkbox" className="accent-[var(--accent-fill)]" checked={!settings.hidden.includes(c.key)}
                  onChange={(e) => onChange({ ...settings, hidden: e.target.checked ? settings.hidden.filter((k) => k !== c.key) : [...settings.hidden, c.key] })} />
                {c.label}
              </label>
            ))}
            <label className="menu-item border-t border-line">
              <input type="checkbox" className="accent-[var(--accent-fill)]" checked={density === "compact"} onChange={(e) => setPref("density", e.target.checked ? "compact" : "comfortable")} />
              Compact rows
            </label>
            <button className="btn btn-sm mt-2 w-full" onClick={() => onChange(defaults)}>Reset table</button>
          </div>
        </>
      )}
    </div>
  );
}

// Spreadsheet programs run cells that start with these, so they are quoted as text.
const cell = (value) => `"${String(value ?? "").replace(/^([=+\-@\t\r])/, "'$1").replaceAll('"', '""')}"`;

function download(name, columns, rows) {
  const lines = [columns.map((c) => cell(c.label)), ...rows.map((r) => columns.map((c) => cell(c.text ? c.text(r) : c.value?.(r))))];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([`﻿${lines.map((l) => l.join(",")).join("\r\n")}`], { type: "text/csv" }));
  link.download = `${name}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}

export const ExportButton = ({ name, columns, rows }) => (
  <button className="btn" disabled={!rows.length} title="The rows matching your filters" onClick={() => download(name, columns, rows)}>
    <Download className="size-4" />CSV
  </button>
);

/**
 * columns: {key, label, width, render(row), value(row) for sorting, text(row) for export, fixed}.
 * Pass `selected` (a Set) and `onSelect` to get checkboxes. Shift-click a heading to sort by several columns.
 */
export function Grid({ columns, rows, rowKey, settings, onSettings, onOpen, selected, onSelect, actions, empty, server }) {
  // with `server` ({total, page, onPage}), `rows` is one page that arrives sorted
  const [ownPage, setOwnPage] = useState(0);
  const page = server ? server.page : ownPage;
  const setPage = server ? server.onPage : setOwnPage;
  const shown = columns.filter((c) => !settings.hidden.includes(c.key));
  const sorts = settings.sorts.map((s) => ({ ...s, column: columns.find((c) => c.key === s.key && c.value) })).filter((s) => s.column);
  const sorted = server ? rows : [...rows].sort((a, b) => {
    for (const { column, direction } of sorts) {
      const x = column.value(a) ?? "", y = column.value(b) ?? "";
      const order = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      if (order) return order > 0 ? direction : -direction;
    }
    return 0;
  });
  const total = server ? server.total : sorted.length;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const current = Math.min(page, pages - 1);
  const visible = server ? sorted : sorted.slice(current * PAGE, (current + 1) * PAGE);
  const width = (c) => settings.widths[c.key] ?? c.width;
  const allOn = visible.length > 0 && visible.every((r) => selected?.has(rowKey(r)));

  function sortBy(key, add) {
    const existing = settings.sorts.find((s) => s.key === key);
    const next = { key, direction: existing ? -existing.direction : 1 };
    onSettings({ ...settings, sorts: !add ? [next] : existing ? settings.sorts.map((s) => (s.key === key ? next : s)) : [...settings.sorts, next] });
  }

  function resize(column, start, from) {
    const move = (e) => onSettings((s) => ({ ...s, widths: { ...s.widths, [column.key]: Math.max(80, from + e.clientX - start) } }));
    const stop = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", stop); };
    addEventListener("pointermove", move);
    addEventListener("pointerup", stop);
  }

  // Up and down move between rows; Enter opens the one in focus.
  function keys(e, row) {
    if (e.target !== e.currentTarget) return;
    const sibling = { ArrowDown: "nextElementSibling", ArrowUp: "previousElementSibling" }[e.key];
    if (sibling) { e.preventDefault(); e.currentTarget[sibling]?.focus(); }
    if (e.key === "Enter") onOpen?.(row);
  }

  return (
    <>
      <div className="max-h-[68vh] overflow-auto">
        <table className="table table-fixed" style={{ minWidth: shown.reduce((sum, c) => sum + width(c), (onSelect ? 40 : 0) + (actions ? 52 : 0)) }}>
          <thead className="sticky top-0 z-10">
            <tr>
              {onSelect && (
                <th style={{ width: 40 }}>
                  <input type="checkbox" className="accent-[var(--accent-fill)]" aria-label="Select all on this page" checked={allOn}
                    onChange={() => onSelect(new Set(allOn ? [] : visible.map(rowKey)))} />
                </th>
              )}
              {shown.map((c) => {
                const at = settings.sorts.findIndex((s) => s.key === c.key);
                const active = at >= 0;
                const Arrow = !active ? ChevronsUpDown : settings.sorts[at].direction > 0 ? ChevronUp : ChevronDown;
                return (
                  <th key={c.key} style={{ width: width(c) }} className="relative"
                    aria-sort={active ? (settings.sorts[at].direction > 0 ? "ascending" : "descending") : undefined}>
                    {c.value ? (
                      <button className={`flex max-w-full cursor-pointer items-center gap-1 truncate hover:text-ink ${active ? "text-ink" : ""}`}
                        title="Shift-click to add to the sort" onClick={(e) => sortBy(c.key, e.shiftKey)}>
                        {c.label}<Arrow className="size-3 shrink-0" />{active && settings.sorts.length > 1 && <span className="tabular-nums">{at + 1}</span>}
                      </button>
                    ) : c.label}
                    <span role="separator" aria-orientation="vertical" aria-label={`Resize ${c.label}`} tabIndex={0}
                      className="absolute inset-y-1.5 right-0 w-1.5 cursor-col-resize border-r border-line-strong hover:border-accent focus:border-accent"
                      onPointerDown={(e) => { e.preventDefault(); resize(c, e.clientX, width(c)); }}
                      onKeyDown={(e) => {
                        const step = { ArrowLeft: -20, ArrowRight: 20 }[e.key];
                        if (step) onSettings({ ...settings, widths: { ...settings.widths, [c.key]: Math.max(80, width(c) + step) } });
                      }} />
                  </th>
                );
              })}
              {actions && <th className="sticky right-0" style={{ width: 52 }} aria-label="Actions" />}
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => (
              <tr key={rowKey(row)} tabIndex={0} onKeyDown={(e) => keys(e, row)} aria-selected={selected ? selected.has(rowKey(row)) : undefined}
                className={`${onOpen ? "cursor-pointer" : ""} ${selected?.has(rowKey(row)) ? "bg-raised" : ""}`}
                onClick={(e) => !e.target.closest("button, input, a, label, [role=menu]") && !getSelection().toString() && onOpen?.(row)}>
                {onSelect && (
                  <td>
                    <input type="checkbox" className="accent-[var(--accent-fill)]" aria-label="Select row" checked={selected.has(rowKey(row))}
                      onChange={(e) => {
                        const next = new Set(selected);
                        next[e.target.checked ? "add" : "delete"](rowKey(row));
                        onSelect(next);
                      }} />
                  </td>
                )}
                {shown.map((c) => <td key={c.key} className="truncate">{c.render(row)}</td>)}
                {actions && <td className="sticky right-0 bg-surface !px-2 text-right">{actions(row)}</td>}
              </tr>
            ))}
            {!visible.length && <tr><td colSpan={shown.length + (onSelect ? 1 : 0) + (actions ? 1 : 0)} className="muted !py-12 text-center">{empty}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-3 py-2 text-xs">
        <p className="muted tabular-nums">{total ? `${current * PAGE + 1}–${Math.min((current + 1) * PAGE, total)} of ${total.toLocaleString()}` : "0 rows"}</p>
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
