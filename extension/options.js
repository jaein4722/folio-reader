const $ = (id) => document.getElementById(id);
chrome.storage.sync.get({ server: "http://localhost:8765", token: "" }, (c) => { $("server").value = c.server; $("token").value = c.token; });
$("save").onclick = async () => {
  const server = $("server").value.trim().replace(/\/$/, ""), token = $("token").value.trim();
  await chrome.storage.sync.set({ server, token });
  try {
    const r = await fetch(server + "/api/health", { headers: token ? { "x-snowlit-token": token } : {} });
    $("msg").textContent = r.ok ? chrome.i18n.getMessage("optionsSavedOk") : chrome.i18n.getMessage("optionsSavedFail", [String(r.status)]);
  } catch (e) { $("msg").textContent = chrome.i18n.getMessage("optionsSavedOffline"); }
};
