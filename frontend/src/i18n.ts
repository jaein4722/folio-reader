// User-facing strings: one JSON file per language in ./locales, looked up by key.
// Keys are "area.name" (area = the component or concern, e.g. "eq.copy", "reader.tab.summary").
// Write whole sentences with named placeholders ("page {page}"), never sentence fragments glued in code.
// ko.json is the reference: every key exists there, and the Key type makes a missing key a build error.
import { Fragment, createElement, type ReactNode } from "react";
import ko from "./locales/ko.json";

export type Key = keyof typeof ko;
type Vars = Record<string, string | number>;

const LOCALES: Record<string, Partial<Record<Key, string>>> = { ko };
let lang = "ko";

/** Switch the UI language (falls back to Korean for missing keys). */
export function setLanguage(code: string) { if (LOCALES[code]) lang = code; }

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
