import { AlertTriangle, CheckCircle2, X, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

export const STATE = {
  failed: { label: "Failed", color: "#e5484d", pill: "bg-red-500/10 text-red-700 ring-red-500/25 dark:text-red-300" },
  warning: { label: "Warning", color: "#e8a317", pill: "bg-amber-500/10 text-amber-700 ring-amber-500/25 dark:text-amber-300" },
  unknown: { label: "Unknown", color: "#c2703d", pill: "bg-orange-500/10 text-orange-700 ring-orange-500/25 dark:text-orange-300" },
  running: { label: "Running", color: "#37c2b8", pill: "bg-indigo-500/10 text-indigo-700 ring-indigo-500/25 dark:text-indigo-300" },
  success: { label: "Successful", color: "#4f8f86", pill: "bg-slate-500/10 text-slate-600 ring-slate-500/20 dark:text-slate-300" },
  idle: { label: "Idle", color: "#8f9a9c", pill: "bg-slate-500/10 text-slate-600 ring-slate-500/20 dark:text-slate-300" },
  disabled: { label: "Disabled", color: "#647072", pill: "bg-slate-500/10 text-slate-500 ring-slate-500/20 dark:text-slate-400" },
};

export const when = (value) =>
  value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "Never";

export const Pill = ({ state, label }) => (
  <span className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${STATE[state]?.pill}`}>
    <span className="size-1.5 rounded-full" style={{ background: STATE[state]?.color }} />
    {label ?? STATE[state]?.label ?? state}
  </span>
);

/** The mark: a vault dial with its keyway. */
export const Mark = ({ className = "size-8" }) => (
  <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
    <rect width="32" height="32" rx="7" className="fill-indigo-600" />
    <circle cx="16" cy="16" r="9" fill="none" stroke="#fff" strokeWidth="2.2" strokeDasharray="42 14.5" transform="rotate(-60 16 16)" />
    <circle cx="16" cy="14.5" r="2.6" fill="#fff" />
    <path d="M14.8 16h2.4l1 5h-4.4z" fill="#fff" />
  </svg>
);

export const Logo = ({ light }) => (
  <span className={`inline-flex items-center gap-2.5 text-[15px] font-semibold tracking-tight ${light ? "text-white" : ""}`}>
    <Mark />
    <span>Backup<span className={light ? "text-indigo-300" : "text-indigo-600 dark:text-indigo-300"}>Wrap</span></span>
  </span>
);

export function Notice({ tone = "warning", children }) {
  const styles = tone === "error"
    ? "border-red-300 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200"
    : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200";
  return (
    <div role="alert" className={`mb-4 flex items-start gap-2.5 rounded-xl border px-4 py-3 ${styles}`}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <div>{children}</div>
    </div>
  );
}

export const Loading = () => (
  <div className="space-y-4" aria-label="Loading">
    {[24, 64, 40].map((h) => (
      <div key={h} className="animate-pulse rounded-2xl bg-slate-200/70 dark:bg-slate-800/60" style={{ height: h * 4 }} />
    ))}
  </div>
);

const Ui = createContext(null);
export const useUi = () => useContext(Ui);

/** Toast messages and a promise-based confirmation dialog. */
export function UiProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [dialog, setDialog] = useState(null);
  const ref = useRef(null);
  const dismiss = (id) => setToasts((list) => list.filter((t) => t.id !== id));
  const toast = useCallback((message, ok = true) => {
    const id = crypto.randomUUID?.() ?? String(Math.random());
    setToasts((list) => [...list, { id, message, ok }]);
    setTimeout(() => dismiss(id), 6000);
  }, []);
  const confirm = useCallback((options) => new Promise((resolve) => setDialog({ ...options, resolve })), []);
  useEffect(() => { if (dialog) ref.current?.showModal(); }, [dialog]);
  const answer = (value) => { dialog.resolve(value); setDialog(null); };

  return (
    <Ui.Provider value={{ toast, confirm }}>
      {children}
      {dialog && (
        <dialog ref={ref} onCancel={(e) => { e.preventDefault(); answer(false); }}
          className="card m-auto w-[min(26rem,calc(100%-2rem))] p-6 text-inherit backdrop:bg-slate-950/60 backdrop:backdrop-blur-sm">
          <h2 className="text-lg font-semibold">{dialog.title}</h2>
          <p className="muted mt-2">{dialog.body}</p>
          <div className="mt-6 flex justify-end gap-2">
            <button className="btn" onClick={() => answer(false)} autoFocus>Cancel</button>
            <button className={`btn ${dialog.danger ? "btn-danger" : "btn-primary"}`} onClick={() => answer(true)}>{dialog.action}</button>
          </div>
        </dialog>
      )}
      <div className="fixed right-4 bottom-4 z-50 flex w-[min(24rem,calc(100%-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className="card flex items-start gap-3 p-4 shadow-lg">
            {t.ok ? <CheckCircle2 className="size-5 shrink-0 text-indigo-500" /> : <XCircle className="size-5 shrink-0 text-red-500" />}
            <p className="flex-1">{t.message}</p>
            <button className="muted cursor-pointer" aria-label="Dismiss" onClick={() => dismiss(t.id)}><X className="size-4" /></button>
          </div>
        ))}
      </div>
    </Ui.Provider>
  );
}

export function Form({ fields, submit, onSubmit, children }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="space-y-4" onSubmit={async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      setBusy(true);
      setError("");
      try {
        await onSubmit(Object.fromEntries(new FormData(form)), form);
      } catch (e) {
        setError(e.message);
      }
      setBusy(false);
    }}>
      {fields.map(({ label, ...input }) => (
        <label key={input.name} className="block">
          <span className="mb-1.5 block font-medium">{label}</span>
          <input className="input" required {...input} />
        </label>
      ))}
      {children}
      {error && <Notice tone="error">{error}</Notice>}
      <button className="btn btn-primary w-full py-2.5" disabled={busy}>{busy ? "Please wait…" : submit}</button>
    </form>
  );
}
