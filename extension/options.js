const $ = (id) => document.getElementById(id);
chrome.storage.sync.get({ server: "http://localhost:8765", token: "" }, (c) => { $("server").value = c.server; $("token").value = c.token; });
$("save").onclick = async () => {
  const server = $("server").value.trim().replace(/\/$/, ""), token = $("token").value.trim();
  await chrome.storage.sync.set({ server, token });
  try {
    const r = await fetch(server + "/api/health", { headers: token ? { "x-folio-token": token } : {} });
    $("msg").textContent = r.ok ? "저장됨 · 연결 확인 완료" : `저장됨 · 연결 실패 (${r.status})`;
  } catch (e) { $("msg").textContent = "저장됨 · 서버에 연결할 수 없음"; }
};
