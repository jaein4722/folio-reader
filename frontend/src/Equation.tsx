// Captured region -> LaTeX: recognise with the "equation" AI, edit, preview, copy.
// Adapted from a colleague's private project (used with permission).
import { useEffect, useState } from "react";
import { api } from "./api";
import { copyText } from "./clipboard";
import Markdown from "./Markdown";
import type { Capture } from "./PdfView";

type Result = { latex: string; cached?: boolean; provider?: string };

export default function EquationDialog({ paperId, cap, onClose }: { paperId: string; cap: Capture; onClose: () => void }) {
  const [latex, setLatex] = useState("");
  const [status, setStatus] = useState("수식을 읽는 중…");
  const [busy, setBusy] = useState(true);
  const [edited, setEdited] = useState(false);

  const recognise = async (force = false) => {
    setBusy(true); setStatus(force ? "다시 읽는 중…" : "수식을 읽는 중…");
    try {
      const r = await api.ai<Result>(paperId, "equation", { image: cap.image, page: cap.page, rect: cap.frac }, force);
      setLatex(r.latex); setEdited(false);
      setStatus(r.cached ? "저장된 결과예요. 원문과 대조한 뒤 복사하세요." : "원문과 대조하고, 필요하면 고친 뒤 복사하세요.");
    } catch (e: any) { setStatus(e.message + " (이미지를 읽을 수 있는 모델인지 설정에서 확인하세요)"); }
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
    setStatus(how === "copied" ? "LaTeX를 복사했어요." : "열린 창에서 직접 복사하세요.");
    if (edited) {
      api.ai(paperId, "equation-save", { page: cap.page, rect: cap.frac, latex }).then(() => setEdited(false)).catch(() => {});
    }
  };

  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal eqdialog">
        <div className="row between"><b>{cap.page}쪽 수식{cap.label ? ` ${cap.label}` : ""} → LaTeX</b><button className="ghost" onClick={onClose}>✕</button></div>
        <img className="eq-src" src={"data:image/png;base64," + cap.image} alt="선택한 수식" />
        <label>LaTeX <small>고친 내용은 복사할 때 저장돼요</small>
          <textarea value={latex} spellCheck={false} rows={4} disabled={busy}
            onChange={(e) => { setLatex(e.target.value); setEdited(true); }} /></label>
        {latex.trim() && <div className="eq-preview"><Markdown text={`$$\n${latex.trim()}\n$$`} /></div>}
        <div className="row between">
          <small className="muted">{busy ? <><span className="spin" /> {status}</> : status}</small>
          <span className="row">
            <button className="ghost" disabled={busy} onClick={() => recognise(true)}>다시 인식</button>
            <button disabled={busy || !latex.trim()} onClick={copy}>LaTeX 복사</button>
          </span>
        </div>
      </div>
    </div>
  );
}
