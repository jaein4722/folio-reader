import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Document, Outline, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import type { EqRegion, Highlight } from "./api";
import { t } from "./i18n";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

export type PdfHandle = { scrollToPage: (n: number, text?: string, y?: number) => void };
/** Where an internal link or a printed citation points: page and position as page fractions. */
/** name: the named destination (e.g. "cite.brown2020language"), when the link has one. */
export type LinkTarget = { page: number; x: number | null; y: number; clientX: number; clientY: number; name?: string };
export type CiteClick = { number: number; page: number; clientX: number; clientY: number };
export type Selection = { text: string; page: number; rect: DOMRect };
/** frac = [x, y, w, h] as fractions of the page: a stable key for the same region at any zoom. */
export type Capture = { image: string; page: number; rect: DOMRect; frac: number[]; label?: string };

const squash = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");
const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));

type Range = { a: number; b: number; cls: string; id: string };

/** Map highlight sentences onto pdf.js text items (character ranges per item). */
function computeRanges(items: string[], hls: Highlight[]): Map<number, Range[]> {
  const starts: number[] = [];
  let S = "";
  items.forEach((s) => { starts.push(S.length); S += s + " "; });
  const sq: string[] = [];
  const idx: number[] = [];
  for (let i = 0; i < S.length; i++) {
    const c = S[i].toLowerCase();
    if (/[a-z0-9]/.test(c)) { sq.push(c); idx.push(i); }
  }
  const sqs = sq.join("");
  const out = new Map<number, Range[]>();
  for (const h of hls) {
    const key = squash(h.text);
    if (key.length < 8) continue;
    let pos = sqs.indexOf(key);
    let len = key.length;
    if (pos < 0 && key.length > 60) { pos = sqs.indexOf(key.slice(0, 60)); len = Math.min(key.length, sqs.length - pos); }
    if (pos < 0) continue;
    const a = idx[pos], b = idx[Math.min(pos + len - 1, idx.length - 1)] + 1;
    const cls = "hl " + (h.mine ? "hl-" + (h.color || "yellow") : "hl-" + h.category);
    items.forEach((s, i) => {
      const st = starts[i], en = st + s.length;
      if (en <= a || st >= b || !s) return;
      const r = { a: Math.max(a, st) - st, b: Math.min(b, en) - st, cls, id: h.id };
      out.set(i, [...(out.get(i) || []), r]);
    });
  }
  return out;
}

function renderItem(str: string, ranges: Range[] | undefined) {
  if (!ranges?.length) return esc(str);
  const rs = [...ranges].sort((x, y) => x.a - y.a);
  let out = "", cur = 0;
  for (const r of rs) {
    if (r.a < cur) continue;
    out += esc(str.slice(cur, r.a)) + `<mark class="${r.cls}" data-hl="${r.id}">` + esc(str.slice(r.a, r.b)) + "</mark>";
    cur = r.b;
  }
  return out + esc(str.slice(cur));
}

/** The display equation under the pointer (page fractions), with room on the left for its fx button
 * (the left of a display is white space; the equation number sits on the right). */
function eqUnder(eqs: EqRegion[], el: HTMLElement, e: React.PointerEvent) {
  const r = el.getBoundingClientRect();
  const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
  const padX = 34 / r.width, padY = 4 / r.height;
  return eqs.findIndex(({ rect: [ex, ey, ew, eh] }) => x >= ex - padX && x <= ex + ew + padY && y >= ey - padY && y <= ey + eh + padY);
}

function PdfPage({ n, width, visible, highlights, aspect, onAspect, equations, onEquation }: {
  n: number; width: number; visible: boolean; highlights: Highlight[]; aspect: number; onAspect: (n: number, a: number) => void;
  equations?: EqRegion[]; onEquation?: (eq: EqRegion, button: DOMRect) => void;
}) {
  const [items, setItems] = useState<string[]>([]);
  const [hoverEq, setHoverEq] = useState(-1);
  const ranges = useMemo(() => computeRanges(items, highlights), [items, highlights]);
  const renderer = useCallback(({ str, itemIndex }: { str: string; itemIndex: number }) => renderItem(str, ranges.get(itemIndex)), [ranges]);
  useEffect(() => setHoverEq(-1), [equations]);
  const eq = equations?.[hoverEq];
  return (
    <div className="pdf-page" data-page={n} style={{ width, minHeight: Math.round(width * aspect) }}
      onPointerMove={equations?.length ? (e) => { const i = eqUnder(equations, e.currentTarget, e); if (i !== hoverEq) setHoverEq(i); } : undefined}
      onPointerLeave={() => setHoverEq(-1)}>
      {visible ? (
        <Page
          pageNumber={n}
          width={width}
          renderAnnotationLayer
          renderTextLayer
          customTextRenderer={renderer}
          onLoadSuccess={(p) => onAspect(n, p.originalHeight / p.originalWidth)}
          onGetTextSuccess={(tc) => setItems(tc.items.map((it: any) => ("str" in it ? it.str : "")))}
          loading={<div className="page-loading" style={{ height: Math.round(width * aspect) }} />}
        />
      ) : <div className="page-loading" style={{ height: Math.round(width * aspect) }}>{n}</div>}
      {visible && eq && onEquation && (
        <>
          <div className="eq-zone" style={{ left: `${eq.rect[0] * 100}%`, top: `${eq.rect[1] * 100}%`,
            width: `${eq.rect[2] * 100}%`, height: `${eq.rect[3] * 100}%` }} />
          <button className="eq-fx" title={t("eq.fxTitle")} aria-label={eq.number ? t("eq.fxLabelNumbered", { label: `(${eq.number})` }) : t("eq.fxLabel")}
            style={{ left: `${eq.rect[0] * 100}%`, top: `${(eq.rect[1] + eq.rect[3] / 2) * 100}%` }}
            onMouseUp={(e) => e.stopPropagation()}
            onClick={(e) => onEquation(eq, e.currentTarget.getBoundingClientRect())}>fx</button>
        </>
      )}
      <div className="page-num">{n}</div>
    </div>
  );
}

const PdfView = forwardRef<PdfHandle, {
  url: string; zoom: number; highlights: Highlight[]; captureMode: boolean;
  onPage: (n: number) => void; onNumPages: (n: number) => void;
  onSelect: (s: Selection | null) => void; onCapture: (c: Capture) => void; onCaptureEnd: () => void;
  /** return true when the link was handled (e.g. a citation card opened) so the view doesn't jump */
  onLink?: (t: LinkTarget) => Promise<boolean> | boolean; onCite?: (c: CiteClick) => void;
  /** text to preview instead of a page crop (e.g. the bibliography entry at that target) */
  previewText?: (t: LinkTarget) => Promise<string | null>;
  showOutline?: boolean; onCloseOutline?: () => void;
  /** page to open at (restored reading position) */
  initialPage?: number;
  /** display equations per page ("1": [...]) and what to do with one, rendered sharp */
  equations?: Record<string, EqRegion[]>; onEquation?: (c: Capture) => void;
}>(function PdfView({ url, zoom, highlights, captureMode, onPage, onNumPages, onSelect, onCapture, onCaptureEnd, onLink, onCite, previewText, showOutline, onCloseOutline, initialPage, equations, onEquation }, ref) {
  const [hasOutline, setHasOutline] = useState<boolean | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const pdfDoc = useRef<any>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const [num, setNum] = useState(0);
  const [boxW, setBoxW] = useState(800);
  const [visible, setVisible] = useState<Set<number>>(new Set([1, 2]));
  const [aspects, setAspects] = useState<Record<number, number>>({});
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const width = Math.max(320, Math.min(boxW - 48, 1100) * zoom);
  const defAspect = Object.values(aspects)[0] || 1.294;

  useEffect(() => {
    const el = box.current!;
    const ro = new ResizeObserver(() => setBoxW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Keep a page anchored while page sizes change (restored position on open, zoom changes, the
  // panel next to the PDF settling). The anchor is dropped as soon as the reader scrolls, clicks or types.
  const anchor = useRef<number | null>(null);
  const currentRef = useRef(1);
  const startPage = useRef(initialPage);
  const holdAt = (n: number) => {
    const el = box.current, p = el?.querySelector<HTMLElement>(`.pdf-page[data-page="${n}"]`);
    if (el && p && Math.abs(el.scrollTop - (p.offsetTop - 12)) > 2) el.scrollTop = p.offsetTop - 12;
  };
  useEffect(() => {
    const el = box.current!;
    const release = () => { anchor.current = null; };
    el.addEventListener("wheel", release, { passive: true });
    el.addEventListener("touchstart", release, { passive: true });
    el.addEventListener("pointerdown", release);
    window.addEventListener("keydown", release);
    const ro = new ResizeObserver(() => { if (anchor.current) holdAt(anchor.current); });
    ro.observe(el);
    const doc = el.querySelector(".react-pdf__Document");
    if (doc) ro.observe(doc);
    return () => {
      ro.disconnect();
      el.removeEventListener("wheel", release); el.removeEventListener("touchstart", release);
      el.removeEventListener("pointerdown", release); window.removeEventListener("keydown", release);
    };
  }, [num]);
  useEffect(() => {  // open at the restored page
    if (!num) return;
    const n = startPage.current;
    startPage.current = undefined;
    if (n && n > 1 && n <= num) { anchor.current = n; requestAnimationFrame(() => holdAt(n)); }
  }, [num]);
  useEffect(() => { startPage.current = initialPage; }, [url]);
  useEffect(() => {  // zooming keeps the page being read in view
    if (num) { anchor.current = anchor.current ?? currentRef.current; requestAnimationFrame(() => anchor.current && holdAt(anchor.current)); }
  }, [zoom]);

  // lazy rendering + current-page tracking
  useEffect(() => {
    const el = box.current!;
    const update = () => {
      const top = el.scrollTop, bottom = top + el.clientHeight;
      const vis = new Set<number>();
      let current = 1, best = -1;
      el.querySelectorAll<HTMLElement>(".pdf-page").forEach((p) => {
        const n = +p.dataset.page!;
        const pt = p.offsetTop, pb = pt + p.offsetHeight;
        if (pb > top - el.clientHeight && pt < bottom + el.clientHeight) vis.add(n);
        const overlap = Math.min(pb, bottom) - Math.max(pt, top);
        if (overlap > best) { best = overlap; current = n; }
      });
      setVisible((old) => (old.size === vis.size && [...vis].every((v) => old.has(v)) ? old : vis));
      currentRef.current = anchor.current ?? current;  // while anchored, the anchored page is the one being read
      onPage(currentRef.current);
    };
    update();
    el.addEventListener("scroll", update, { passive: true });
    return () => el.removeEventListener("scroll", update);
  }, [num, width]);

  useImperativeHandle(ref, () => ({
    scrollToPage(n: number, text?: string, y?: number) {
      anchor.current = null;
      const el = box.current!;
      const p = el.querySelector<HTMLElement>(`.pdf-page[data-page="${n}"]`);
      if (!p) return;
      el.scrollTo({ top: p.offsetTop - 12 + (y ? Math.max(0, y * p.offsetHeight - 60) : 0), behavior: "smooth" });
      if (text) {
        // after render, scroll the highlighted mark into view
        setTimeout(() => {
          const key = squash(text).slice(0, 40);
          const marks = p.querySelectorAll<HTMLElement>("mark.hl");
          for (const m of Array.from(marks)) {
            if (key.startsWith(squash(m.textContent || "").slice(0, 10)) && m.textContent!.length > 3) {
              m.scrollIntoView({ block: "center", behavior: "smooth" });
              m.classList.add("flash"); setTimeout(() => m.classList.remove("flash"), 1500);
              break;
            }
          }
        }, 600);
      }
    },
  }), []);

  // Where a PDF destination lands: page + position (fractions), from the page's own coordinates.
  const locate = async (dest: any, pageNumber: number): Promise<LinkTarget> => {
    const base = { page: pageNumber, x: null as number | null, y: 0, clientX: pointer.current.x, clientY: pointer.current.y,
                   name: typeof dest === "string" ? dest : undefined };
    try {
      const d = typeof dest === "string" ? await pdfDoc.current?.getDestination(dest) : dest;
      if (!Array.isArray(d) || !pdfDoc.current) return base;
      const page = await pdfDoc.current.getPage(pageNumber);
      const [vx0, vy0, vx1, vy1] = page.view;
      const kind = d[1]?.name;
      let x: number | null = null, y: number | null = null;
      if (kind === "XYZ") { x = d[2]; y = d[3]; } else if (kind === "FitH" || kind === "FitBH") y = d[2];
      else if (kind === "FitR") { x = d[2]; y = d[5]; }
      return { ...base, x: typeof x === "number" ? (x - vx0) / (vx1 - vx0) : null,
               y: typeof y === "number" ? Math.min(1, Math.max(0, (vy1 - y) / (vy1 - vy0))) : 0 };
    } catch { return base; }
  };
  // ---- hover preview of internal links (figures, sections, equations, bibliography entries)
  // Adapted from a colleague's private project (used with permission).
  const [preview, setPreview] = useState<null | { x: number; y: number; img?: string; text?: string }>(null);
  const hoverTimer = useRef<number>();
  const annots = useRef(new Map<number, Promise<any[]>>());
  const shots = useRef(new Map<number, Promise<HTMLCanvasElement>>());
  const destOf = async (pageNo: number, annotId: string) => {
    if (!annots.current.has(pageNo)) annots.current.set(pageNo, pdfDoc.current.getPage(pageNo).then((p: any) => p.getAnnotations()));
    const a = (await annots.current.get(pageNo)!).find((x: any) => x.id === annotId);
    if (!a?.dest) return null;
    const d = typeof a.dest === "string" ? await pdfDoc.current.getDestination(a.dest) : a.dest;
    if (!Array.isArray(d)) return null;
    const target = typeof d[0] === "number" ? d[0] + 1 : (await pdfDoc.current.getPageIndex(d[0])) + 1;
    return { dest: d, page: target, name: typeof a.dest === "string" ? a.dest as string : undefined };
  };
  const pageShot = (n: number) => {  // the target page rendered off screen, 3 kept
    if (!shots.current.has(n)) {
      if (shots.current.size >= 3) shots.current.delete(shots.current.keys().next().value!);
      shots.current.set(n, (async () => {
        const page = await pdfDoc.current.getPage(n);
        const vp = page.getViewport({ scale: (440 * (window.devicePixelRatio || 1)) / page.getViewport({ scale: 1 }).width });
        const c = document.createElement("canvas");
        c.width = Math.ceil(vp.width); c.height = Math.ceil(vp.height);
        await page.render({ canvasContext: c.getContext("2d")!, viewport: vp }).promise;
        return c;
      })());
    }
    return shots.current.get(n)!;
  };
  const captionAt = async (n: number, y: number) => {  // is the target a "Figure N" caption?
    const page = await pdfDoc.current.getPage(n);
    const [, vy0, , vy1] = page.view;
    const tc = await page.getTextContent();
    return tc.items.some((it: any) => /^\s*(fig(ure)?\.?)\s*\d/i.test(it.str || "") &&
      Math.abs((vy1 - it.transform[5]) / (vy1 - vy0) - y) < 0.035);
  };
  const showPreview = async (a: HTMLElement, x: number, y: number) => {
    const section = a.closest<HTMLElement>("[data-annotation-id]");
    const pageEl = a.closest<HTMLElement>(".pdf-page");
    if (!section || !pageEl || !pdfDoc.current) return;
    const hit = await destOf(+pageEl.dataset.page!, section.dataset.annotationId!);
    if (!hit) return;
    const target = { ...(await locate(hit.dest, hit.page)), name: hit.name };
    const text = previewText ? await previewText(target) : null;
    if (text) { setPreview({ x, y, text }); return; }
    // a figure caption sits under its figure: show up to half a page above it, ending just below it
    const caption = await captionAt(hit.page, target.y);
    const top = Math.max(0, caption ? target.y - 0.5 : target.y - 0.02);
    const bottom = Math.min(1, caption ? target.y + 0.07 : top + 0.4);
    const c = await pageShot(hit.page);
    const h = Math.max(20, Math.round(c.height * (bottom - top))), sy = Math.min(c.height - h, Math.round(top * c.height));
    const crop = document.createElement("canvas");
    crop.width = c.width; crop.height = h;
    crop.getContext("2d")!.drawImage(c, 0, sy, c.width, h, 0, 0, c.width, h);
    setPreview({ x, y, img: crop.toDataURL("image/png") });
  };
  const onLinkOver = (e: React.PointerEvent) => {
    const a = (e.target as HTMLElement).closest<HTMLElement>(".annotationLayer a[href='#']");
    window.clearTimeout(hoverTimer.current);
    if (!a) return;
    const x = e.clientX, y = e.clientY;
    hoverTimer.current = window.setTimeout(() => { showPreview(a, x, y).catch(() => {}); }, 320);
  };
  const onLinkOut = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest(".annotationLayer a")) { window.clearTimeout(hoverTimer.current); setPreview(null); }
  };

  const followLink = async ({ dest, pageNumber }: { dest?: any; pageNumber: number }) => {
    setPreview(null);
    const target = await locate(dest, pageNumber);
    if (onLink && await onLink(target)) return;
    (ref as any)?.current?.scrollToPage?.(target.page, undefined, target.y);
  };

  // A printed "[12]" (or "[3, 5-7]") that is not a link: the number nearest the click.
  // Adapted from a colleague's private project (used with permission).
  const citeAt = (clientX: number, clientY: number): number | null => {
    const doc: any = document;
    const r = doc.caretRangeFromPoint?.(clientX, clientY);
    const node = r?.startContainer, off = r?.startOffset ?? 0;
    if (!node || node.nodeType !== 3 || !(node.parentElement?.closest(".textLayer"))) return null;
    const line = node.parentElement!.closest("span")?.parentElement ?? node.parentElement!;
    const before = Array.from(line.childNodes).slice(0, Array.from(line.childNodes).indexOf(node.parentElement!.closest("span") ?? node.parentElement!));
    const prefix = before.map((n: any) => n.textContent || "").join("");
    const text = prefix + (node.textContent || "") ;
    const at = prefix.length + off;
    const groups = Array.from(text.matchAll(/\[([\d\s,;–—-]{1,40})\]/g));
    const g = groups.find((m) => m.index! <= at && at <= m.index! + m[0].length);
    if (!g) return null;
    const nums: { n: number; pos: number }[] = [];
    for (const m of g[1].matchAll(/(\d{1,4})(?:\s*[–—-]\s*(\d{1,4}))?/g)) {
      const a = +m[1], b = m[2] ? +m[2] : a, pos = g.index! + 1 + m.index!;
      for (let k = a; k <= Math.min(b, a + 50); k++) nums.push({ n: k, pos });
    }
    if (!nums.length) return null;
    return nums.reduce((best, c) => (Math.abs(c.pos - at) < Math.abs(best.pos - at) ? c : best)).n;
  };

  const handleMouseUp = (e: React.MouseEvent) => {
    if (captureMode) return;
    const cx = e.clientX, cy = e.clientY, target = e.target as HTMLElement;
    setTimeout(() => {
      const sel = window.getSelection();
      const text = sel?.toString().replace(/\s+/g, " ").trim() || "";
      if (!text && onCite && !target.closest("a")) {
        const n = citeAt(cx, cy);
        const pageEl = target.closest<HTMLElement>(".pdf-page");
        if (n && pageEl) { onCite({ number: n, page: +pageEl.dataset.page!, clientX: cx, clientY: cy }); return; }
      }
      if (!sel || !text || sel.rangeCount === 0) { onSelect(null); return; }
      const node = sel.anchorNode instanceof Element ? sel.anchorNode : sel.anchorNode?.parentElement;
      const pageEl = node?.closest<HTMLElement>(".pdf-page");
      if (!pageEl || !box.current?.contains(pageEl)) { onSelect(null); return; }
      onSelect({ text, page: +pageEl.dataset.page!, rect: sel.getRangeAt(0).getBoundingClientRect() });
    }, 10);
  };

  // An equation region rendered from the PDF itself (sharper than the page canvas at any zoom).
  const openEquation = async (n: number, eq: EqRegion, button: DOMRect) => {
    if (!pdfDoc.current || !onEquation) return;
    const page = await pdfDoc.current.getPage(n);
    const base = page.getViewport({ scale: 1 });
    const [x, y, w, h] = eq.rect;
    const vp = page.getViewport({ scale: Math.min(4, Math.max(2, 900 / (w * base.width))) });
    const c = document.createElement("canvas");
    c.width = Math.ceil(w * vp.width); c.height = Math.ceil(h * vp.height);
    await page.render({ canvasContext: c.getContext("2d")!, viewport: vp,
      transform: [1, 0, 0, 1, -x * vp.width, -y * vp.height] }).promise;
    onEquation({ image: c.toDataURL("image/png").split(",")[1], page: n, rect: button, frac: eq.rect,
      label: eq.number ? `(${eq.number})` : undefined });
  };

  // region capture (figures / tables / equations)
  const pt = (e: React.MouseEvent) => ({ x: e.clientX, y: e.clientY });
  const finishCapture = () => {
    if (!drag) return;
    const x0 = Math.min(drag.x0, drag.x1), x1 = Math.max(drag.x0, drag.x1);
    const y0 = Math.min(drag.y0, drag.y1), y1 = Math.max(drag.y0, drag.y1);
    setDrag(null);
    if (x1 - x0 < 12 || y1 - y0 < 12) return;
    const pages = box.current!.querySelectorAll<HTMLElement>(".pdf-page");
    for (const p of Array.from(pages)) {
      const canvas = p.querySelector("canvas");
      if (!canvas) continue;
      const r = canvas.getBoundingClientRect();
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      if (cx < r.left || cx > r.right || cy < r.top || cy > r.bottom) continue;
      const sx = canvas.width / r.width, sy = canvas.height / r.height;
      const left = Math.max(0, (x0 - r.left) * sx), top = Math.max(0, (y0 - r.top) * sy);
      const w = Math.min(canvas.width - left, (x1 - x0) * sx), h = Math.min(canvas.height - top, (y1 - y0) * sy);
      const out = document.createElement("canvas");
      out.width = Math.round(w); out.height = Math.round(h);
      out.getContext("2d")!.drawImage(canvas, left, top, w, h, 0, 0, out.width, out.height);
      const image = out.toDataURL("image/png").split(",")[1];
      const frac = [left / canvas.width, top / canvas.height, w / canvas.width, h / canvas.height];
      onCapture({ image, page: +p.dataset.page!, rect: new DOMRect(x0, y0, x1 - x0, y1 - y0), frac });
      break;
    }
    onCaptureEnd();
  };

  return (
    <div className="pdf-box" ref={box} onMouseUp={handleMouseUp}
      onPointerDownCapture={(e) => { pointer.current = { x: e.clientX, y: e.clientY }; }}
      onPointerOver={onLinkOver} onPointerOut={onLinkOut}>
      <Document file={url} onLoadSuccess={(d) => { pdfDoc.current = d; setNum(d.numPages); onNumPages(d.numPages); }}
        onItemClick={followLink} externalLinkTarget="_blank" externalLinkRel="noopener noreferrer"
        loading={<div className="center-msg"><span className="spin" /> {t("pdf.loading")}</div>}
        error={<div className="center-msg err">{t("pdf.loadError")}</div>}>
        <div className={"outline-panel" + (showOutline ? " open" : "")}>
          <div className="row between"><b>{t("pdf.outline")}</b><button className="link" onClick={onCloseOutline}>{t("common.close")}</button></div>
          {hasOutline === false && <p className="hint">{t("pdf.noOutline")}</p>}
          <Outline onItemClick={(a: any) => { followLink(a); }} onLoadSuccess={(o: any) => setHasOutline(!!o?.length)} />
        </div>
        {Array.from({ length: num }, (_, i) => i + 1).map((n) => (
          <PdfPage key={n} n={n} width={width} visible={visible.has(n)} aspect={aspects[n] || defAspect}
            highlights={highlights.filter((h) => h.page === n)}
            onAspect={(k, a) => setAspects((o) => (o[k] === a ? o : { ...o, [k]: a }))}
            equations={captureMode ? undefined : equations?.[String(n)]}
            onEquation={onEquation && ((eq, b) => { openEquation(n, eq, b).catch(() => {}); })} />
        ))}
      </Document>
      {preview && (
        <div className="link-preview" style={{ left: Math.max(8, Math.min(innerWidth - 470, preview.x - 40)),
          top: preview.y + 18 + 360 > innerHeight ? Math.max(8, preview.y - 380) : preview.y + 18 }}>
          {preview.img ? <img src={preview.img} alt={t("pdf.linkPreviewAlt")} /> : <p>{preview.text}</p>}
        </div>
      )}
      {captureMode && (
        <div className="capture-layer"
          onMouseDown={(e) => { const p = pt(e); setDrag({ x0: p.x, y0: p.y, x1: p.x, y1: p.y }); }}
          onMouseMove={(e) => drag && setDrag({ ...drag, x1: e.clientX, y1: e.clientY })}
          onMouseUp={finishCapture}>
          {drag && <div className="capture-rect" style={{
            left: Math.min(drag.x0, drag.x1), top: Math.min(drag.y0, drag.y1),
            width: Math.abs(drag.x1 - drag.x0), height: Math.abs(drag.y1 - drag.y0) }} />}
          {!drag && <div className="capture-hint">{t("pdf.captureHint")}</div>}
        </div>
      )}
    </div>
  );
});

export default PdfView;
