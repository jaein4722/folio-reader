// Copy that works where the async Clipboard API is blocked (embedded views, http on a LAN host,
// permission policies). Order: Clipboard API -> execCommand("copy") -> a dialog with the text selected.
import { t } from "./i18n";

function legacyCopy(text: string): boolean {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0";
  document.body.appendChild(ta);
  const prev = document.activeElement as HTMLElement | null;
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  prev?.focus?.();
  return ok;
}

function manualCopy(text: string) {
  const bg = document.createElement("div");
  bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal copybox"><div class="row between"><b></b><button class="ghost">✕</button></div>
    <p class="hint"></p><textarea readonly spellcheck="false"></textarea></div>`;
  bg.querySelector("b")!.textContent = t("clip.title");
  bg.querySelector("p")!.textContent = t("clip.hint");
  const ta = bg.querySelector("textarea")!;
  ta.value = text;
  const close = () => bg.remove();
  bg.querySelector("button")!.addEventListener("click", close);
  bg.addEventListener("mousedown", (e) => { if (e.target === bg) close(); });
  ta.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  document.body.appendChild(bg);
  ta.focus();
  ta.select();
}

/** Copy `text` (or a promise of it, e.g. a fetch) while still inside the click. Returns how it went. */
export async function copyText(text: string | Promise<string>): Promise<"copied" | "manual"> {
  const promise = Promise.resolve(text);
  try {
    if (navigator.clipboard && "ClipboardItem" in window) {
      // Passing a promise keeps the click's permission across the fetch (Safari requires this form).
      const blob = promise.then((s) => new Blob([s], { type: "text/plain" }));
      await navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })]);
      return "copied";
    }
    await navigator.clipboard.writeText(await promise);
    return "copied";
  } catch {
    const s = await promise; // a failed fetch rejects here and reaches the caller
    if (legacyCopy(s)) return "copied";
    manualCopy(s);
    return "manual";
  }
}
