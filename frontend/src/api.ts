// Thin API client. Server URL and token are per-browser settings (localStorage),
// so the same UI works for a local backend or a self-hosted one.

export type Folder = { id: string; name: string; parent: string | null };
export type PaperSummary = {
  id: string; title: string; authors: string[]; year: string; venue: string;
  arxiv_id: string; doi: string; folders: string[]; tags: string[]; added_at: number; has_pdf: boolean;
  bib_status: "dblp" | "doi" | "arxiv" | "manual" | "unresolved"; bib_key: string;
  is_preprint: boolean; has_upgrade: boolean; has_candidate: boolean;
};
export type DblpHit = { key: string; title: string; venue: string; year: string; score?: number; jev_p?: number };
export type Paper = Omit<PaperSummary, "bib_status" | "bib_key" | "is_preprint" | "has_upgrade" | "has_candidate"> & {
  abstract: string; url: string;
  bib: { raw: string; status: PaperSummary["bib_status"]; source_url: string; is_preprint: boolean;
         key?: string; candidate?: DblpHit | null; upgrade?: DblpHit | null; checked_at: number;
         history?: { raw: string; status: string; source_url: string; replaced_at: number }[];
         key_history?: { from: string; to: string; at: number }[] };
};
export type AIText = { text: string; provider: string; at?: number };
export type Highlight = { id: string; text: string; category: string; page: number; color?: string; note?: string; mine?: boolean };
export type ChatMsg = { role: "user" | "assistant"; content: string; provider?: string; routed?: string | null; has_image?: boolean };
export type Chat = { id: string; title: string; messages: ChatMsg[] };

const LS_SERVER = "folio.server";
const LS_TOKEN = "folio.token";

export const conn = {
  get server() { return (localStorage.getItem(LS_SERVER) || "").replace(/\/$/, ""); },
  set server(v: string) { localStorage.setItem(LS_SERVER, v.trim()); },
  get token() { return localStorage.getItem(LS_TOKEN) || ""; },
  set token(v: string) { localStorage.setItem(LS_TOKEN, v.trim()); },
};

function url(path: string) { return conn.server + path; }

export function withToken(path: string) {
  const u = url(path);
  return conn.token ? u + (u.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(conn.token) : u;
}

async function req<T>(method: string, path: string, body?: unknown, raw = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (conn.token) headers["x-folio-token"] = conn.token;
  let b: BodyInit | undefined;
  if (body instanceof FormData) b = body;
  else if (body !== undefined) { headers["content-type"] = "application/json"; b = JSON.stringify(body); }
  const r = await fetch(url(path), { method, headers, body: b });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { const j = await r.json(); msg = j.detail || msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return (raw ? r.text() : r.json()) as Promise<T>;
}

export const api = {
  health: () => req<{ ok: boolean; library: string; version: string }>("GET", "/api/health"),
  folders: () => req<Folder[]>("GET", "/api/folders"),
  createFolder: (name: string, parent: string | null) => req<Folder>("POST", "/api/folders", { name, parent }),
  updateFolder: (id: string, patch: Partial<Folder>) => req<Folder>("PATCH", `/api/folders/${id}`, patch),
  deleteFolder: (id: string) => req("DELETE", `/api/folders/${id}`),
  papers: (p: { folder?: string | null; q?: string; unfiled?: boolean }) => {
    const s = new URLSearchParams();
    if (p.folder) s.set("folder", p.folder);
    if (p.q) s.set("q", p.q);
    if (p.unfiled) s.set("unfiled", "true");
    return req<PaperSummary[]>("GET", "/api/papers?" + s.toString());
  },
  paper: (id: string) => req<Paper>("GET", `/api/papers/${id}`),
  patchPaper: (id: string, patch: Partial<Paper>) => req<Paper>("PATCH", `/api/papers/${id}`, patch),
  deletePaper: (id: string) => req("DELETE", `/api/papers/${id}`),
  importQuery: (query: string, folder: string | null) => req<Paper & { duplicate?: boolean }>("POST", "/api/import", { query, folder }),
  upload: (file: File, folder: string | null) => {
    const fd = new FormData(); fd.append("file", file); if (folder) fd.append("folder", folder);
    return req<Paper & { duplicate?: boolean }>("POST", "/api/import/upload", fd);
  },
  attachPdf: (id: string, file: File) => { const fd = new FormData(); fd.append("file", file); return req<Paper>("POST", `/api/papers/${id}/pdf`, fd); },
  pdfUrl: (id: string) => withToken(`/api/papers/${id}/pdf`),
  resolveBib: (id: string) => req<Paper>("POST", `/api/papers/${id}/bib/resolve`),
  putBib: (id: string, raw: string, use_raw_key: boolean) => req<Paper>("PUT", `/api/papers/${id}/bib`, { raw, use_raw_key }),
  renameKey: (id: string, key: string) => req<Paper>("PUT", `/api/papers/${id}/bib/key`, { key }),
  checkUpgrade: (id: string) => req<Paper>("POST", `/api/papers/${id}/bib/check-upgrade`),
  acceptDblp: (id: string, key: string) => req<Paper>("POST", `/api/papers/${id}/bib/accept-dblp`, { key }),
  checkAllUpgrades: () => req<{ checked: number }>("POST", "/api/bib/check-upgrades"),
  exportUrl: (folder: string | null) => withToken("/api/export.bib" + (folder ? `?folder=${folder}` : "")),
  exportText: (folder: string | null) => req<string>("GET", "/api/export.bib" + (folder ? `?folder=${folder}` : ""), undefined, true),
  aiCached: (id: string) => req<{ summary3: AIText | null; summary: AIText | null; highlights: { items: Highlight[] } | null }>("GET", `/api/papers/${id}/ai`),
  ai: <T = AIText>(id: string, kind: string, body?: unknown, force = false) =>
    req<T>("POST", `/api/papers/${id}/ai/${kind}${force ? "?force=true" : ""}`, body ?? {}),
  annotations: (id: string) => req<{ items: Highlight[] }>("GET", `/api/papers/${id}/annotations`),
  saveAnnotations: (id: string, items: Highlight[]) => req("PUT", `/api/papers/${id}/annotations`, { items }),
  chats: (id: string) => req<Chat[]>("GET", `/api/papers/${id}/chats`),
  newChat: (id: string) => req<Chat>("POST", `/api/papers/${id}/chats`),
  deleteChat: (id: string, cid: string) => req("DELETE", `/api/papers/${id}/chats/${cid}`),
  sendChat: (id: string, cid: string, message: string, opts: { images?: string[]; quote?: string; page?: number } = {}) =>
    req<Chat>("POST", `/api/papers/${id}/chats/${cid}`, { message, ...opts }),
  settings: () => req<any>("GET", "/api/settings"),
  saveSettings: (s: any) => req<any>("PUT", "/api/settings", s),
};
