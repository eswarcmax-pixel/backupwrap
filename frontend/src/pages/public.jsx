import { Activity, BellRing, LockKeyhole, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, nextPath } from "../api";
import { Form, Logo, Notice } from "../components/ui";

const go = (path) => window.location.assign(path);

const FEATURES = [
  [Activity, "Act safely", "Start, stop and retry with roles and a named audit trail."],
  [BellRing, "Stay informed", "Slack and Teams alerts, history and exportable reports."],
  [LockKeyhole, "Secure by design", "An outbound-only site agent and two-factor sign-in."],
];

function Shell({ title, subtitle, children }) {
  return (
    <div className="grid min-h-screen grid-rows-[auto_1fr] sm:grid-cols-2 sm:grid-rows-none">
      <aside className="relative flex flex-col justify-between overflow-hidden border-indigo-900 bg-indigo-950 p-6 text-white sm:border-r lg:p-12">
        <svg viewBox="0 0 400 400" className="pointer-events-none absolute -right-40 -bottom-40 size-[34rem] text-indigo-400/25" fill="none" stroke="currentColor" aria-hidden="true">
          {[60, 100, 140, 185].map((r, i) => <circle key={r} cx="200" cy="200" r={r} strokeWidth={i % 2 ? 1 : 2} strokeDasharray={i % 2 ? "4 10" : undefined} />)}
        </svg>
        <span className="relative"><Logo light /></span>
        <div className="relative pt-6 sm:py-10">
          <h2 className="max-w-md text-2xl leading-tight font-semibold tracking-tight lg:text-4xl">
            Every backup job, <span className="text-indigo-300">in one place</span>
          </h2>
          <ul className="mt-8 hidden max-w-md space-y-3 sm:block">
            {FEATURES.map(([Icon, name, body]) => (
              <li key={name} className="flex gap-4 rounded-2xl bg-white/[0.05] p-4 ring-1 ring-white/10">
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-indigo-500/15 text-indigo-300"><Icon className="size-5" /></span>
                <div><p className="font-semibold">{name}</p><p className="text-slate-300">{body}</p></div>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative hidden items-center gap-2 text-xs text-slate-400 sm:flex"><ShieldCheck className="size-4" />Not affiliated with Veeam or Commvault.</p>
      </aside>
      <main className="flex items-center justify-center bg-slate-50 p-6 dark:bg-slate-950">
        <div className="w-full max-w-md">
          <div className="card p-6 shadow-xl lg:p-9">
            <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
            <p className="muted mt-1 mb-7">{subtitle}</p>
            {children}
          </div>
        </div>
      </main>
    </div>
  );
}

const password = { name: "password", label: "Password", type: "password" };
const email = { name: "email", label: "Work email", type: "email", autoComplete: "email" };

export const SignIn = () => (
  <Shell title="Welcome back" subtitle="Sign in to your backup overview.">
    <Form submit="Sign in" fields={[email, { ...password, autoComplete: "current-password" }]} onSubmit={async (values) => {
      const reply = await api("/auth/sign-in", values);
      go(reply.two_factor ? `/two-factor?next=${encodeURIComponent(nextPath())}` : nextPath());
    }} />
    <p className="muted mt-6">New here? <Link className="link" to={`/sign-up${window.location.search}`}>Create an account</Link></p>
  </Shell>
);

export const SignUp = () => (
  <Shell title="Create your account" subtitle="Set up your login for the backup overview.">
    <Form submit="Create account" fields={[
      { name: "name", label: "Your name", autoComplete: "name" }, email,
      { ...password, label: "Password (12 or more characters)", minLength: 12, autoComplete: "new-password" },
    ]} onSubmit={async (values) => {
      await api("/auth/sign-up", values);
      go(nextPath("/onboarding"));
    }} />
    <p className="muted mt-6">Already registered? <Link className="link" to={`/sign-in${window.location.search}`}>Sign in</Link></p>
  </Shell>
);

export const TwoFactor = () => (
  <Shell title="Two-factor check" subtitle="Enter the 6-digit code from your authenticator app, or a backup code.">
    <Form submit="Verify" fields={[{ name: "code", label: "Code", autoComplete: "one-time-code", autoFocus: true }]}
      onSubmit={async (values) => {
        await api("/auth/2fa/verify", values);
        go(nextPath());
      }} />
  </Shell>
);

export const Onboarding = () => (
  <Shell title="Name your organization" subtitle="Your team and backup sites live under it.">
    <Form submit="Continue" fields={[{ name: "name", label: "Company or team name" }]} onSubmit={async (values) => {
      await api("/org", values);
      go("/app/agents");
    }} />
  </Shell>
);

export function Accept() {
  const id = new URLSearchParams(window.location.search).get("id") ?? "";
  const [me, setMe] = useState();
  const [error, setError] = useState("");
  useEffect(() => { api("/auth/me").then(setMe).catch(() => setMe(null)); }, []);
  const back = encodeURIComponent(`/accept?id=${id}`);
  return (
    <Shell title="Join your team" subtitle="Use the email address you were invited with.">
      {me === undefined ? <p>Loading…</p> : me === null ? (
        <p><Link className="link" to={`/sign-up?next=${back}`}>Create an account</Link> or <Link className="link" to={`/sign-in?next=${back}`}>sign in</Link>.</p>
      ) : (
        <button className="btn btn-primary w-full" onClick={async () => {
          try {
            await api(`/team/invitations/${encodeURIComponent(id)}/accept`, {});
            go("/app");
          } catch (e) { setError(e.message); }
        }}>Accept invitation as {me.email}</button>
      )}
      {error && <div className="mt-4"><Notice tone="error">{error}</Notice></div>}
    </Shell>
  );
}
