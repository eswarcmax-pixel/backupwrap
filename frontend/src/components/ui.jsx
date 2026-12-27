import { AlertTriangle, Ban, CheckCircle2, CircleAlert, CircleDashed, CircleHelp, CircleMinus, CirclePause, Clock, HourglassIcon, Loader, OctagonAlert, PlugZap, Wrench, X, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, confirmIdentity } from "../api";

const status = (label, tone, icon) => ({ label, tone, icon, color: `var(--${tone})` });
/** Every status in the product. Colour is never the only signal. */
export const STATUS = {
  failed: status("Failed", "bad", XCircle), critical: status("Critical", "crit", OctagonAlert), warning: status("Warning", "warn", AlertTriangle),
  unknown: status("Unknown", "unk", CircleHelp), running: status("Running", "run", Loader), success: status("Successful", "ok", CheckCircle2),
  idle: status("Idle", "pend", CircleDashed), disabled: status("Disabled", "off", Ban), pending: status("Pending", "pend", HourglassIcon),
  suspended: status("Suspended", "hold", CirclePause), offline: status("Offline", "bad", PlugZap), online: status("Online", "ok", CheckCircle2),
  degraded: status("Degraded", "warn", CircleAlert), maintenance: status("Maintenance", "maint", Wrench), stale: status("Stale", "stale", Clock),
  neutral: status("—", "pend", CircleMinus),
};
/** The states a backup job can be in, most urgent first. */
export const STATE = Object.fromEntries(["failed", "warning", "unknown", "running", "success", "idle", "disabled"].map((k) => [k, STATUS[k]]));

export const when = (value) =>
  value ? new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "Never";

export function Pill({ state, label }) {
  const { icon: Icon, tone, label: name } = STATUS[state] ?? STATUS.neutral;
  return (
    <span className="status" style={{ "--tone": `var(--${tone})` }}>
      <Icon className="size-3" aria-hidden="true" />{label ?? name}
    </span>
  );
}

/** The mark: a vault dial with its keyway. */
export const Mark = ({ className = "size-8" }) => (
  <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
    <rect width="32" height="32" rx="7" fill="#0f766e" />
    <circle cx="16" cy="16" r="9" fill="none" stroke="#fff" strokeWidth="2.2" strokeDasharray="42 14.5" transform="rotate(-60 16 16)" />
    <circle cx="16" cy="14.5" r="2.6" fill="#fff" />
    <path d="M14.8 16h2.4l1 5h-4.4z" fill="#fff" />
  </svg>
);

export const Logo = () => (
  <span className="inline-flex items-center gap-2.5 text-[15px] font-semibold tracking-tight">
    <Mark />
    <span>Backup<span className="text-accent">Wrap</span></span>
  </span>
);

export function Notice({ tone = "warning", children }) {
  const error = tone === "error";
  return (
    <div role={error ? "alert" : "status"} className="flex items-start gap-2.5 rounded-md border px-3 py-2 text-[13px]"
      style={{ borderColor: `color-mix(in srgb, var(--${error ? "bad" : "warn"}) 40%, transparent)`, background: `color-mix(in srgb, var(--${error ? "bad" : "warn"}) 8%, transparent)` }}>
      <AlertTriangle className={`mt-0.5 size-4 shrink-0 ${error ? "text-bad" : "text-warn"}`} />
      <div>{children}</div>
    </div>
  );
}

export const Loading = () => (
  <div className="space-y-3" role="status" aria-label="Loading">
    <div className="h-8 w-56 animate-pulse rounded-md bg-raised" />
    <div className="panel divide-y divide-line">
      {[0, 1, 2, 3, 4, 5].map((n) => (
        <div key={n} className="flex gap-4 p-3"><div className="h-4 w-1/3 animate-pulse rounded bg-raised" /><div className="h-4 w-20 animate-pulse rounded bg-raised" /><div className="ml-auto h-4 w-24 animate-pulse rounded bg-raised" /></div>
      ))}
    </div>
  </div>
);

const Ui = createContext(null);
export const useUi = () => useContext(Ui);

/** Toast messages and a promise-based confirmation dialog. */
export function UiProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [dialog, setDialog] = useState(null);
  const ref = useRef(null);
  const [identity, setIdentity] = useState(null);
  const identityRef = useRef(null);
  useEffect(() => { confirmIdentity.ask = () => new Promise((resolve) => setIdentity({ resolve, error: "" })); }, []);
  useEffect(() => { if (identity && !identityRef.current.open) identityRef.current.showModal(); }, [identity]);
  const identified = (ok) => { identity.resolve(ok); setIdentity(null); };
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
          className="popover m-auto w-[min(28rem,calc(100%-2rem))] !rounded-xl p-5 text-ink backdrop:bg-black/60">
          <h2 className="text-base font-semibold">{dialog.title}</h2>
          <p className="muted mt-2">{dialog.body}</p>
          <div className="mt-6 flex justify-end gap-2">
            <button className="btn" onClick={() => answer(false)} autoFocus>Cancel</button>
            <button className={`btn ${dialog.danger ? "btn-danger" : "btn-primary"}`} onClick={() => answer(true)}>{dialog.action}</button>
          </div>
        </dialog>
      )}
      {identity && (
        <dialog ref={identityRef} onCancel={(e) => { e.preventDefault(); identified(false); }}
          className="popover m-auto w-[min(24rem,calc(100%-2rem))] !rounded-xl p-5 text-ink backdrop:bg-black/60">
          <h2 className="text-base font-semibold">Confirm it is you</h2>
          <p className="muted mt-2 text-[13px]">Enter your authenticator code, or your password if two-factor sign-in is off.</p>
          <form className="mt-3 space-y-3" onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/auth/step-up", { value: e.currentTarget.elements.value.value });
              identified(true);
            } catch (x) {
              setIdentity((i) => ({ ...i, error: x.message }));
            }
          }}>
            {identity.error && <p className="text-[13px] text-bad" role="alert">{identity.error}</p>}
            <input name="value" type="password" className="input" required autoFocus aria-label="Code or password" autoComplete="current-password" />
            <div className="flex justify-end gap-2"><button type="button" className="btn" onClick={() => identified(false)}>Cancel</button><button className="btn btn-primary">Continue</button></div>
          </form>
        </dialog>
      )}
      <div className="fixed right-4 bottom-4 z-50 flex w-[min(24rem,calc(100%-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className="popover flex items-start gap-3 p-3">
            {t.ok ? <CheckCircle2 className="size-5 shrink-0 text-ok" /> : <XCircle className="size-5 shrink-0 text-bad" />}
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
      <button className="btn btn-primary w-full" disabled={busy}>{busy ? "Please wait…" : submit}</button>
    </form>
  );
}
