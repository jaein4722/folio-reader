import { useEffect, useMemo, useRef, useState } from "react";
import { api, Folder, PaperSummary } from "./api";
import { go } from "./main";
import { BibBadge } from "./BibPanel";
import { copyText } from "./clipboard";

type Sel = { kind: "all" } | { kind: "unfiled" } | { kind: "folder"; id: string };

function FolderNode({ f, all, sel, setSel, depth, onDropPaper, reload }: {
  f: Folder; all: Folder[]; sel: Sel; setSel: (s: Sel) => void; depth: number;
  onDropPaper: (pid: string, fid: string) => void; reload: () => void;
}) {
  const kids = all.filter((x) => x.parent === f.id).sort((a, b) => a.name.localeCompare(b.name));
  const [open, setOpen] = useState(true);
  const [over, setOver] = useState(false);
  const active = sel.kind === "folder" && sel.id === f.id;
  const rename = async () => {
    const n = prompt("폴더 이름", f.name);
    if (n && n !== f.name) { await api.updateFolder(f.id, { name: n }); reload(); }
  };
  const addSub = async () => {
    const n = prompt("하위 폴더 이름");
    if (n) { await api.createFolder(n, f.id); setOpen(true); reload(); }
  };
  const del = async () => {
    if (confirm(`'${f.name}' 폴더와 하위 폴더를 삭제할까요? (논문은 삭제되지 않습니다)`)) { await api.deleteFolder(f.id); setSel({ kind: "all" }); reload(); }
  };
  return (
    <>
      <div
        className={"folder" + (active ? " active" : "") + (over ? " over" : "")}
        style={{ paddingLeft: 10 + depth * 14 }}
        onClick={() => setSel({ kind: "folder", id: f.id })}
        onDragOver={(e) => { if (e.dataTransfer.types.includes("folio/paper") || e.dataTransfer.types.includes("folio/folder")) { e.preventDefault(); setOver(true); } }}
        onDragLeave={() => setOver(false)}
        onDrop={async (e) => {
          setOver(false);
          const pid = e.dataTransfer.getData("folio/paper");
          const fid = e.dataTransfer.getData("folio/folder");
          if (pid) onDropPaper(pid, f.id);
          if (fid && fid !== f.id) { try { await api.updateFolder(fid, { parent: f.id }); reload(); } catch (err: any) { alert(err.message); } }
        }}
        draggable
        onDragStart={(e) => e.dataTransfer.setData("folio/folder", f.id)}
      >
        <span className="twisty" onClick={(e) => { e.stopPropagation(); setOpen(!open); }}>{kids.length ? (open ? "▾" : "▸") : "·"}</span>
        <span className="fname">{f.name}</span>
        <span className="factions">
          <button title="하위 폴더" onClick={(e) => { e.stopPropagation(); addSub(); }}>＋</button>
          <button title="이름 변경" onClick={(e) => { e.stopPropagation(); rename(); }}>✎</button>
          <button title="삭제" onClick={(e) => { e.stopPropagation(); del(); }}>✕</button>
        </span>
      </div>
      {open && kids.map((k) => <FolderNode key={k.id} f={k} all={all} sel={sel} setSel={setSel} depth={depth + 1} onDropPaper={onDropPaper} reload={reload} />)}
    </>
  );
}

export default function Library({ onSettings }: { onSettings: () => void }) {
  const [folders, setFolders] = useState<Folder[]>([]);
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  const [sel, setSelRaw] = useState<Sel>(() => { try { return JSON.parse(sessionStorage.getItem("folio.sel") || "") } catch { return { kind: "all" } } });
  const setSel = (s: Sel) => { sessionStorage.setItem("folio.sel", JSON.stringify(s)); setSelRaw(s); };
  const [q, setQ] = useState("");
  const [imp, setImp] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [conn, setConn] = useState<"ok" | "down" | "?">("?");
  const fileRef = useRef<HTMLInputElement>(null);
  const curFolder = sel.kind === "folder" ? sel.id : null;

  const loadFolders = () => api.folders().then(setFolders);
  const loadPapers = () => api.papers({ folder: curFolder, q, unfiled: sel.kind === "unfiled" }).then(setPapers);
  const reload = () => { loadFolders(); loadPapers(); };

  useEffect(() => { api.health().then(() => setConn("ok")).catch(() => setConn("down")); loadFolders(); }, []);
  useEffect(() => { loadPapers().catch((e) => setErr(e.message)); }, [JSON.stringify(sel), q]);

  const roots = useMemo(() => folders.filter((f) => !f.parent || !folders.some((x) => x.id === f.parent)).sort((a, b) => a.name.localeCompare(b.name)), [folders]);
  const folderName = (id: string) => folders.find((f) => f.id === id)?.name;

  const doImport = async () => {
    if (!imp.trim()) return;
    setBusy("가져오는 중…"); setErr("");
    try {
      const p = await api.importQuery(imp.trim(), curFolder);
      setImp("");
      if (p.duplicate) setErr("이미 라이브러리에 있는 논문입니다 (현재 폴더에 추가했습니다).");
      reload();
    } catch (e: any) { setErr(e.message); } finally { setBusy(""); }
  };
  const doUpload = async (files: FileList | File[]) => {
    setErr("");
    for (const f of Array.from(files)) {
      if (!f.name.toLowerCase().endsWith(".pdf")) continue;
      setBusy(`업로드: ${f.name}`);
      try { await api.upload(f, curFolder); } catch (e: any) { setErr(`${f.name}: ${e.message}`); }
    }
    setBusy(""); reload();
  };
  const dropPaper = async (pid: string, fid: string) => {
    const p = papers.find((x) => x.id === pid);
    if (!p || p.folders.includes(fid)) return;
    await api.patchPaper(pid, { folders: [...p.folders, fid] });
    reload();
  };
  const removeFromFolder = async (p: PaperSummary) => {
    if (!curFolder) return;
    await api.patchPaper(p.id, { folders: p.folders.filter((f) => f !== curFolder) });
    reload();
  };
  const deletePaper = async (p: PaperSummary) => {
    if (confirm(`'${p.title || "제목 없음"}'을(를) 라이브러리에서 완전히 삭제할까요? PDF와 AI 결과도 지워지며 되돌릴 수 없습니다.`)) {
      await api.deletePaper(p.id); reload();
    }
  };
  const copyBib = async () => {
    const text = api.exportText(curFolder);
    try {
      const how = await copyText(text);
      const n = ((await text).match(/^@/gm) || []).length;
      setErr(how === "copied" ? `BibTeX ${n}개 항목을 클립보드에 복사했습니다.` : `BibTeX ${n}개 항목: 열린 창에서 직접 복사하세요.`);
    } catch (e: any) { setErr("BibTeX를 받지 못했습니다: " + e.message); }
  };

  const title = sel.kind === "all" ? "전체 논문" : sel.kind === "unfiled" ? "미분류" : folderName(sel.id) || "";
  const counts = {
    unresolved: papers.filter((p) => p.bib_status === "unresolved").length,
    preprint: papers.filter((p) => p.is_preprint).length,
  };

  return (
    <div className="lib"
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) e.preventDefault(); }}
      onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); doUpload(e.dataTransfer.files); } }}>
      <aside className="sidebar">
        <div className="brand"><span className="logo">F</span> Folio</div>
        <div className={"folder" + (sel.kind === "all" ? " active" : "")} onClick={() => setSel({ kind: "all" })}><span className="twisty">◎</span>전체 논문</div>
        <div className={"folder" + (sel.kind === "unfiled" ? " active" : "")} onClick={() => setSel({ kind: "unfiled" })}><span className="twisty">◌</span>미분류</div>
        <div className="side-h">폴더 <button onClick={async () => { const n = prompt("새 폴더 이름"); if (n) { await api.createFolder(n, null); loadFolders(); } }}>＋</button></div>
        <div className="tree"
          onDragOver={(e) => { if (e.dataTransfer.types.includes("folio/folder")) e.preventDefault(); }}
          onDrop={async (e) => { const fid = e.dataTransfer.getData("folio/folder"); if (fid && e.target === e.currentTarget) { await api.updateFolder(fid, { parent: null }); loadFolders(); } }}>
          {roots.map((f) => <FolderNode key={f.id} f={f} all={folders} sel={sel} setSel={setSel} depth={0} onDropPaper={dropPaper} reload={reload} />)}
          {!roots.length && <p className="hint">폴더를 만들고 논문을 끌어다 넣으세요.</p>}
        </div>
        <div className="side-foot">
          <span className={"dot " + conn} /> {conn === "ok" ? "서버 연결됨" : conn === "down" ? "서버 연결 안 됨" : "확인 중"}
          <button className="ghost" onClick={onSettings}>설정</button>
        </div>
      </aside>

      <main className="lib-main">
        <div className="toolbar">
          <input className="grow" placeholder="arXiv ID/URL, DOI, PDF 링크를 붙여넣고 Enter" value={imp}
            onChange={(e) => setImp(e.target.value)} onKeyDown={(e) => e.key === "Enter" && doImport()} />
          <button onClick={doImport} disabled={!!busy}>가져오기</button>
          <button onClick={() => fileRef.current?.click()} disabled={!!busy}>PDF 업로드</button>
          <input ref={fileRef} type="file" accept="application/pdf" multiple hidden onChange={(e) => e.target.files && doUpload(e.target.files)} />
        </div>
        <div className="list-head">
          <h2>{title} <small>{papers.length}편</small></h2>
          <input className="search" placeholder="제목·저자·학회·키 검색" value={q} onChange={(e) => setQ(e.target.value)} />
          <a className="btn" href={api.exportUrl(curFolder)} download>.bib 내보내기</a>
          <button onClick={copyBib}>BibTeX 복사</button>
        </div>
        {(busy || err) && <div className={"notice" + (err ? " warn" : "")}>{busy && <span className="spin" />} {busy || err}</div>}
        {(counts.unresolved > 0 || counts.preprint > 0) && (
          <div className="notice soft">
            {counts.unresolved > 0 && <>서지 미확인 {counts.unresolved}편 · </>}
            {counts.preprint > 0 && <>프리프린트 {counts.preprint}편 </>}
            {counts.preprint > 0 && <button className="link" onClick={async () => { setBusy("출판본 확인 중…"); try { await api.checkAllUpgrades(); } finally { setBusy(""); loadPapers(); } }}>출판본 확인</button>}
          </div>
        )}
        <div className="plist">
          {papers.map((p) => (
            <div key={p.id} className="prow" draggable onDragStart={(e) => e.dataTransfer.setData("folio/paper", p.id)}
              onDoubleClick={() => go(`/paper/${p.id}`)}>
              <div className="pmain" onClick={() => go(`/paper/${p.id}`)}>
                <div className="ptitle">{p.title || <i>제목 없음</i>}</div>
                <div className="pmeta">
                  {p.authors.slice(0, 4).join(", ")}{p.authors.length > 4 ? " 외" : ""}
                  {(p.venue || p.year) && <> · <span className="venue">{p.venue}{p.venue && p.year ? " " : ""}{p.venue?.includes(p.year) ? "" : p.year}</span></>}
                </div>
                <div className="ptags">
                  <BibBadge status={p.bib_status} preprint={p.is_preprint} />
                  {p.has_upgrade && <span className="badge up">출판본 있음</span>}
                  {p.has_candidate && <span className="badge warn">후보 검토</span>}
                  {p.bib_key && <code className="key">{p.bib_key}</code>}
                  {!p.has_pdf && <span className="badge muted">PDF 없음</span>}
                  {sel.kind === "all" && p.folders.map((f) => folderName(f) && <span key={f} className="badge folder-b">{folderName(f)}</span>)}
                </div>
              </div>
              <div className="pactions">
                {curFolder && <button className="ghost" title="이 폴더에서 빼기" onClick={() => removeFromFolder(p)}>폴더에서 빼기</button>}
                <button className="ghost danger" title="삭제" onClick={() => deletePaper(p)}>삭제</button>
              </div>
            </div>
          ))}
          {!papers.length && <div className="empty">
            <p>논문이 없습니다.</p>
            <p className="hint">위 입력창에 arXiv 주소나 DOI를 붙여넣거나, PDF 파일을 이 창에 끌어다 놓으세요.</p>
          </div>}
        </div>
      </main>
    </div>
  );
}
