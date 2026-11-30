import { importUrl, openPaper, realUrl } from "./common.js";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "folio-link", title: "Folio로 가져오기", contexts: ["link"] });
  chrome.contextMenus.create({ id: "folio-page", title: "이 페이지를 Folio로 가져오기", contexts: ["page"] });
});

async function run(url, tabId) {
  try {
    chrome.action.setBadgeText({ text: "…", tabId });
    const p = await importUrl(realUrl(url));
    chrome.action.setBadgeText({ text: "", tabId });
    await openPaper(p.id);
  } catch (e) {
    chrome.action.setBadgeText({ text: "!", tabId });
    chrome.action.setTitle({ title: "Folio 오류: " + e.message, tabId });
  }
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  run(info.menuItemId === "folio-link" ? info.linkUrl : (info.pageUrl || tab.url), tab?.id);
});

chrome.commands.onCommand.addListener(async (cmd) => {
  if (cmd !== "import-current") return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.url) run(tab.url, tab.id);
});
