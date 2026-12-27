import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, nextPath } from "../api";
import { Form, Logo, Notice } from "../components/ui";

const go = (path) => window.location.assign(path);

function Shell({ title, subtitle, children }) {
  return (
    <div className="grid min-h-screen grid-rows-[auto_1fr] md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] md:grid-rows-none">
      <aside className="flex flex-col justify-between gap-6 border-line bg-side p-6 max-md:border-b md:border-r md:p-10">
        <Logo />
        <div className="max-md:hidden">
          <p className="text-2xl font-semibold tracking-tight">Backup operations for Veeam and Commvault</p>
          <p className="muted mt-2 max-w-sm">One console for jobs, infrastructure and storage. Vendor passwords stay at your site.</p>
        </div>
        <p className="muted text-xs max-md:hidden">Veeam and Commvault are trademarks of their owners. BackupWrap is not affiliated with either.</p>
      </aside>
      <main className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="muted mt-1 mb-6">{subtitle}</p>
          {children}
        </div>
      </main>
    </div>
  );
}

const password = { name: "password", label: "Password", type: "password" };
const email = { name: "email", label: "Work email", type: "email", autoComplete: "email" };

function SsoButton() {
  const [sso, setSso] = useState(null);
  useEffect(() => { api("/auth/sso").then(setSso).catch(() => {}); }, []);
  const failed = new URLSearchParams(window.location.search).get("sso");
  return (
    <>
      {failed && <Notice tone="error">{failed === "no_account" ? "There is no BackupWrap account for that address. Ask for an invitation." : "Single sign-on did not work. Try again, or use your password."}</Notice>}
      {sso?.enabled && <a className="btn mt-3 w-full justify-center" href="/api/auth/sso/start">Sign in with {sso.name}</a>}
    </>
  );
}

export const SignIn = () => (
  <Shell title="Sign in" subtitle="Use your BackupWrap account.">
    <Form submit="Sign in" fields={[email, { ...password, autoComplete: "current-password" }]} onSubmit={async (values) => {
      const reply = await api("/auth/sign-in", values);
      go(reply.two_factor ? `/two-factor?next=${encodeURIComponent(nextPath())}` : nextPath());
    }} />
    <SsoButton />
    <p className="muted mt-6">New here? <Link className="link" to={`/sign-up${window.location.search}`}>Create an account</Link></p>
  </Shell>
);

export const SignUp = () => (
  <Shell title="Create your account" subtitle="Set up your login for the backup overview.">
    <Form submit="Create account" fields={[
      { name: "name", label: "Your name", autoComplete: "name" }, email,
      { ...password, label: "Password (12 or more characters)", minLength: 12, autoComplete: "new-password" },
    ]} onSubmit={async (values) => {
      const next = new URLSearchParams(window.location.search).get("next") ?? "";
      const invitation = new URLSearchParams(next.split("?")[1] ?? "").get("id") ?? "";
      await api("/auth/sign-up", { ...values, invitation });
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
