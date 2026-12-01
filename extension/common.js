// Shared helpers for popup + background.
export async function getConf() {
  const c = await chrome.storage.sync.get({ server: "http://localhost:8765", token: "", folder: "" });
  c.server = c.server.replace(/\/$/, "");
  return c;
}

async function call(conf, method, path, body) {
  const headers = { "x-snowlit-lang": chrome.i18n.getUILanguage() };  // server messages in the browser's language
  if (conf.token) headers["x-snowlit-token"] = conf.token;
  let b = body;
  if (body && !(body instanceof FormData)) { headers["content-type"] = "application/json"; b = JSON.stringify(body); }
  const r = await fetch(conf.server + path, { method, headers, body: b });
  if (!r.ok) {
    let msg = r.status + "";
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}

export const folders = (conf) => call(conf, "GET", "/api/folders");

const isQueryable = (u) => /arxiv\.org\/(abs|pdf)\//i.test(u) || /(doi\.org\/|\b10\.\d{4,9}\/)/i.test(u);

/**
 * Import a URL. arXiv / DOI links are resolved by the server. Anything else is
 * downloaded *here, in your browser* (so institutional logins / proxies work)
 * and uploaded as a PDF.
 */
export async function importUrl(url, folder) {
  const conf = await getConf();
  folder = folder ?? conf.folder ?? "";
  if (isQueryable(url)) {
    return call(conf, "POST", "/api/import", { query: url, folder: folder || null });
  }
  const r = await fetch(url, { credentials: "include" });
  const blob = await r.blob();
  const head = new Uint8Array(await blob.slice(0, 4).arrayBuffer());
  if (String.fromCharCode(...head) !== "%PDF") {
    throw new Error(chrome.i18n.getMessage("notPdf"));
  }
  const fd = new FormData();
  const name = decodeURIComponent((new URL(url).pathname.split("/").pop() || "paper")).replace(/[^\w.\-]/g, "_");
  fd.append("file", new File([blob], name.endsWith(".pdf") ? name : name + ".pdf", { type: "application/pdf" }));
  if (folder) fd.append("folder", folder);
  return call(conf, "POST", "/api/import/upload", fd);
}

export async function openPaper(id) {
  const conf = await getConf();
  const t = conf.token ? `?token=${encodeURIComponent(conf.token)}` : "";
  // token in the URL hash is not sent to the server; the web app reads it on first load
  await chrome.tabs.create({ url: `${conf.server}/#/paper/${id}${t}` });
}

/** Chrome's built-in PDF viewer wraps file URLs; unwrap to the real PDF URL. */
export function realUrl(u) {
  try {
    const x = new URL(u);
    if (x.protocol === "chrome-extension:" && x.searchParams.get("file")) return x.searchParams.get("file");
  } catch {}
  return u;
}
