// Citation card: what a reference in the open paper points to, resolved with Folio's own
// bibliography engine, with copy / add-to-library / jump actions.
// Adapted from a colleague's private project (used with permission).
import { useEffect, useState } from "react";
import { api, RefEntry, RefLookup } from "./api";
import { copyText } from "./clipboard";

const cache = new Map<string, Promise<RefLookup>>();

/** The entry printed at a link target (page + position), or null when the target is not in the list. */
export function entryAt(entries: RefEntry[], page: number, x: number | null, y: number): RefEntry | null {
  let best: RefEntry | null = null, dist = Infinity;
  for (const e of entries) {
    if (e.page !== page) continue;
    const [ex, ey, ew, eh] = e.rect;
    if (ey + eh < y - 0.004) continue;                       // entry ends above the target
    if (x !== null && (x < ex - 0.06 || x > ex + ew + 0.02)) continue;  // other column
    const d = Math.max(0, ey - y);
    if (d < 0.06 && d < dist) { best = e; dist = d; }
  }
  return best;
}

export default function CitationCard({ paperId, entry, at, onClose, onJump, onOpen }: {
  paperId: string; entry: RefEntry; at: { x: number; y: number }; onClose: () => void;
  onJump: (e: RefEntry) => void; onOpen: (id: string) => void;
}) {
  const [look, setLook] = useState<RefLookup | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const key = `${paperId}:${entry.i}`;
    if (!cache.has(key)) cache.set(key, api.lookupReference(paperId, entry.i));
    let alive = true;
    cache.get(key)!.then((r) => alive && setLook(r)).catch((e) => { cache.delete(key); alive && setErr(e.message); });
    return () => { alive = false; };
  }, [paperId, entry.i]);

  const rec = look?.record;
  const venue = rec ? (rec.booktitle || rec.journal || (look?.is_preprint ? "arXiv" : "")) : "";
  const add = async () => {
    setBusy(true); setMsg("");
    try {
      const p = await api.addReference(paperId, entry.i);
      cache.delete(`${paperId}:${entry.i}`);
      setLook((l) => (l ? { ...l, in_library: p.id } : l));
      setMsg(p.duplicate ? "이미 라이브러리에 있어요." : "라이브러리에 넣었어요.");
    } catch (e: any) { setMsg(e.message); } finally { setBusy(false); }
  };
  const left = Math.max(8, Math.min(innerWidth - 440, at.x - 40)), top = Math.min(innerHeight - 260, at.y + 14);
  return (
    <div className="card-float citecard" style={{ left, top }} onMouseDown={(e) => e.stopPropagation()}>
      <div className="row between"><b>{entry.number ? `[${entry.number}] ` : ""}참고문헌</b>
        <button className="link" onClick={onClose}>닫기</button></div>
      {!look && !err && <p className="hint"><span className="spin" /> 서지 정보를 찾는 중… (DBLP · Crossref · arXiv)</p>}
      {err && <div className="notice warn">{err}</div>}
      {look && rec && <div className="cite-rec">
        <div className="cite-title">{rec.title}</div>
        <div className="muted">{(rec.authors || []).slice(0, 4).join(", ")}{(rec.authors || []).length > 4 ? " 외" : ""}</div>
        <div className="muted">{venue}{venue && rec.year ? " · " : ""}{rec.year}{" "}
          <span className={"badge " + (look.is_preprint ? "pre" : "ok")}>{look.is_preprint ? "프리프린트" : look.status === "doi" ? "DOI 확인" : "DBLP 확인"}</span></div>
      </div>}
      {look && !rec && <p className="hint">어느 출처에서도 이 항목을 확인하지 못했어요. 아래는 논문에 인쇄된 그대로예요.</p>}
      <details className="cite-printed" open={!!look && !rec}><summary className="hint">논문에 인쇄된 항목</summary><p>{entry.text}</p></details>
      {look && !!look.notes?.length && <div className="notice soft">일부 출처 확인 실패: {look.notes.join("; ")}</div>}
      <div className="row wrap">
        {look?.bibtex && <button onClick={async () => setMsg((await copyText(look.bibtex!)) === "copied" ? "BibTeX를 복사했어요." : "열린 창에서 복사하세요.")}>BibTeX 복사</button>}
        {look?.in_library
          ? <button className="ghost" onClick={() => onOpen(look.in_library!)}>라이브러리에서 열기</button>
          : look?.found && <button className="ghost" disabled={busy} onClick={add}>{busy ? "넣는 중…" : "라이브러리에 추가"}</button>}
        <button className="ghost" onClick={() => onJump(entry)}>참고문헌 위치로</button>
      </div>
      {msg && <small className="muted">{msg}</small>}
    </div>
  );
}
