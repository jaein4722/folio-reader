import { useEffect, useMemo, useRef, useState } from "react";
import { api, Folder, PaperSummary } from "./api";
import { go } from "./main";
import { BibBadge } from "./BibPanel";
import { copyText } from "./clipboard";
import { t } from "./i18n";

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
    const n = prompt(t("lib.folderName"), f.name);
    if (n && n !== f.name) { await api.updateFolder(f.id, { name: n }); reload(); }
  };
  const addSub = async () => {
    const n = prompt(t("lib.subfolderName"));
    if (n) { await api.createFolder(n, f.id); setOpen(true); reload(); }
  };
  const del = async () => {
    if (confirm(t("lib.deleteFolderConfirm", { name: f.name }))) { await api.deleteFolder(f.id); setSel({ kind: "all" }); reload(); }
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
          <button title={t("lib.subfolder")} onClick={(e) => { e.stopPropagation(); addSub(); }}>＋</button>
          <button title={t("lib.rename")} onClick={(e) => { e.stopPropagation(); rename(); }}>✎</button>
          <button title={t("common.delete")} onClick={(e) => { e.stopPropagation(); del(); }}>✕</button>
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
    setBusy(t("lib.importing")); setErr("");
    try {
      const p = await api.importQuery(imp.trim(), curFolder);
      setImp("");
      if (p.duplicate) setErr(t("lib.duplicate"));
      reload();
    } catch (e: any) { setErr(e.message); } finally { setBusy(""); }
  };
  const doUpload = async (files: FileList | File[]) => {
    setErr("");
    for (const f of Array.from(files)) {
      if (!f.name.toLowerCase().endsWith(".pdf")) continue;
      setBusy(t("lib.uploading", { name: f.name }));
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
    if (confirm(t("lib.deleteConfirm", { title: p.title || t("common.untitled") }))) {
      await api.deletePaper(p.id); reload();
    }
  };
  const copyBib = async () => {
    const text = api.exportText(curFolder);
    try {
      const how = await copyText(text);
      const n = ((await text).match(/^@/gm) || []).length;
      setErr(t(how === "copied" ? "lib.copiedAll" : "lib.copyAllManually", { count: n }));
    } catch (e: any) { setErr(t("lib.exportFailed", { message: e.message })); }
  };

  const title = sel.kind === "all" ? t("lib.all") : sel.kind === "unfiled" ? t("lib.unfiled") : folderName(sel.id) || "";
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
        <div className={"folder" + (sel.kind === "all" ? " active" : "")} onClick={() => setSel({ kind: "all" })}><span className="twisty">◎</span>{t("lib.all")}</div>
        <div className={"folder" + (sel.kind === "unfiled" ? " active" : "")} onClick={() => setSel({ kind: "unfiled" })}><span className="twisty">◌</span>{t("lib.unfiled")}</div>
        <div className="side-h">{t("common.folders")} <button onClick={async () => { const n = prompt(t("lib.newFolderName")); if (n) { await api.createFolder(n, null); loadFolders(); } }}>＋</button></div>
        <div className="tree"
          onDragOver={(e) => { if (e.dataTransfer.types.includes("folio/folder")) e.preventDefault(); }}
          onDrop={async (e) => { const fid = e.dataTransfer.getData("folio/folder"); if (fid && e.target === e.currentTarget) { await api.updateFolder(fid, { parent: null }); loadFolders(); } }}>
          {roots.map((f) => <FolderNode key={f.id} f={f} all={folders} sel={sel} setSel={setSel} depth={0} onDropPaper={dropPaper} reload={reload} />)}
          {!roots.length && <p className="hint">{t("lib.emptyTree")}</p>}
        </div>
        <div className="side-foot">
          <span className={"dot " + conn} /> {t(conn === "ok" ? "lib.connOk" : conn === "down" ? "lib.connDown" : "lib.connChecking")}
          <button className="ghost" onClick={onSettings}>{t("common.settings")}</button>
        </div>
      </aside>

      <main className="lib-main">
        <div className="toolbar">
          <input className="grow" placeholder={t("lib.importPlaceholder")} value={imp}
            onChange={(e) => setImp(e.target.value)} onKeyDown={(e) => e.key === "Enter" && doImport()} />
          <button onClick={doImport} disabled={!!busy}>{t("lib.import")}</button>
          <button onClick={() => fileRef.current?.click()} disabled={!!busy}>{t("lib.upload")}</button>
          <input ref={fileRef} type="file" accept="application/pdf" multiple hidden onChange={(e) => e.target.files && doUpload(e.target.files)} />
        </div>
        <div className="list-head">
          <h2>{title} <small>{t("lib.count", { count: papers.length })}</small></h2>
          <input className="search" placeholder={t("lib.searchPlaceholder")} value={q} onChange={(e) => setQ(e.target.value)} />
          <a className="btn" href={api.exportUrl(curFolder)} download>{t("lib.exportBib")}</a>
          <button onClick={copyBib}>{t("common.copyBibtex")}</button>
        </div>
        {(busy || err) && <div className={"notice" + (err ? " warn" : "")}>{busy && <span className="spin" />} {busy || err}</div>}
        {(counts.unresolved > 0 || counts.preprint > 0) && (
          <div className="notice soft">
            {counts.unresolved > 0 && <>{t("lib.unresolvedCount", { count: counts.unresolved })} · </>}
            {counts.preprint > 0 && <>{t("lib.preprintCount", { count: counts.preprint })} </>}
            {counts.preprint > 0 && <button className="link" onClick={async () => { setBusy(t("bib.checkingUpgrade")); try { await api.checkAllUpgrades(); } finally { setBusy(""); loadPapers(); } }}>{t("bib.checkUpgrade")}</button>}
          </div>
        )}
        <div className="plist">
          {papers.map((p) => (
            <div key={p.id} className="prow" draggable onDragStart={(e) => e.dataTransfer.setData("folio/paper", p.id)}
              onDoubleClick={() => go(`/paper/${p.id}`)}>
              <div className="pmain" onClick={() => go(`/paper/${p.id}`)}>
                <div className="ptitle">{p.title || <i>{t("common.untitled")}</i>}</div>
                <div className="pmeta">
                  {p.authors.length > 4 ? t("common.etAl", { authors: p.authors.slice(0, 4).join(", ") }) : p.authors.join(", ")}
                  {(p.venue || p.year) && <> · <span className="venue">{p.venue}{p.venue && p.year ? " " : ""}{p.venue?.includes(p.year) ? "" : p.year}</span></>}
                </div>
                <div className="ptags">
                  <BibBadge status={p.bib_status} preprint={p.is_preprint} />
                  {p.has_upgrade && <span className="badge up">{t("lib.hasUpgrade")}</span>}
                  {p.has_candidate && <span className="badge warn">{t("lib.reviewCandidate")}</span>}
                  {p.bib_key && <code className="key">{p.bib_key}</code>}
                  {!p.has_pdf && <span className="badge muted">{t("lib.noPdf")}</span>}
                  {sel.kind === "all" && p.folders.map((f) => folderName(f) && <span key={f} className="badge folder-b">{folderName(f)}</span>)}
                </div>
              </div>
              <div className="pactions">
                {curFolder && <button className="ghost" title={t("lib.removeFromFolderTitle")} onClick={() => removeFromFolder(p)}>{t("lib.removeFromFolder")}</button>}
                <button className="ghost danger" title={t("common.delete")} onClick={() => deletePaper(p)}>{t("common.delete")}</button>
              </div>
            </div>
          ))}
          {!papers.length && <div className="empty">
            <p>{t("lib.empty")}</p>
            <p className="hint">{t("lib.emptyHint")}</p>
          </div>}
        </div>
      </main>
    </div>
  );
}
