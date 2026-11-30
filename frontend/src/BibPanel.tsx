import { useEffect, useRef, useState } from "react";
import { api, DblpHit, Paper } from "./api";
import { copyText } from "./clipboard";

const LABEL: Record<string, [string, string]> = {
  dblp: ["DBLP 확인", "ok"],
  doi: ["DOI 확인", "ok"],
  arxiv: ["arXiv", "pre"],
  manual: ["직접 입력", "manual"],
  unresolved: ["서지 미확인", "warn"],
};

export function BibBadge({ status, preprint }: { status: string; preprint?: boolean }) {
  const [label, cls] = LABEL[status] || LABEL.unresolved;
  if (status === "dblp" && preprint) return <span className="badge pre">DBLP · 프리프린트</span>;
  return <span className={"badge " + cls}>{label}</span>;
}

export const PRESETS: [string, string, string][] = [
  ["compact", "Compact", "필수 필드 + 쪽수·권호. DOI/URL은 학회·쪽수만으로 논문을 특정할 수 없을 때만"],
  ["standard", "Standard", "Compact + DOI (DOI가 없으면 URL), LNCS 같은 시리즈"],
  ["extended", "Extended", "확인된 필드 전부: URL, 출판사, 시리즈, 편집자, ISBN"],
  ["custom", "Custom", "설정에서 고른 필드"],
];

/** Toolbar action: copy this paper's BibTeX in a preset (remembered per browser). */
export function CopyBibButton({ paper }: { paper: Paper }) {
  const [preset, setPreset] = useState(() => { try { return localStorage.getItem("folio.copyPreset") || ""; } catch { return ""; } });
  const [done, setDone] = useState("");
  const timer = useRef<number>();
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const flash = (msg: string) => { setDone(msg); window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setDone(""), 1600); };
  const b = paper.bib;
  const copy = async () => {
    try {
      const how = await copyText(api.bibText(paper.id, preset || undefined));
      const name = PRESETS.find((p) => p[0] === preset)?.[1] || "기본 프리셋";
      flash(how === "manual" ? "직접 복사하세요" : b.generated ? `복사됨 · ${name}` : "복사됨 (직접 입력한 항목)");
    } catch { flash("BibTeX를 받지 못했어요"); }
  };
  const tip = !b.raw ? "서지 정보가 아직 없어요" : b.is_preprint ? "프리프린트예요 (출판본을 찾지 못했어요 — 없다는 뜻은 아니에요)" : `${b.key} · 출판본`;
  return (
    <span className="copybib" title={tip}>
      <button disabled={!b.raw} onClick={copy}>{done || "BibTeX 복사"}{b.is_preprint && !done ? " · 프리프린트" : ""}</button>
      <select value={preset} onChange={(e) => { setPreset(e.target.value); try { localStorage.setItem("folio.copyPreset", e.target.value); } catch { /* private mode */ } }} title="복사할 형식">
        <option value="">기본</option>
        {PRESETS.map(([k, l, d]) => <option key={k} value={k} title={d}>{l}</option>)}
      </select>
    </span>
  );
}

function HitCard({ hit, action, onAccept, busy }: { hit: DblpHit; action: string; onAccept: () => void; busy: boolean }) {
  return (
    <div className="hit">
      <div className="hit-t">{hit.title}</div>
      <div className="hit-m">{hit.venue} {hit.year}
        {hit.score !== undefined && <> · 제목 유사도 {(hit.score * 100).toFixed(0)}%</>}
        {hit.jev_p !== undefined && <> · Jev 동일 논문 확률 {(hit.jev_p * 100).toFixed(0)}%</>}
      </div>
      <div className="row">
        <a href={`https://dblp.org/rec/${hit.key}`} target="_blank" rel="noreferrer">DBLP에서 보기</a>
        <button onClick={onAccept} disabled={busy}>{action}</button>
      </div>
    </div>
  );
}

export default function BibPanel({ paper, onChange }: { paper: Paper; onChange: (p: Paper) => void }) {
  const [raw, setRaw] = useState(paper.bib.raw);
  const [editing, setEditing] = useState(false);
  const [useRawKey, setUseRawKey] = useState(false);
  const [showHist, setShowHist] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => { setRaw(paper.bib.raw); }, [paper.bib.raw]);

  const run = async (label: string, fn: () => Promise<Paper>) => {
    setBusy(label); setErr("");
    try { onChange(await fn()); } catch (e: any) { setErr(e.message); } finally { setBusy(""); }
  };
  const b = paper.bib;
  return (
    <div className="bibpanel">
      <div className="row between">
        <div><BibBadge status={b.status} preprint={b.is_preprint} /> {b.key && <code className="key">{b.key}</code>}</div>
        {b.source_url && <a href={b.source_url} target="_blank" rel="noreferrer">출처</a>}
      </div>
      <p className="hint">
        {b.status === "dblp" && !b.is_preprint && "DBLP의 서지 정보로 만든 BibTeX입니다."}
        {b.status === "dblp" && b.is_preprint && "DBLP에 arXiv(CoRR) 판만 있습니다. 학회·저널 판이 생기면 바꿀 수 있습니다."}
        {b.status === "doi" && "DBLP에 없어 출판사가 등록한 DOI 정보(Crossref)로 만든 BibTeX입니다."}
        {b.status === "arxiv" && "arXiv 정보로 만든 프리프린트 BibTeX입니다. 출판본이 있는지 확인해 보세요."}
        {b.generated && " 모든 항목을 같은 형식으로 만들어요. 넣을 필드는 설정에서 고를 수 있어요."}
        {b.status === "manual" && "직접 입력한 BibTeX입니다 (자동 검증되지 않음)."}
        {b.status === "unresolved" && "아직 확인된 서지 정보가 없습니다. 제목·arXiv ID·DOI를 고친 뒤 다시 찾거나, BibTeX를 직접 붙여넣으세요."}
      </p>

      {b.lookup_error && <div className="notice warn">일부 출처를 확인하지 못했어요: {b.lookup_error}</div>}
      {!!b.render_warnings?.length && <div className="notice soft">Classic BibTeX 표기로 바꿀 수 없는 문자가 그대로 남아 있어요: {b.render_warnings.join(" ")} — pdfLaTeX에서 깨질 수 있어요(XeLaTeX·LuaLaTeX·biblatex는 괜찮아요).</div>}
      {b.upgrade_error && <div className="notice warn">출판본 확인 실패(출판본이 없다는 뜻은 아니에요): {b.upgrade_error}</div>}
      {b.upgrade && <><h4>출판본을 찾았습니다</h4>
        <HitCard hit={b.upgrade} action="이 판으로 교체" busy={!!busy} onAccept={() => run("교체 중…", () => api.acceptDblp(paper.id, b.upgrade!.key))} /></>}
      {b.candidate && <><h4>비슷한 후보 (자동 채택 안 함)</h4>
        {(b.candidate as any).reason === "author_mismatch" && <p className="hint">제목은 같지만 첫 저자가 이 논문의 저자와 달라서(또는 저자 정보가 없어서) 자동으로 고르지 않았어요. 같은 논문이 맞으면 눌러 주세요.</p>}
        <HitCard hit={b.candidate} action="같은 논문 맞음" busy={!!busy} onAccept={() => run("적용 중…", () => api.acceptDblp(paper.id, b.candidate!.key))} /></>}

      {!!b.alternates?.length && <><h4>다른 출판본</h4>
        {b.alternates.map((a) => <HitCard key={a.key} hit={a} action="이 판으로 바꾸기" busy={!!busy}
          onAccept={() => run("교체 중…", () => api.acceptDblp(paper.id, a.key))} />)}</>}

      {editing ? (
        <>
          <textarea className="bibedit" value={raw} onChange={(e) => setRaw(e.target.value)} spellCheck={false} />
          <label className="check"><input type="checkbox" checked={useRawKey} onChange={(e) => setUseRawKey(e.target.checked)} /> 붙여넣은 BibTeX의 인용 키 사용 {b.key && <small className="muted">(해제하면 현재 키 <code>{b.key}</code> 유지)</small>}</label>
          <div className="row">
            <button onClick={() => run("저장 중…", () => api.putBib(paper.id, raw, useRawKey)).then(() => setEditing(false))} disabled={!!busy}>저장</button>
            <button className="ghost" onClick={() => { setRaw(b.raw); setEditing(false); }}>취소</button>
          </div>
        </>
      ) : (
        <pre className="bibraw">{b.raw || "(BibTeX 없음)"}</pre>
      )}
      <div className="row wrap">
        {b.raw && <button onClick={async () => { if (await copyText(b.raw) === "copied") { setCopied(true); setTimeout(() => setCopied(false), 1200); } }}>{copied ? "복사됨" : "복사"}</button>}
        {b.key && <button className="ghost" onClick={() => copyText(`\\cite{${b.key}}`)}>\cite 복사</button>}
        {b.key && <button className="ghost" onClick={() => {
          const k = prompt(`새 인용 키를 입력하세요.\n\n주의: 원고에서 \\cite{${b.key}}를 쓰고 있다면 직접 바꿔야 합니다. 서지를 다시 찾거나 출판본으로 바꿀 때는 키가 바뀌지 않습니다.`, b.key);
          if (k && k !== b.key) run("키 변경 중…", () => api.renameKey(paper.id, k));
        }}>키 변경</button>}
        <button className="ghost" onClick={() => run("서지 정보를 찾는 중…", () => api.resolveBib(paper.id))} disabled={!!busy}>다시 찾기</button>
        {b.is_preprint && <button className="ghost" onClick={() => run("출판본 확인 중…", () => api.checkUpgrade(paper.id))} disabled={!!busy}>출판본 확인</button>}
        {!editing && <button className="ghost" onClick={() => setEditing(true)}>직접 편집</button>}
      </div>
      {(busy || err) && <div className={"notice" + (err ? " warn" : "")}>{busy && <span className="spin" />} {busy || err}</div>}

      {!!(b.history?.length || b.key_history?.length) && <>
        <button className="link" onClick={() => setShowHist(!showHist)}>이전 기록 {showHist ? "숨기기" : `보기 (${(b.history?.length || 0) + (b.key_history?.length || 0)})`}</button>
        {showHist && <div className="history">
          {b.key_history?.slice().reverse().map((h, i) => <div key={"k" + i} className="hint">{new Date(h.at * 1000).toLocaleString()} · 키 변경 <code>{h.from}</code> → <code>{h.to}</code></div>)}
          {b.history?.slice().reverse().map((h, i) => (
            <details key={i}><summary className="hint">{new Date(h.replaced_at * 1000).toLocaleString()} 교체됨 · {LABEL[h.status]?.[0] || h.status}</summary>
              <pre className="bibraw">{h.raw}</pre></details>
          ))}
        </div>}
      </>}

      <MetaEditor paper={paper} onChange={onChange} />
    </div>
  );
}

function MetaEditor({ paper, onChange }: { paper: Paper; onChange: (p: Paper) => void }) {
  const [open, setOpen] = useState(false);
  const [m, setM] = useState({ title: paper.title, arxiv_id: paper.arxiv_id, doi: paper.doi });
  useEffect(() => setM({ title: paper.title, arxiv_id: paper.arxiv_id, doi: paper.doi }), [paper.id, paper.title]);
  if (!open) return <button className="link" onClick={() => setOpen(true)}>검색용 정보(제목·arXiv·DOI) 고치기</button>;
  return (
    <div className="metaedit">
      <label>제목<input value={m.title} onChange={(e) => setM({ ...m, title: e.target.value })} /></label>
      <label>arXiv ID<input value={m.arxiv_id} onChange={(e) => setM({ ...m, arxiv_id: e.target.value })} /></label>
      <label>DOI<input value={m.doi} onChange={(e) => setM({ ...m, doi: e.target.value })} /></label>
      <div className="row">
        <button onClick={async () => { await api.patchPaper(paper.id, m); onChange(await api.resolveBib(paper.id)); setOpen(false); }}>저장 후 다시 찾기</button>
        <button className="ghost" onClick={() => setOpen(false)}>닫기</button>
      </div>
    </div>
  );
}
