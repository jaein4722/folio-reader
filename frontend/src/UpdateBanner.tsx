import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { CHECK_NOW, inDesktopApp, updates, type UpdateInfo } from "./desktop";
import { t } from "./i18n";

const DAY = 24 * 60 * 60 * 1000;

// Desktop app only: a new version is downloaded in the background, then offered as "restart to update".
// Copies that can't replace themselves (.deb, the Windows portable zip) get a link to the release instead.
export default function UpdateBanner() {
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  const [state, setState] = useState<"idle" | "ready" | "notice" | "installing" | "failed">("idle");
  const [error, setError] = useState("");
  const [hidden, setHidden] = useState(false);
  const busy = useRef(false);

  const run = async (manual = false) => {
    if (busy.current) return;
    busy.current = true;
    try {
      const u = await updates.check();
      setInfo(u);
      if (!u.available) return;
      if (manual) setHidden(false);
      if (!u.can_install) { setState("notice"); return; }
      await updates.download();
      setState("ready");
    } catch (e: any) {
      console.warn("update check failed:", e);  // automatic checks fail quietly
      if (manual) { setError(String(e?.message || e)); setState("failed"); setHidden(false); }  // "check now" says why
    } finally {
      busy.current = false;
    }
  };

  useEffect(() => {
    if (!inDesktopApp) return;
    let timer: number | undefined;
    api.settings().then((s) => {
      if (s.update_check === false) return;
      run();
      timer = window.setInterval(run, DAY);
    }).catch(() => {});
    const now = () => run(true);
    addEventListener(CHECK_NOW, now);
    return () => { window.clearInterval(timer); removeEventListener(CHECK_NOW, now); };
  }, []);

  if (!inDesktopApp || hidden || !info || state === "idle" || (!info.available && state !== "failed")) return null;
  const restart = async () => {
    setState("installing");
    try { await updates.install(); } catch (e: any) { setError(String(e?.message || e)); setState("failed"); }
  };
  return (
    <div className="update-banner" role="status">
      {state === "notice" && <span>{t("update.available", { version: info.version || "" })}</span>}
      {state === "ready" && <span>{t("update.ready", { version: info.version || "" })}</span>}
      {state === "installing" && <span><span className="spin" /> {t("update.installing")}</span>}
      {state === "failed" && <span className="err">{t("update.failed", { message: error })}</span>}
      <a href={info.page} target="_blank" rel="noreferrer">{t("update.notes")}</a>
      {state === "ready" && <button onClick={restart}>{t("update.restart")}</button>}
      {state === "notice" && <a className="btn" href={info.page} target="_blank" rel="noreferrer">{t("update.download")}</a>}
      {state !== "installing" && <button className="ghost" onClick={() => setHidden(true)}>{t("update.later")}</button>}
    </div>
  );
}
