import { importUrl, openPaper, realUrl } from "./common.js";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({ id: "snowlit-link", title: chrome.i18n.getMessage("actionTitle"), contexts: ["link"] });
  chrome.contextMenus.create({ id: "snowlit-page", title: chrome.i18n.getMessage("menuPage"), contexts: ["page"] });
});

async function run(url, tabId) {
  try {
    chrome.action.setBadgeText({ text: "…", tabId });
    const p = await importUrl(realUrl(url));
    chrome.action.setBadgeText({ text: "", tabId });
    await openPaper(p.id);
  } catch (e) {
    chrome.action.setBadgeText({ text: "!", tabId });
    chrome.action.setTitle({ title: chrome.i18n.getMessage("errorTitle", [e.message]), tabId });
  }
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  run(info.menuItemId === "snowlit-link" ? info.linkUrl : (info.pageUrl || tab.url), tab?.id);
});

chrome.commands.onCommand.addListener(async (cmd) => {
  if (cmd !== "import-current") return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.url) run(tab.url, tab.id);
});
