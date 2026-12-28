import { useCallback, useEffect, useRef, useState } from "react";

/** Set by the UI: asks the person to confirm who they are. Resolves true once the server has accepted it. */
export const confirmIdentity = { ask: null };

export async function api(path, body, method, retried) {
  const response = await fetch(`/api${path}`, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 428 && !retried && await confirmIdentity.ask?.()) return api(path, body, method, true);
  if (!response.ok) {
    const error = new Error(data.error || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}

/** Load a resource, optionally polling. Keeps the last data while refreshing. */
export function useResource(path, seconds) {
  const [data, setData] = useState();
  const [error, setError] = useState("");
  const latest = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++latest.current;
    try {
      const found = await api(path);
      if (mine !== latest.current) return;  // a newer request is on its way or has answered
      setData(found);
      setError("");
    } catch (e) {
      if (mine !== latest.current) return;
      if (e.status === 401) window.location.assign("/sign-in");
      setError(e.message);
    }
  }, [path]);
  useEffect(() => {
    reload();
    if (!seconds) return;
    const timer = setInterval(reload, seconds * 1000);
    return () => clearInterval(timer);
  }, [reload, seconds]);
  return { data, error, reload };
}

/** Only same-site paths, so a crafted link cannot send people elsewhere. */
export function nextPath(fallback = "/app") {
  const next = new URLSearchParams(window.location.search).get("next");
  return next && /^\/[a-z]/i.test(next) && !next.includes("\\") ? next : fallback;
}
