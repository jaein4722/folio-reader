import { useEffect, useRef, useState } from "react";
import { AIText, api, Chat, Folder, Highlight, Paper } from "./api";
import { go } from "./main";
import PdfView, { Capture, PdfHandle, Selection } from "./PdfView";
import Markdown from "./Markdown";
import BibPanel, { BibBadge, CopyBibButton } from "./BibPanel";
import { copyText } from "./clipboard";
import EquationDialog from "./Equation";
import CitationCard, { entryAt } from "./Citation";
import { t, type Key } from "./i18n";
import { typeLabel } from "./AISettings";
import { isDark, setTheme } from "./theme";
import type { EqRegion, RefEntry } from "./api";
import { BookMarked, Copy, Crop, Highlighter, Languages, Library as LibraryIcon, ListTree, Lightbulb, MessageSquare, Minus, Moon, Plus,
  RotateCw, Send, Settings as SettingsIcon, Sparkles, Sun, X } from "lucide-react";
import type { CiteClick, LinkTarget } from "./PdfView";

type Tab = "ai" | "highlights" | "translate" | "bib";
const CAT_LABEL: Record<string, Key> = { contribution: "reader.cat.contribution", method: "reader.cat.method", result: "reader.cat.result", limitation: "reader.cat.limitation" };
const TABS: [Tab, Key, typeof Sparkles][] = [["ai", "reader.tab.summary", Sparkles], ["highlights", "reader.tab.highlights", Highlighter],
  ["translate", "reader.tab.translate", Languages], ["bib", "reader.tab.bib", BookMarked]];
const COLORS = ["yellow", "green", "blue", "pink"];
const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const SWATCH: Record<string, string> = { yellow: "#ffdd57", green: "#78cd96", blue: "#78aaeb", pink: "#f08cb4" };

function useAsync() {
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [err, setErr] = useState("");
  const run = async <T,>(key: string, fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy((b) => ({ ...b, [key]: true })); setErr("");
    try { return await fn(); } catch (e: any) { setErr(e.message || String(e)); } finally { setBusy((b) => ({ ...b, [key]: false })); }
  };
  return { busy, err, setErr, run };
}

type Live = { text: string; status: string };

function LiveText({ live, onPage, hint }: { live?: Live; onPage: (p: number) => void; hint?: string }) {
  if (live?.text) return <><Markdown text={live.text} onPage={onPage} /><span className="cursor" /></>;
  return <p className="muted"><span className="spin" /> {live?.status || hint || t("reader.thinking")}</p>;
}

/** Which connection and model answers a feature, e.g. "ChatGPT · gpt-5-mini" (principle 5: always shown). */
function Who({ text }: { text: string }) {
  return text ? <div className="who"><Sparkles size={11} aria-hidden /> {text}</div> : null;
}

function AIBlock({ title, data, loading, live, onRun, onPage, cta, who }: {
  title: string; data: AIText | null; loading: boolean; live?: Live; onRun: (force: boolean) => void; onPage: (p: number) => void; cta: string;
  who: (stored?: string) => string;
}) {
  return (
    <section className="aiblock">
      <div className="sec-h"><h3>{title}</h3>
        {data && !loading && <>
          <button className="icon" title={t("common.copy")} aria-label={t("common.copy")} onClick={() => copyText(data.text)}><Copy size={15} /></button>
          <button className="icon" title={t("reader.regenerate")} aria-label={t("reader.regenerate")} onClick={() => onRun(true)}><RotateCw size={15} /></button>
        </>}</div>
      {loading ? <LiveText live={live} onPage={onPage} hint={t("reader.requesting")} />
        : data ? <Markdown text={data.text} onPage={onPage} />
        : <button className="ai" onClick={() => onRun(false)}><Sparkles size={15} aria-hidden />{cta}</button>}
      <Who text={who(data && !loading ? data.provider : undefined)} />
    </section>
  );
}

export default function Reader({ id, onSettings }: { id: string; onSettings: () => void }) {
  const [paper, setPaper] = useState<Paper | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [tab, setTab] = useState<Tab>(() => { const v = localStorage.getItem("snowlit.tab"); return TABS.some((x) => x[0] === v) ? v as Tab : "ai"; });
  const [panelOpen, setPanelOpen] = useState(() => localStorage.getItem("snowlit.panel") !== "closed");
  const openTab = (k: Tab) => { if (k === tab && panelOpen) setPanelOpen(false); else { setTab(k); setPanelOpen(true); } };
  const [cfg, setCfg] = useState<any>(null);
  const [dark, setDark] = useState(isDark);
  // last page and zoom are remembered per paper (falling back to the last zoom used anywhere)
  const posKey = `snowlit.pos.${id}`;
  const saved = (() => { try { return JSON.parse(localStorage.getItem(posKey) || "null"); } catch { return null; } })();
  const [zoom, setZoom] = useState(() => +(saved?.zoom || localStorage.getItem("snowlit.zoom") || 1));
  const [showOutline, setShowOutline] = useState(false);
  const restored = useRef(false);
  const [page, setPage] = useState(1);
  const [numPages, setNumPages] = useState(0);
  const [panelW, setPanelW] = useState(() => +(localStorage.getItem("snowlit.panelW") || 420));
  const [sel, setSel] = useState<Selection | null>(null);
  const [cap, setCap] = useState<Capture | null>(null);
  const [eqCap, setEqCap] = useState<Capture | null>(null);
  const [eqs, setEqs] = useState<Record<string, EqRegion[]>>({});
  const [cite, setCite] = useState<{ entry: RefEntry; x: number; y: number } | null>(null);
  const refs = useRef<Promise<RefEntry[]> | null>(null);
  const references = () => (refs.current ??= api.references(id).then((r) => r.entries).catch(() => { refs.current = null; return []; }));
  const onLink = async (l: LinkTarget) => {
    const e = entryAt(await references(), l.page, l.x, l.y, l.name);
    if (!e) return false;
    setCite({ entry: e, x: l.clientX, y: l.clientY });
    return true;
  };
  useEffect(() => { refs.current = null; setCite(null); restored.current = false; }, [id]);
  const onCite = async (c: CiteClick) => {
    const e = (await references()).find((x) => x.number === c.number);
    if (e) setCite({ entry: e, x: c.clientX, y: c.clientY });
  };
  const [captureMode, setCaptureMode] = useState(false);
  const [card, setCard] = useState<{ title: string; feature: string; provider?: string; text: string; loading: boolean; status?: string; x: number; y: number } | null>(null);
  const [s3, setS3] = useState<AIText | null>(null);
  const [sum, setSum] = useState<AIText | null>(null);
  const [aiHl, setAiHl] = useState<Highlight[]>([]);
  const [myHl, setMyHl] = useState<Highlight[]>([]);
  const [showAiHl, setShowAiHl] = useState(true);
  const [chats, setChats] = useState<Chat[]>([]);
  const [chatId, setChatId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [quote, setQuote] = useState<{ text: string; page: number } | null>(null);
  const [attach, setAttach] = useState<{ image: string; page: number } | null>(null);
  const [pageTr, setPageTr] = useState<Record<number, AIText>>({});
  const [live, setLive] = useState<Record<string, Live>>({});
  const pdf = useRef<PdfHandle>(null);
  const chatEnd = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const { busy, err, setErr, run } = useAsync();

  useEffect(() => {
    api.paper(id).then(setPaper).catch((e) => setErr(e.message));
    api.folders().then(setFolders);
    api.aiCached(id).then((c) => { setS3(c.summary3); setSum(c.summary); setAiHl(c.highlights?.items || []); });
    api.annotations(id).then((a) => setMyHl(a.items || []));
    setEqs({});
    let alive = true;
    api.equations(id).then((r) => alive && setEqs(r.pages || {})).catch(() => {});
    api.chats(id).then((cs) => { setChats(cs); setChatId(cs[0]?.id || null); });
    return () => { alive = false; };
  }, [id]);
  useEffect(() => { localStorage.setItem("snowlit.tab", tab); }, [tab]);
  useEffect(() => { localStorage.setItem("snowlit.panel", panelOpen ? "open" : "closed"); }, [panelOpen]);
  useEffect(() => { api.settings().then(setCfg).catch(() => {}); }, []);
  // Before a run: the connection the feature is set to. After: the connection that actually answered (stored).
  const who = (feature: string, stored?: string) => {
    const name = stored || cfg?.features?.[feature];
    const p = name && cfg?.providers?.[name];
    if (!p) return stored || "";
    const model = p.model === "@light" ? t("ai.lightModel") : p.model;
    return [name, typeLabel(p), model].filter(Boolean).join(" · ");
  };
  useEffect(() => { try { localStorage.setItem("snowlit.zoom", String(zoom)); } catch { /* ignore */ } }, [zoom]);
  useEffect(() => {
    if (!numPages || !restored.current) return;
    try { localStorage.setItem(posKey, JSON.stringify({ page, zoom })); } catch { /* ignore */ }
  }, [page, zoom, numPages]);
  useEffect(() => { if (numPages && !restored.current) setTimeout(() => { restored.current = true; }, 800); }, [numPages]);
  // Follow the conversation only while a message is being sent or answered, so the panel opens at the top.
  const followChat = useRef(false);
  useEffect(() => { if (followChat.current) chatEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [chats, busy.chat, live.chat?.text]);
  // Shortcut keys while text is selected in the PDF (shown in the selection menu).
  const selKeys = useRef<(e: KeyboardEvent) => void>(() => {});
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setCaptureMode(false); setSel(null); setCap(null); setCard(null); setCite(null); return; }
      selKeys.current(e);
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, []);

  const toPage = (n: number, text?: string) => pdf.current?.scrollToPage(n, text);
  const setLiveKey = (key: string, patch: Partial<Live>) => setLive((l) => ({ ...l, [key]: { ...{ text: "", status: "" }, ...l[key], ...patch } }));
  const runStream = <T = AIText,>(key: string, kind: string, body: unknown, force = false) =>
    run(key, async () => {
      setLiveKey(key, { text: "", status: "" });
      try {
        return await api.stream<T>(id, kind, body, {
          onDelta: (_, full) => setLiveKey(key, { text: full }),
          onStatus: (s) => setLiveKey(key, { status: s }),
        }, force);
      } finally { setLive((l) => { const n = { ...l }; delete n[key]; return n; }); }
    });
  const streamCard = async (title: string, kind: string, body: unknown, r: DOMRect) => {
    setCard({ title, feature: kind, text: "", loading: true, ...popAt(r) });
    try {
      const res = await api.stream(id, kind, body, {
        onDelta: (_, full) => setCard((c) => c && { ...c, text: full }),
        onStatus: (s) => setCard((c) => c && { ...c, status: s }),
      });
      setCard((c) => c && { ...c, text: res.text, provider: res.provider, loading: false });
    } catch (e: any) { setCard((c) => c && { ...c, text: (c.text ? c.text + "\n\n" : "") + "⚠ " + e.message, loading: false }); }
  };
  const saveMine = (items: Highlight[]) => { setMyHl(items); api.saveAnnotations(id, items); };

  const popAt = (r: DOMRect) => ({ x: Math.min(innerWidth - 440, Math.max(8, r.left)), y: Math.min(innerHeight - 160, r.bottom + 8) });

  const explainSel = (s: { text: string; page: number; rect: DOMRect }, image?: string) => {
    setSel(null); setCap(null);
    streamCard(t("reader.card.explain"), "explain", { text: s.text, page: s.page, image }, s.rect);
  };
  const translateSel = (s: Selection) => {
    setSel(null);
    streamCard(t("reader.card.translate"), "translate", { text: s.text, page: s.page }, s.rect);
  };
  const askSel = (s: Selection) => { setQuote({ text: s.text, page: s.page }); setTab("ai"); setPanelOpen(true); setSel(null); setTimeout(() => composer.current?.focus(), 0); };
  const highlightSel = (s: Selection, color: string) => {
    saveMine([...myHl, { id: "m_" + Math.random().toString(36).slice(2, 10), text: s.text, page: s.page, category: "mine", color, mine: true }]);
    window.getSelection()?.removeAllRanges(); setSel(null);
  };

  const sendChat = async () => {
    const msg = draft.trim();
    if (!msg && !attach) return;
    let cid = chatId;
    if (!cid) { const c = await api.newChat(id); setChats((cs) => [c, ...cs]); cid = c.id; setChatId(c.id); }
    const q = quote, a = attach;
    followChat.current = true;
    const text = msg || t("reader.explainRegionPrompt");
    setDraft(""); setQuote(null); setAttach(null);
    // optimistic user bubble
    setChats((cs) => cs.map((c) => c.id === cid ? { ...c, messages: [...c.messages, { role: "user", content: (q ? `> ${q.text}\n\n` : "") + text, has_image: !!a }] } : c));
    const res = await run("chat", async () => {
      setLiveKey("chat", { text: "", status: "" });
      try {
        return await api.streamChat(id, cid!, text, {
          quote: q?.text, page: q?.page ?? a?.page, images: a ? [a.image] : undefined }, {
          onDelta: (_, full) => setLiveKey("chat", { text: full }),
          onStatus: (s) => setLiveKey("chat", { status: s }),
        });
      } finally { setLive((l) => { const n = { ...l }; delete n.chat; return n; }); }
    });
    if (res) setChats((cs) => cs.map((c) => (c.id === res.id ? res : c)));
    else setChats((cs) => cs.map((c) => c.id === cid ? { ...c, messages: c.messages.slice(0, -1) } : c));
    setTimeout(() => { followChat.current = false; }, 300);
  };

  const curChat = chats.find((c) => c.id === chatId);
  const shownHl = [...(showAiHl ? aiHl : []), ...myHl];
  selKeys.current = (e) => {
    if (!sel || e.metaKey || e.ctrlKey || e.altKey) return;
    const el = e.target as HTMLElement;
    if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable)) return;
    // e.code is the physical key, so E/T/H also work with a Korean (or any non-Latin) input source.
    if (e.code === "KeyE") { e.preventDefault(); explainSel(sel); }
    else if (e.code === "KeyT") { e.preventDefault(); translateSel(sel); }
    else if (e.code === "KeyH") { e.preventDefault(); highlightSel(sel, "yellow"); }
    else if (e.key === "Enter") { e.preventDefault(); askSel(sel); }
  };
  if (!paper) return <div className="center-msg">{err ? <p className="err">{err}</p> : <span className="spin" />}</div>;
  const runHighlights = () => run("hl", () => api.ai<{ items: Highlight[] }>(id, "highlights", {}, aiHl.length > 0)).then((r) => { if (r) { setAiHl(r.items); setShowAiHl(true); } });
  const translatePage = (force = false) => runStream("tp", "translate-page", { page }, force).then((r) => r && setPageTr((o) => ({ ...o, [page]: r })));
  const b = paper.bib;

  return (
    <div className="reader">
      <nav className="rail left">
        <button className="logo" title={t("reader.back")} aria-label={t("reader.back")} onClick={() => go("/")}>S</button>
        <button className="icon" title={t("reader.back")} aria-label={t("reader.back")} onClick={() => go("/")}><LibraryIcon size={19} /></button>
        <button className={"icon" + (showOutline ? " on" : "")} title={t("reader.outlineTitle")} aria-label={t("reader.outlineTitle")} onClick={() => setShowOutline(!showOutline)}><ListTree size={19} /></button>
        <span className="spacer" />
        <button className="icon" title={t("reader.theme")} aria-label={t("reader.theme")} onClick={() => { setTheme(dark ? "light" : "dark"); setDark(!dark); }}>{dark ? <Sun size={18} /> : <Moon size={18} />}</button>
        <button className="icon" title={t("common.settings")} aria-label={t("common.settings")} onClick={onSettings}><SettingsIcon size={18} /></button>
      </nav>

      <div className="rcenter">
        <header className="rbar">
          <div className="rtitle" title={paper.title}>{paper.title || t("common.untitled")}
            <small>{paper.authors.length > 3 ? t("common.etAl", { authors: paper.authors.slice(0, 3).join(", ") }) : paper.authors.join(", ")} · {paper.venue} {paper.venue?.includes(paper.year) ? "" : paper.year}</small></div>
          <div className="rtools">
            <span className="pager"><input aria-label={t("reader.pageInput")} value={page} onChange={(e) => { const n = +e.target.value; if (n >= 1 && n <= numPages) toPage(n); }} /> / {numPages}</span>
            <span className="vsep" />
            <button className="icon" aria-label={t("reader.zoomOut")} title={t("reader.zoomOut")} onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))}><Minus size={16} /></button>
            <span className="zoom">{Math.round(zoom * 100)}%</span>
            <button className="icon" aria-label={t("reader.zoomIn")} title={t("reader.zoomIn")} onClick={() => setZoom((z) => Math.min(2.5, +(z + 0.1).toFixed(2)))}><Plus size={16} /></button>
            <span className="vsep" />
            <button className={aiHl.length && showAiHl ? "ghost" : "ai"} disabled={!!busy.hl} title={t("reader.aiHighlights") + " · " + who("highlights")}
              onClick={() => aiHl.length ? setShowAiHl(!showAiHl) : runHighlights()}>
              {busy.hl ? <span className="spin" /> : <Sparkles size={15} aria-hidden />}<span className="lbl">{t("reader.aiHighlights")}</span></button>
            <button className={captureMode ? "" : "ghost"} title={t("reader.captureTitle")} onClick={() => setCaptureMode(!captureMode)}><Crop size={15} aria-hidden /><span className="lbl">{t("reader.capture")}</span></button>
            <button className={pageTr[page] ? "ghost" : "ai"} title={t("reader.translatePageTool") + " · " + who("translate")} onClick={() => { setTab("translate"); setPanelOpen(true); if (!pageTr[page] && !busy.tp) translatePage(); }}><Languages size={15} aria-hidden /><span className="lbl">{t("reader.translatePageTool")}</span></button>
          </div>
          <div className="rend"><CopyBibButton paper={paper} /></div>
        </header>
        <div className="rbody">
          <div className="rpdf">
            {paper.has_pdf ? (
              <PdfView ref={pdf} url={api.pdfUrl(id)} zoom={zoom} highlights={shownHl} captureMode={captureMode}
                onPage={setPage} onNumPages={setNumPages} onSelect={setSel}
                onCapture={(c) => setCap(c)} onCaptureEnd={() => setCaptureMode(false)} onLink={onLink} onCite={onCite}
                previewText={async (l) => entryAt(await references(), l.page, l.x, l.y, l.name)?.text ?? null}
                showOutline={showOutline} onCloseOutline={() => setShowOutline(false)} initialPage={saved?.page}
                equations={eqs} onEquation={(c) => { setSel(null); setCap(null); setEqCap(c); }} />
            ) : (
              <div className="center-msg">
                <p>{t("reader.noPdf")}</p>
                {paper.url && <p><a href={paper.url} target="_blank" rel="noreferrer">{t("reader.openSource")}</a></p>}
                <label className="btn">{t("reader.attachPdf")}<input type="file" accept="application/pdf" hidden
                  onChange={async (e) => { const f = e.target.files?.[0]; if (f) setPaper(await api.attachPdf(id, f)); }} /></label>
              </div>
            )}
            {sel && (
              <div className="selmenu" role="menu" style={{ left: Math.min(innerWidth - 220, Math.max(8, sel.rect.left)), top: Math.min(innerHeight - 200, sel.rect.bottom + 8) }}
                onMouseDown={(e) => e.preventDefault()}>
                <button role="menuitem" onClick={() => explainSel(sel)}><Lightbulb size={15} aria-hidden /><span className="l">{t("reader.sel.explain")}</span><kbd>E</kbd></button>
                <button role="menuitem" onClick={() => translateSel(sel)}><Languages size={15} aria-hidden /><span className="l">{t("reader.sel.translate")}</span><kbd>T</kbd></button>
                <button role="menuitem" onClick={() => highlightSel(sel, "yellow")}><Highlighter size={15} aria-hidden /><span className="l">{t("reader.highlight")}</span>
                  <span className="swatches">{COLORS.map((c) => <span key={c} className="swatch" role="button" aria-label={t("reader.highlight")} style={{ background: SWATCH[c] }}
                    onClick={(e) => { e.stopPropagation(); highlightSel(sel, c); }} />)}</span><kbd>H</kbd></button>
                <button role="menuitem" onClick={() => askSel(sel)}><MessageSquare size={15} aria-hidden /><span className="l">{t("reader.sel.ask")}</span><kbd>Enter</kbd></button>
                <button role="menuitem" onClick={() => { copyText(sel.text); setSel(null); }}><Copy size={15} aria-hidden /><span className="l">{t("common.copy")}</span><kbd>{MAC ? "⌘C" : "Ctrl+C"}</kbd></button>
              </div>
            )}
            {cap && (
              <div className="popover" style={{ left: Math.min(innerWidth - 300, cap.rect.left), top: Math.min(innerHeight - 60, cap.rect.bottom + 8) }}>
                <img className="cap-thumb" src={"data:image/png;base64," + cap.image} />
                <button onClick={() => explainSel({ text: t("reader.regionImageText"), page: cap.page, rect: cap.rect }, cap.image)}>{t("reader.sel.explain")}</button>
                <button onClick={() => { setEqCap(cap); setCap(null); }} title={t("reader.latexTitle")}>LaTeX</button>
                <button onClick={() => { setAttach({ image: cap.image, page: cap.page }); setTab("ai"); setPanelOpen(true); setCap(null); }}>{t("reader.attachToChat")}</button>
                <button className="icon" aria-label={t("common.close")} onClick={() => setCap(null)}><X size={15} /></button>
              </div>
            )}
            {eqCap && <EquationDialog paperId={id} cap={eqCap} onClose={() => setEqCap(null)} />}
            {cite && <CitationCard paperId={id} entry={cite.entry} at={{ x: cite.x, y: cite.y }} onClose={() => setCite(null)}
              onJump={(e) => { setCite(null); pdf.current?.scrollToPage(e.page, undefined, e.rect[1]); }}
              onOpen={(pid) => { setCite(null); go(`/paper/${pid}`); }} />}
            {card && (
              <div className="card-float" style={{ left: card.x, top: card.y }}>
                <div className="sec-h"><h3>{card.title}</h3>
                  {!card.loading && card.text && <button className="icon" aria-label={t("common.copy")} title={t("common.copy")} onClick={() => copyText(card.text)}><Copy size={15} /></button>}
                  <button className="icon" aria-label={t("common.close")} title={t("common.close")} onClick={() => setCard(null)}><X size={15} /></button></div>
                {card.loading ? <LiveText live={{ text: card.text, status: card.status || "" }} onPage={(n) => toPage(n)} /> : <Markdown text={card.text} onPage={(n) => toPage(n)} />}
                <Who text={who(card.feature, card.provider)} />
              </div>
            )}
          </div>

          {panelOpen && <div className="resizer" onMouseDown={(e) => {
            const x0 = e.clientX, w0 = panelW;
            const mv = (ev: MouseEvent) => setPanelW(Math.min(800, Math.max(300, w0 - (ev.clientX - x0))));
            const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); localStorage.setItem("snowlit.panelW", String(panelW)); };
            addEventListener("mousemove", mv); addEventListener("mouseup", up);
          }} />}

          {panelOpen && <aside className="rpanel" style={{ width: panelW }}>
            <div className="panel-h">{t(TABS.find((x) => x[0] === tab)![1])}</div>
            <div className="tabbody">
              {err && <div className="notice warn">{err} <button className="link" onClick={onSettings}>{t("reader.openAISettings")}</button>
                <button className="link" onClick={() => setErr("")}>{t("common.close")}</button></div>}

              {tab === "ai" && <>
                <section className="bibcard">
                  <div className="sec-h"><h3>{t("reader.bibCard")}</h3>
                    <button className="link" onClick={() => setTab("bib")}>{t("reader.bibMore")}</button></div>
                  <div className="row wrap"><BibBadge status={b.status} preprint={b.is_preprint} />{b.key && <code className="key">{b.key}</code>}</div>
                </section>
                <AIBlock title={t("reader.summary3")} data={s3} loading={!!busy.s3} live={live.s3} cta={t("reader.summary3Cta")} onPage={toPage} who={(s) => who("summary", s)}
                  onRun={(f) => runStream("s3", "summary3", {}, f).then((r) => r && setS3(r))} />
                <AIBlock title={t("reader.summary")} data={sum} loading={!!busy.sum} live={live.sum} cta={t("reader.summaryCta")} onPage={toPage} who={(s) => who("summary", s)}
                  onRun={(f) => runStream("sum", "summary", {}, f).then((r) => r && setSum(r))} />
                {paper.abstract && <section className="aiblock"><details><summary className="muted">{t("reader.abstract")}</summary><p className="abstract">{paper.abstract}</p></details></section>}
                <section className="chat">
                  <div className="sec-h chat-head"><h3>{t("reader.tab.chat")}</h3>
                    <select value={chatId || ""} onChange={(e) => setChatId(e.target.value || null)}>
                      {!chats.length && <option value="">{t("reader.newChat")}</option>}
                      {chats.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
                    </select>
                    <button className="icon" title={t("reader.newChat")} aria-label={t("reader.newChat")} onClick={async () => { const c = await api.newChat(id); setChats([c, ...chats]); setChatId(c.id); }}><Plus size={15} /></button>
                    {chatId && <button className="icon" title={t("common.delete")} aria-label={t("common.delete")} onClick={async () => { if (!confirm(t("reader.deleteChatConfirm"))) return; await api.deleteChat(id, chatId); const rest = chats.filter((c) => c.id !== chatId); setChats(rest); setChatId(rest[0]?.id || null); }}><X size={15} /></button>}
                  </div>
                  <div className="msgs">
                    {!curChat?.messages.length && <p className="hint">{t("reader.chatHint")}</p>}
                    {curChat?.messages.map((m, i) => (
                      <div key={i} className={"msg " + m.role}>
                        {m.role === "assistant" ? <Markdown text={m.content} onPage={toPage} /> : <div className="utext">{m.has_image && <span className="badge muted">{t("reader.image")}</span>} {m.content}</div>}
                        {m.role === "assistant" && <div className="prov">{m.provider}{m.routed ? ` · Jev: ${m.routed}` : ""}</div>}
                      </div>
                    ))}
                    {busy.chat && <div className="msg assistant"><LiveText live={live.chat} onPage={toPage} hint={t("reader.answering")} /></div>}
                    <div ref={chatEnd} />
                  </div>
                </section>
              </>}

              {tab === "highlights" && <>
                <section className="aiblock">
                  <div className="sec-h"><h3>{t("reader.aiHighlights")}</h3>
                    <label className="check"><input type="checkbox" checked={showAiHl} onChange={(e) => setShowAiHl(e.target.checked)} /> {t("reader.showInText")}</label></div>
                  <div className="legend">{Object.entries(CAT_LABEL).map(([k, l]) => <span key={k} className={"hl hl-" + k}>{t(l)}</span>)}</div>
                  {busy.hl ? <p className="muted"><span className="spin" /> {t("reader.picking")}</p>
                    : <button className={aiHl.length ? "link" : "ai"} onClick={runHighlights}>
                        {!aiHl.length && <Sparkles size={15} aria-hidden />}{t(aiHl.length ? "reader.repick" : "reader.autoHighlight")}</button>}
                  <Who text={who("highlights")} />
                  {Object.keys(CAT_LABEL).map((cat) => {
                    const xs = aiHl.filter((h) => h.category === cat);
                    if (!xs.length) return null;
                    return <div key={cat}><h4>{t(CAT_LABEL[cat])}</h4>
                      {xs.map((h) => <div key={h.id} className={"hlitem hlb-" + cat} onClick={() => toPage(h.page, h.text)}>{h.text}<small> p.{h.page}</small></div>)}</div>;
                  })}
                </section>
                <section className="aiblock">
                  <h3>{t("reader.myHighlights")}</h3>
                  {!myHl.length && <p className="hint">{t("reader.myHighlightsHint")}</p>}
                  {myHl.map((h) => (
                    <div key={h.id} className={"hlitem hlb-" + (h.color || "yellow")}>
                      <div onClick={() => toPage(h.page, h.text)}>{h.text}<small> p.{h.page}</small></div>
                      <input className="note" placeholder={t("reader.note")} value={h.note || ""} onChange={(e) => saveMine(myHl.map((x) => x.id === h.id ? { ...x, note: e.target.value } : x))} />
                      <button className="link danger" onClick={() => saveMine(myHl.filter((x) => x.id !== h.id))}>{t("common.delete")}</button>
                    </div>
                  ))}
                </section>
              </>}

              {tab === "translate" && <section className="aiblock">
                <div className="sec-h"><h3>{t("reader.pageTranslation", { page })}</h3>
                  {pageTr[page] && <button className="icon" title={t("reader.retranslate")} aria-label={t("reader.retranslate")} onClick={() => translatePage(true)}><RotateCw size={15} /></button>}</div>
                <p className="hint">{t("reader.translateHint")}</p>
                {busy.tp ? <LiveText live={live.tp} onPage={toPage} hint={t("reader.translateRequesting")} />
                  : pageTr[page] ? <Markdown text={pageTr[page].text} onPage={toPage} />
                  : <button className="ai" onClick={() => translatePage()}><Sparkles size={15} aria-hidden />{t("reader.translatePage")}</button>}
                <Who text={who("translate", busy.tp ? undefined : pageTr[page]?.provider)} />
              </section>}

              {tab === "bib" && <>
                <section className="aiblock"><h3>BibTeX</h3><BibPanel paper={paper} onChange={setPaper} /></section>
                <section className="aiblock">
                  <h3>{t("common.folders")}</h3>
                  <div className="folderpick">
                    {folders.map((f) => (
                      <label key={f.id} className="check">
                        <input type="checkbox" checked={paper.folders.includes(f.id)} onChange={async (e) => {
                          const next = e.target.checked ? [...paper.folders, f.id] : paper.folders.filter((x) => x !== f.id);
                          setPaper(await api.patchPaper(id, { folders: next }));
                        }} /> {pathOf(f, folders)}
                      </label>
                    ))}
                    {!folders.length && <p className="hint">{t("reader.noFolders")}</p>}
                  </div>
                </section>
              </>}
            </div>
            {tab === "ai" && <div className="dock composer">
              {quote && <div className="quote">“{quote.text.slice(0, 220)}{quote.text.length > 220 ? "…" : ""}” <small>p.{quote.page}</small><button className="icon" aria-label={t("common.close")} onClick={() => setQuote(null)}><X size={13} /></button></div>}
              {attach && <div className="quote"><img className="cap-thumb" src={"data:image/png;base64," + attach.image} /> <small>p.{attach.page}</small><button className="icon" aria-label={t("common.close")} onClick={() => setAttach(null)}><X size={13} /></button></div>}
              <div className="box">
                <textarea ref={composer} rows={1} value={draft} placeholder={t("reader.chatPlaceholder")} onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); sendChat(); } }} />
                <button onClick={sendChat} disabled={!!busy.chat} aria-label={t("reader.send")} title={t("reader.send")}><Send size={15} /></button>
              </div>
              <Who text={who("chat") + (cfg?.jev?.enabled && cfg?.jev?.route_chat ? " · Jev" : "")} />
            </div>}
          </aside>}
        </div>
      </div>

      <nav className="rail right" aria-label={t("reader.panels")}>
        {TABS.map(([k, l, Icon]) =>
          <button key={k} className={"icon" + (panelOpen && tab === k ? " on" : "")} title={t(l)} aria-label={t(l)} aria-pressed={panelOpen && tab === k} onClick={() => openTab(k)}><Icon size={19} /></button>)}
      </nav>
    </div>
  );
}

function pathOf(f: Folder, all: Folder[]): string {
  const parts = [f.name];
  let p = f.parent;
  let guard = 0;
  while (p && guard++ < 20) { const x = all.find((y) => y.id === p); if (!x) break; parts.unshift(x.name); p = x.parent; }
  return parts.join(" / ");
}
