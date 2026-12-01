// Light or dark: follow the OS unless the user pins one (kept per device in localStorage, like zoom).
export type Theme = "system" | "light" | "dark";
const KEY = "snowlit.theme";

export function getTheme(): Theme {
  const v = localStorage.getItem(KEY);
  return v === "light" || v === "dark" ? v : "system";
}

export function setTheme(v: Theme) {
  if (v === "system") localStorage.removeItem(KEY); else localStorage.setItem(KEY, v);
  applyTheme();
}

export function applyTheme() {
  const v = getTheme();
  if (v === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = v;
}

/** The theme actually shown right now. */
export function isDark(): boolean {
  const v = getTheme();
  return v === "dark" || (v === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
}
