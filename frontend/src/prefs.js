import { useEffect, useState } from "react";

const dark = () => matchMedia("(prefers-color-scheme: dark)").matches;
const read = () => ({ theme: localStorage.getItem("theme") ?? "system", density: localStorage.getItem("density") ?? "comfortable" });
const listeners = new Set();

export function applyPrefs() {
  const { theme, density } = read();
  document.documentElement.dataset.theme = theme === "system" ? (dark() ? "dark" : "light") : theme;
  document.documentElement.dataset.density = density;
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyPrefs);

export function setPref(name, value) {
  localStorage.setItem(name, value);
  applyPrefs();
  listeners.forEach((update) => update(read()));
}

export function usePrefs() {
  const [prefs, set] = useState(read);
  useEffect(() => {
    listeners.add(set);
    return () => { listeners.delete(set); };
  }, []);
  return prefs;
}
