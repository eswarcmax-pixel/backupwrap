import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import { lazy, StrictMode, Suspense, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation, Outlet } from "react-router-dom";
import { useResource } from "./api";
import { Boundary } from "./components/kit";
import Palette from "./components/palette";
import Sidebar, { Header, SiteProvider } from "./components/shell";
import { Loading, Notice, UiProvider } from "./components/ui";
import "./index.css";
import { applyPrefs } from "./prefs";

applyPrefs();

// After an upgrade, a tab opened before it asks for screen files that no longer exist: load the new version.
// At most once a minute, so a real fault shows its error instead of reloading for ever.
window.addEventListener("vite:preloadError", (event) => {
  if (Date.now() - Number(sessionStorage.getItem("bw-reloaded") || 0) < 60000) return;
  sessionStorage.setItem("bw-reloaded", String(Date.now()));
  event.preventDefault();
  window.location.reload();
});

// Each screen is loaded when first opened.
const page = (load, name = "default") => lazy(() => load().then((m) => ({ default: m[name] })));
const manage = () => import("./pages/manage");
const auth = () => import("./pages/public");
const Command = page(() => import("./pages/command"));
const Jobs = page(() => import("./pages/jobs"));
const Live = page(() => import("./pages/live"));
const Incidents = page(() => import("./pages/incidents"));
const Infrastructure = page(() => import("./pages/infrastructure"));
const Storage = page(() => import("./pages/storage"));
const Servers = page(() => import("./pages/servers"));
const Coverage = page(() => import("./pages/coverage"));
const resources = () => import("./pages/resources");
const ComponentPage = page(resources, "ComponentPage");
const JobPage = page(resources, "JobPage");
const ExecutionPage = page(resources, "ExecutionPage");
const WorkloadPage = page(resources, "WorkloadPage");
const RestorePointPage = page(resources, "RestorePointPage");
const ServerPage = page(resources, "ServerPage");
const Agents = page(manage, "Agents");
const Reports = page(() => import("./pages/reports"));
const History = page(manage, "History");
const access = () => import("./pages/access");
const Team = page(access, "Users");
const Roles = page(access, "Roles");
const Policies = page(access, "Policies");
const Approvals = page(access, "Approvals");
const Services = page(access, "Services");
const Sessions = page(access, "Sessions");
const Reviews = page(access, "Reviews");
const Authentication = page(access, "SecuritySettings");
const Integrations = page(manage, "Integrations");
const Audit = page(manage, "Audit");
const Settings = page(manage, "Settings");
const SignIn = page(auth, "SignIn");
const SignUp = page(auth, "SignUp");
const TwoFactor = page(auth, "TwoFactor");
const Onboarding = page(auth, "Onboarding");
const Accept = page(auth, "Accept");

const BackupOnboarding = page(() => import("./pages/onboarding"));
const Plans = page(() => import("./pages/plans"));
const PlanPage = page(() => import("./pages/plans"), "PlanPage");
const Protection = page(() => import("./pages/protection"));
const RecoveryCenter = page(() => import("./pages/recovery_center"));
const Cyber = page(() => import("./pages/cyber"));
const Automation = page(() => import("./pages/automation"));
const Administration = page(() => import("./pages/automation"), "Administration");
const DisasterRecovery = page(() => import("./pages/dr"));
const SystemHealth = page(() => import("./pages/system"));
const Recovery = page(() => import("./pages/recovery"));
const Compliance = page(() => import("./pages/compliance"));

const SCREENS = { dr: DisasterRecovery, system: SystemHealth, automation: Automation, administration: Administration, cyber: Cyber, "recovery-center": RecoveryCenter, plans: Plans, onboarding: BackupOnboarding, protection: Protection, recovery: Recovery, compliance: Compliance, jobs: Jobs, live: Live, incidents: Incidents, infrastructure: Infrastructure, storage: Storage, coverage: Coverage, servers: Servers, agents: Agents,
  reports: Reports, history: History, team: Team, roles: Roles, policies: Policies, approvals: Approvals, services: Services,
  sessions: Sessions, reviews: Reviews, authentication: Authentication, integrations: Integrations, audit: Audit, settings: Settings };

function AppLayout() {
  const { data: me, error } = useResource("/auth/me");
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);  // drawer on small screens
  const [search, setSearch] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("sidebar") === "collapsed");
  const [wide, setWide] = useState(() => matchMedia("(min-width: 64rem)").matches);
  useEffect(() => {
    const query = matchMedia("(min-width: 64rem)");
    const update = () => { setWide(query.matches); setOpen(false); };
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  useEffect(() => localStorage.setItem("sidebar", collapsed ? "collapsed" : "expanded"), [collapsed]);
  const toggle = useCallback(() => (wide ? setCollapsed((v) => !v) : setOpen((v) => !v)), [wide]);
  useEffect(() => {
    const onKey = (e) => {
      const key = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && key === "b") { e.preventDefault(); toggle(); }
      if ((e.ctrlKey || e.metaKey) && key === "k") { e.preventDefault(); setSearch((v) => !v); }
      if (key === "/" && !e.target.closest("input, textarea, select, dialog")) {
        const box = document.querySelector("[data-search]");
        if (box) { e.preventDefault(); box.focus(); }
      }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  if (!me) return <div className="p-8">{error ? <Notice tone="error">{error}</Notice> : <Loading />}</div>;
  if (!me.org) return <Navigate to="/onboarding" replace />;
  return (
    <SiteProvider>
      <div className={`min-h-screen transition-[padding] duration-150 ${collapsed ? "lg:pl-14" : "lg:pl-60"}`}>
        <a href="#main" className="btn btn-primary sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50">Skip to content</a>
        <Sidebar me={me} open={open} collapsed={collapsed} onClose={() => setOpen(false)} />
        <Header me={me} expanded={wide ? !collapsed : open} onToggle={toggle} onSearch={() => setSearch(true)} />
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[120rem] p-4 outline-none sm:p-6">
          <Boundary key={pathname}>
            <Suspense fallback={<Loading />}><Outlet context={me} /></Suspense>
          </Boundary>
        </main>
        {search && <Palette me={me} onClose={() => setSearch(false)} />}
      </div>
    </SiteProvider>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <UiProvider>
      <BrowserRouter>
        <Suspense fallback={<div className="p-8"><Loading /></div>}>
          <Routes>
            <Route path="/" element={<Navigate to="/app" replace />} />
            <Route path="/sign-in" element={<SignIn />} />
            <Route path="/sign-up" element={<SignUp />} />
            <Route path="/two-factor" element={<TwoFactor />} />
            <Route path="/onboarding" element={<Onboarding />} />
            <Route path="/accept" element={<Accept />} />
            <Route path="/app" element={<AppLayout />}>
              <Route index element={<Navigate to="dashboard" replace />} />
              <Route path="dashboard" element={<Command />} />
              {Object.entries(SCREENS).map(([path, Screen]) => <Route key={path} path={path} element={<Screen />} />)}
              <Route path="infrastructure/:agent_id/:source/:component_id" element={<ComponentPage />} />
              <Route path="jobs/:agent_id/:source/:job_id" element={<JobPage />} />
              <Route path="job-executions/:agent_id/:source/:job_id/:run_id" element={<ExecutionPage />} />
              <Route path="plans/:agent_id/:job_id" element={<PlanPage />} />
              <Route path="protection/:asset_id" element={<WorkloadPage />} />
              <Route path="recovery/:asset_id/:point_id" element={<RestorePointPage />} />
              <Route path="servers/:connection_id" element={<ServerPage />} />
              <Route path="activity" element={<Navigate to="/app/live" replace />} />
              <Route path="alerts" element={<Navigate to="/app/integrations" replace />} />
              <Route path="security" element={<Navigate to="/app/settings" replace />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </BrowserRouter>
    </UiProvider>
  </StrictMode>,
);
