// Fill elements that carry a data-i18n attribute (a message name) from _locales/<lang>/messages.json (Chrome's own i18n).
document.documentElement.lang = chrome.i18n.getUILanguage();
for (const el of document.querySelectorAll("[data-i18n]")) {
  el.textContent = chrome.i18n.getMessage(el.dataset.i18n);
}
