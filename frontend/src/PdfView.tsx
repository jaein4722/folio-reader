import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import type { Highlight } from "./api";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

export type PdfHandle = { scrollToPage: (n: number, text?: string) => void };
export type Selection = { text: string; page: number; rect: DOMRect };
export type Capture = { image: string; page: number; rect: DOMRect };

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

function PdfPage({ n, width, visible, highlights, aspect, onAspect }: {
  n: number; width: number; visible: boolean; highlights: Highlight[]; aspect: number; onAspect: (n: number, a: number) => void;
}) {
  const [items, setItems] = useState<string[]>([]);
  const ranges = useMemo(() => computeRanges(items, highlights), [items, highlights]);
  const renderer = useCallback(({ str, itemIndex }: { str: string; itemIndex: number }) => renderItem(str, ranges.get(itemIndex)), [ranges]);
  return (
    <div className="pdf-page" data-page={n} style={{ width, minHeight: Math.round(width * aspect) }}>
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
      <div className="page-num">{n}</div>
    </div>
  );
}

const PdfView = forwardRef<PdfHandle, {
  url: string; zoom: number; highlights: Highlight[]; captureMode: boolean;
  onPage: (n: number) => void; onNumPages: (n: number) => void;
  onSelect: (s: Selection | null) => void; onCapture: (c: Capture) => void; onCaptureEnd: () => void;
}>(function PdfView({ url, zoom, highlights, captureMode, onPage, onNumPages, onSelect, onCapture, onCaptureEnd }, ref) {
  const box = useRef<HTMLDivElement>(null);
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
      onPage(current);
    };
    update();
    el.addEventListener("scroll", update, { passive: true });
    return () => el.removeEventListener("scroll", update);
  }, [num, width]);

  useImperativeHandle(ref, () => ({
    scrollToPage(n: number, text?: string) {
      const el = box.current!;
      const p = el.querySelector<HTMLElement>(`.pdf-page[data-page="${n}"]`);
      if (!p) return;
      el.scrollTo({ top: p.offsetTop - 12, behavior: "smooth" });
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

  const handleMouseUp = () => {
    if (captureMode) return;
    setTimeout(() => {
      const sel = window.getSelection();
      const text = sel?.toString().replace(/\s+/g, " ").trim() || "";
      if (!sel || !text || sel.rangeCount === 0) { onSelect(null); return; }
      const node = sel.anchorNode instanceof Element ? sel.anchorNode : sel.anchorNode?.parentElement;
      const pageEl = node?.closest<HTMLElement>(".pdf-page");
      if (!pageEl || !box.current?.contains(pageEl)) { onSelect(null); return; }
      onSelect({ text, page: +pageEl.dataset.page!, rect: sel.getRangeAt(0).getBoundingClientRect() });
    }, 10);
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
      onCapture({ image, page: +p.dataset.page!, rect: new DOMRect(x0, y0, x1 - x0, y1 - y0) });
      break;
    }
    onCaptureEnd();
  };

  return (
    <div className="pdf-box" ref={box} onMouseUp={handleMouseUp}>
      <Document file={url} onLoadSuccess={(d) => { setNum(d.numPages); onNumPages(d.numPages); }}
        loading={<div className="center-msg"><span className="spin" /> PDF 불러오는 중…</div>}
        error={<div className="center-msg err">PDF를 열 수 없습니다.</div>}>
        {Array.from({ length: num }, (_, i) => i + 1).map((n) => (
          <PdfPage key={n} n={n} width={width} visible={visible.has(n)} aspect={aspects[n] || defAspect}
            highlights={highlights.filter((h) => h.page === n)}
            onAspect={(k, a) => setAspects((o) => (o[k] === a ? o : { ...o, [k]: a }))} />
        ))}
      </Document>
      {captureMode && (
        <div className="capture-layer"
          onMouseDown={(e) => { const p = pt(e); setDrag({ x0: p.x, y0: p.y, x1: p.x, y1: p.y }); }}
          onMouseMove={(e) => drag && setDrag({ ...drag, x1: e.clientX, y1: e.clientY })}
          onMouseUp={finishCapture}>
          {drag && <div className="capture-rect" style={{
            left: Math.min(drag.x0, drag.x1), top: Math.min(drag.y0, drag.y1),
            width: Math.abs(drag.x1 - drag.x0), height: Math.abs(drag.y1 - drag.y0) }} />}
          {!drag && <div className="capture-hint">그림·표·수식 영역을 드래그하세요 (Esc 취소)</div>}
        </div>
      )}
    </div>
  );
});

export default PdfView;
