// Captured region -> LaTeX: recognise with the "equation" AI, edit, preview, copy.
// Adapted from a colleague's private project (used with permission).
import { useEffect, useState } from "react";
import { api } from "./api";
import { copyText } from "./clipboard";
import { t } from "./i18n";
import Markdown from "./Markdown";
import type { Capture } from "./PdfView";

type Result = { latex: string; cached?: boolean; provider?: string };

export default function EquationDialog({ paperId, cap, onClose }: { paperId: string; cap: Capture; onClose: () => void }) {
  const [latex, setLatex] = useState("");
  const [status, setStatus] = useState(t("eq.reading"));
  const [busy, setBusy] = useState(true);
  const [edited, setEdited] = useState(false);

  const recognise = async (force = false) => {
    setBusy(true); setStatus(t(force ? "eq.rereading" : "eq.reading"));
    try {
      const r = await api.ai<Result>(paperId, "equation", { image: cap.image, page: cap.page, rect: cap.frac }, force);
      setLatex(r.latex); setEdited(false);
      setStatus(t(r.cached ? "eq.cached" : "eq.check"));
    } catch (e: any) { setStatus(t("eq.error", { message: e.message })); }
    finally { setBusy(false); }
  };
  useEffect(() => { recognise(); }, [cap.image]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  const copy = async () => {
    const how = await copyText(latex.trim());
    setStatus(t(how === "copied" ? "eq.copied" : "eq.copyManually"));
    if (edited) {
      api.ai(paperId, "equation-save", { page: cap.page, rect: cap.frac, latex }).then(() => setEdited(false)).catch(() => {});
    }
  };

  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal eqdialog">
        <div className="row between"><b>{cap.label ? t("eq.titleNumbered", { page: cap.page, label: cap.label }) : t("eq.title", { page: cap.page })}</b><button className="ghost" onClick={onClose}>✕</button></div>
        <img className="eq-src" src={"data:image/png;base64," + cap.image} alt={t("eq.imageAlt")} />
        <label>LaTeX <small>{t("eq.savedOnCopy")}</small>
          <textarea value={latex} spellCheck={false} rows={4} disabled={busy}
            onChange={(e) => { setLatex(e.target.value); setEdited(true); }} /></label>
        {latex.trim() && <div className="eq-preview"><Markdown text={`$$\n${latex.trim()}\n$$`} /></div>}
        <div className="row between">
          <small className="muted">{busy ? <><span className="spin" /> {status}</> : status}</small>
          <span className="row">
            <button className="ghost" disabled={busy} onClick={() => recognise(true)}>{t("eq.retry")}</button>
            <button disabled={busy || !latex.trim()} onClick={copy}>{t("eq.copy")}</button>
          </span>
        </div>
      </div>
    </div>
  );
}
