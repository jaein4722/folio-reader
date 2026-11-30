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
  $("msg").innerHTML = `<span class="err">서버(${conf.server})에 연결할 수 없습니다: ${e.message}</span>`;
}

$("folder").onchange = () => chrome.storage.sync.set({ folder: $("folder").value });
$("lib").onclick = () => chrome.tabs.create({ url: conf.server + "/" });
$("go").onclick = async () => {
  $("go").disabled = true; $("msg").textContent = "가져오는 중… (서지 정보 확인까지 몇 초 걸려요)";
  try {
    const p = await importUrl(url, $("folder").value);
    $("msg").textContent = p.duplicate ? "이미 있는 논문입니다. 여는 중…" : "완료. 여는 중…";
    await openPaper(p.id);
    window.close();
  } catch (e) {
    $("msg").innerHTML = `<span class="err">${e.message}</span>`;
    $("go").disabled = false;
  }
};
