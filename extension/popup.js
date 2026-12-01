import { folders, getConf, importUrl, openPaper, realUrl } from "./common.js";

const $ = (id) => document.getElementById(id);
const conf = await getConf();
const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
const url = realUrl(tab?.url || "");
$("url").textContent = url;

try {
  const fs = await folders(conf);
  const byId = Object.fromEntries(fs.map((f) => [f.id, f]));
  const path = (f) => { const p = [f.name]; let x = f.parent; let g = 0; while (x && byId[x] && g++ < 20) { p.unshift(byId[x].name); x = byId[x].parent; } return p.join(" / "); };
  fs.map((f) => [path(f), f.id]).sort((a, b) => a[0].localeCompare(b[0])).forEach(([label, id]) => {
    const o = document.createElement("option"); o.value = id; o.textContent = label; $("folder").appendChild(o);
  });
  $("folder").value = conf.folder || "";
} catch (e) {
  const err = document.createElement("span");
  err.className = "err";
  err.textContent = chrome.i18n.getMessage("popupNoServer", [conf.server, e.message]);
  $("msg").replaceChildren(err);
}

$("folder").onchange = () => chrome.storage.sync.set({ folder: $("folder").value });
$("lib").onclick = () => chrome.tabs.create({ url: conf.server + "/" });
$("go").onclick = async () => {
  $("go").disabled = true; $("msg").textContent = chrome.i18n.getMessage("popupImporting");
  try {
    const p = await importUrl(url, $("folder").value);
    $("msg").textContent = chrome.i18n.getMessage(p.duplicate ? "popupDuplicate" : "popupDone");
    await openPaper(p.id);
    window.close();
  } catch (e) {
    const err = document.createElement("span");
    err.className = "err";
    err.textContent = e.message;
    $("msg").replaceChildren(err);
    $("go").disabled = false;
  }
};
