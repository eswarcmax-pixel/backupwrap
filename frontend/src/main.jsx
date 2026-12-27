import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-sans/700.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { useResource } from "./api";
import { Breadcrumb, Footer, Header } from "./components/chrome";
import Sidebar from "./components/sidebar";
import { Loading, Notice, UiProvider } from "./components/ui";
import "./index.css";
import Dashboard from "./pages/dashboard";
import Incidents from "./pages/incidents";
import Infrastructure from "./pages/infrastructure";
import Jobs from "./pages/jobs";
import { ActivityLog, Agents, Alerts, History, Reports, Security, Team } from "./pages/manage";
import { Accept, Onboarding, SignIn, SignUp, TwoFactor } from "./pages/public";
import Storage from "./pages/storage";

function AppLayout() {
  const { data: me, error } = useResource("/auth/me");
  const [open, setOpen] = useState(false);  // drawer on small screens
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
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") { e.preventDefault(); toggle(); }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  if (!me) return <div className="p-8">{error ? <Notice tone="error">{error}</Notice> : <Loading />}</div>;
  if (!me.org) return <Navigate to="/onboarding" replace />;
  return (
    <div className={`flex min-h-screen flex-col transition-all duration-200 ${collapsed ? "lg:pl-20" : "lg:pl-64"}`}>
      <Sidebar me={me} open={open} collapsed={collapsed} onClose={() => setOpen(false)} />
      <Header me={me} expanded={wide ? !collapsed : open} onToggle={toggle} />
      <main className="mx-auto w-full max-w-7xl p-4 sm:p-8">
        <Breadcrumb />
        <Outlet context={me} />
      </main>
      <Footer />
    </div>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <UiProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Navigate to="/app" replace />} />
          <Route path="/sign-in" element={<SignIn />} />
          <Route path="/sign-up" element={<SignUp />} />
          <Route path="/two-factor" element={<TwoFactor />} />
          <Route path="/onboarding" element={<Onboarding />} />
          <Route path="/accept" element={<Accept />} />
          <Route path="/app" element={<AppLayout />}>
            <Route index element={<Dashboard />} />
            <Route path="jobs" element={<Jobs />} />
            <Route path="infrastructure" element={<Infrastructure />} />
            <Route path="storage" element={<Storage />} />
            <Route path="incidents" element={<Incidents />} />
            <Route path="history" element={<History />} />
            <Route path="activity" element={<ActivityLog />} />
            <Route path="reports" element={<Reports />} />
            <Route path="agents" element={<Agents />} />
            <Route path="alerts" element={<Alerts />} />
            <Route path="team" element={<Team />} />
            <Route path="security" element={<Security />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </UiProvider>
  </StrictMode>,
);
