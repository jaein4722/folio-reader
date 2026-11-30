// Citation card: what a reference in the open paper points to, resolved with Snowlit's own
// bibliography engine, with copy / add-to-library / jump actions.
// Adapted from a colleague's private project (used with permission).
import { useEffect, useState } from "react";
import { api, RefEntry, RefLookup } from "./api";
import { copyText } from "./clipboard";
import { t } from "./i18n";

const cache = new Map<string, Promise<RefLookup>>();

/** The first `n` authors, with "et al." when there are more. */
const authorList = (xs: string[], n: number) =>
  xs.length > n ? t("common.etAl", { authors: xs.slice(0, n).join(", ") }) : xs.join(", ");

const letters = (s: string) => s.normalize("NFKD").replace(/[^A-Za-z]/g, "").toLowerCase();

/** The entry printed at a link target (page + position), or null when the target is not in the list.
 * hyperref puts a \bibitem anchor a little above the entry's first line, often inside the gap after the
 * previous entry, so the first entry starting at (or just below) the target wins, unless the target is on
 * another entry's first line; an entry that merely contains the target is the fallback.
 * `name` ("cite.brown2020language") breaks ties when the target has no x (two columns side by side):
 * entries whose text contains the key's leading word are preferred. */
export function entryAt(entries: RefEntry[], page: number, x: number | null, y: number, name?: string): RefEntry | null {
  const pool = entries.filter((e) => e.page === page);
  const word = letters(/^cite\.([A-Za-z]{3,})/.exec(name || "")?.[1] || "");
  const named = word ? pool.filter((e) => letters(e.text).includes(word)) : [];
  return (named.length ? nearest(named, x, y) : null) ?? nearest(pool, x, y);
}

function nearest(pool: RefEntry[], x: number | null, y: number): RefEntry | null {
  let below: RefEntry | null = null, gap = Infinity, around: RefEntry | null = null;
  for (const e of pool) {
    const [ex, ey, ew, eh] = e.rect;
    if (x !== null && (x < ex - 0.06 || x > ex + ew + 0.02)) continue;  // other column
    if (ey >= y - 0.006) {
      if (ey - y < 0.06 && ey - y < gap) { below = e; gap = ey - y; }
    } else if (y <= ey + eh + 0.004) around = e;
  }
  if (around && y - around.rect[1] < 0.012) return around;  // the target is on its first line
  return below ?? around;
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
      setMsg(t(p.duplicate ? "cite.duplicate" : "cite.added"));
    } catch (e: any) { setMsg(e.message); } finally { setBusy(false); }
  };
  const left = Math.max(8, Math.min(innerWidth - 440, at.x - 40)), top = Math.min(innerHeight - 260, at.y + 14);
  return (
    <div className="card-float citecard" style={{ left, top }} onMouseDown={(e) => e.stopPropagation()}>
      <div className="row between"><b>{entry.number ? t("cite.titleNumbered", { number: entry.number }) : t("cite.title")}</b>
        <button className="link" onClick={onClose}>{t("common.close")}</button></div>
      {!look && !err && <p className="hint"><span className="spin" /> {t("cite.looking")}</p>}
      {err && <div className="notice warn">{err}</div>}
      {look && rec && <div className="cite-rec">
        <div className="cite-title">{rec.title}</div>
        <div className="muted">{authorList(rec.authors || [], 4)}</div>
        <div className="muted">{venue}{venue && rec.year ? " · " : ""}{rec.year}{" "}
          <span className={"badge " + (look.is_preprint ? "pre" : "ok")}>{t(look.is_preprint ? "common.preprint" : look.status === "doi" ? "bib.status.doi" : "bib.status.dblp")}</span></div>
      </div>}
      {look && !rec && <p className="hint">{t("cite.notFound")}</p>}
      <details className="cite-printed" open={!!look && !rec}><summary className="hint">{t("cite.printed")}</summary><p>{entry.text}</p></details>
      {look && !!look.notes?.length && <div className="notice soft">{t("cite.sourceFailed", { notes: look.notes.join("; ") })}</div>}
      <div className="row wrap">
        {look?.bibtex && <button onClick={async () => setMsg(t((await copyText(look.bibtex!)) === "copied" ? "cite.copied" : "cite.copyManually"))}>{t("common.copyBibtex")}</button>}
        {look?.in_library
          ? <button className="ghost" onClick={() => onOpen(look.in_library!)}>{t("cite.openInLibrary")}</button>
          : look?.found && <button className="ghost" disabled={busy} onClick={add}>{t(busy ? "cite.adding" : "cite.add")}</button>}
        <button className="ghost" onClick={() => onJump(entry)}>{t("cite.jump")}</button>
      </div>
      {msg && <small className="muted">{msg}</small>}
    </div>
  );
}
