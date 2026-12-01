// User-facing strings: one JSON file per language in ./locales, looked up by key.
// Keys are "area.name" (area = the component or concern, e.g. "eq.copy", "reader.tab.summary").
// Write whole sentences with named placeholders ("page {page}"), never sentence fragments glued in code.
// ko.json is the reference: every key exists there, and the Key type makes a missing key a build error.
import { Fragment, createElement, type ReactNode } from "react";
import en from "./locales/en.json";
import ko from "./locales/ko.json";

export type Key = keyof typeof ko;
type Vars = Record<string, string | number>;

const LOCALES: Record<string, Partial<Record<Key, string>>> = { ko, en };
const SAVED = "snowlit.lang";  // the server's ui_language setting, remembered so the first paint is right

/** The language for a ui_language setting: "ko", "en", or "auto" (the browser's/system's language). */
export function resolveLanguage(setting?: string | null): string {
  if (setting && setting !== "auto" && LOCALES[setting]) return setting;
  return (navigator.languages || [navigator.language]).some((l) => l?.toLowerCase().startsWith("ko")) ? "ko" : "en";
}

let lang = resolveLanguage(localStorage.getItem(SAVED));
document.documentElement.lang = lang;

/** The UI language now ("ko" or "en"); sent to the server so its messages match. */
export function language() { return lang; }

/** Apply a ui_language setting. Returns true when the language changed (the page should redraw). */
export function applyLanguageSetting(setting?: string | null): boolean {
  localStorage.setItem(SAVED, setting || "auto");
  const next = resolveLanguage(setting);
  if (next === lang) return false;
  lang = next;
  document.documentElement.lang = lang;
  return true;
}

/** The string for `key`, with {name} placeholders filled from `vars`. */
export function t(key: Key, vars?: Vars): string {
  const s = LOCALES[lang][key] ?? ko[key] ?? key;
  return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : s;
}

/** Like t(), but placeholders may be React nodes (links, <b>, <code> inside a sentence). */
export function tn(key: Key, nodes: Record<string, ReactNode>): ReactNode {
  const s = LOCALES[lang][key] ?? ko[key] ?? key;
  const parts = s.split(/\{(\w+)\}/);
  return createElement(Fragment, null, ...parts.map((p, i) => (i % 2 ? (p in nodes ? nodes[p] : `{${p}}`) : p)));
}
