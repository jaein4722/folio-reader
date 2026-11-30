import { useEffect, useRef, useState } from "react";
import { AIText, api, Chat, Folder, Highlight, Paper } from "./api";
import { go } from "./main";
import PdfView, { Capture, PdfHandle, Selection } from "./PdfView";
import Markdown from "./Markdown";
import BibPanel, { CopyBibButton } from "./BibPanel";
import { copyText } from "./clipboard";
import EquationDialog from "./Equation";
import CitationCard, { entryAt } from "./Citation";
import type { EqRegion, RefEntry } from "./api";
import type { CiteClick, LinkTarget } from "./PdfView";

type Tab = "summary" | "chat" | "highlights" | "translate" | "bib";
const CAT_LABEL: Record<string, string> = { contribution: "기여", method: "방법", result: "결과", limitation: "한계" };
const COLORS = ["yellow", "green", "blue", "pink"];
const SWATCH: Record<string, string> = { yellow: "#ffe146", green: "#6ed282", blue: "#6eaaff", pink: "#ff82be" };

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
  return <p className="muted"><span className="spin" /> {live?.status || hint || "생각 중…"}</p>;
}

function AIBlock({ title, data, loading, live, onRun, onPage, cta }: {
  title: string; data: AIText | null; loading: boolean; live?: Live; onRun: (force: boolean) => void; onPage: (p: number) => void; cta: string;
}) {
  return (
    <section className="aiblock">
      <div className="row between"><h3>{title}</h3>
        {data && !loading && <button className="link" onClick={() => onRun(true)}>다시 생성</button>}</div>
      {loading ? <LiveText live={live} onPage={onPage} hint="요청 중…" />
        : data ? <><Markdown text={data.text} onPage={onPage} /><div className="prov">{data.provider}</div></>
        : <button onClick={() => onRun(false)}>{cta}</button>}
    </section>
  );
}

export default function Reader({ id, onSettings }: { id: string; onSettings: () => void }) {
  const [paper, setPaper] = useState<Paper | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [tab, setTab] = useState<Tab>(() => (localStorage.getItem("folio.tab") as Tab) || "summary");
  // last page and zoom are remembered per paper (falling back to the last zoom used anywhere)
  const posKey = `folio.pos.${id}`;
  const saved = (() => { try { return JSON.parse(localStorage.getItem(posKey) || "null"); } catch { return null; } })();
  const [zoom, setZoom] = useState(() => +(saved?.zoom || localStorage.getItem("folio.zoom") || 1));
  const [showOutline, setShowOutline] = useState(false);
  const restored = useRef(false);
  const [page, setPage] = useState(1);
  const [numPages, setNumPages] = useState(0);
  const [panelW, setPanelW] = useState(() => +(localStorage.getItem("folio.panelW") || 420));
  const [sel, setSel] = useState<Selection | null>(null);
  const [cap, setCap] = useState<Capture | null>(null);
  const [eqCap, setEqCap] = useState<Capture | null>(null);
  const [eqs, setEqs] = useState<Record<string, EqRegion[]>>({});
  const [cite, setCite] = useState<{ entry: RefEntry; x: number; y: number } | null>(null);
  const refs = useRef<Promise<RefEntry[]> | null>(null);
  const references = () => (refs.current ??= api.references(id).then((r) => r.entries).catch(() => { refs.current = null; return []; }));
  const onLink = async (t: LinkTarget) => {
    const e = entryAt(await references(), t.page, t.x, t.y, t.name);
    if (!e) return false;
    setCite({ entry: e, x: t.clientX, y: t.clientY });
    return true;
  };
  useEffect(() => { refs.current = null; setCite(null); restored.current = false; }, [id]);
  const onCite = async (c: CiteClick) => {
    const e = (await references()).find((x) => x.number === c.number);
    if (e) setCite({ entry: e, x: c.clientX, y: c.clientY });
  };
  const [captureMode, setCaptureMode] = useState(false);
  const [card, setCard] = useState<{ title: string; text: string; loading: boolean; status?: string; x: number; y: number } | null>(null);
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
  useEffect(() => { localStorage.setItem("folio.tab", tab); }, [tab]);
  useEffect(() => { try { localStorage.setItem("folio.zoom", String(zoom)); } catch { /* ignore */ } }, [zoom]);
  useEffect(() => {
    if (!numPages || !restored.current) return;
    try { localStorage.setItem(posKey, JSON.stringify({ page, zoom })); } catch { /* ignore */ }
  }, [page, zoom, numPages]);
  useEffect(() => { if (numPages && !restored.current) setTimeout(() => { restored.current = true; }, 800); }, [numPages]);
  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [chats, chatId, busy.chat, live.chat?.text]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setCaptureMode(false); setSel(null); setCap(null); setCard(null); setCite(null); }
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
          onStatus: (t) => setLiveKey(key, { status: t }),
        }, force);
      } finally { setLive((l) => { const n = { ...l }; delete n[key]; return n; }); }
    });
  const streamCard = async (title: string, kind: string, body: unknown, r: DOMRect) => {
    setCard({ title, text: "", loading: true, ...popAt(r) });
    try {
      const res = await api.stream(id, kind, body, {
        onDelta: (_, full) => setCard((c) => c && { ...c, text: full }),
        onStatus: (t) => setCard((c) => c && { ...c, status: t }),
      });
      setCard((c) => c && { ...c, text: res.text, loading: false });
    } catch (e: any) { setCard((c) => c && { ...c, text: (c.text ? c.text + "\n\n" : "") + "⚠ " + e.message, loading: false }); }
  };
  const saveMine = (items: Highlight[]) => { setMyHl(items); api.saveAnnotations(id, items); };

  const popAt = (r: DOMRect) => ({ x: Math.min(innerWidth - 440, Math.max(8, r.left)), y: Math.min(innerHeight - 160, r.bottom + 8) });

  const explainSel = (s: { text: string; page: number; rect: DOMRect }, image?: string) => {
    setSel(null); setCap(null);
    streamCard("설명", "explain", { text: s.text, page: s.page, image }, s.rect);
  };
  const translateSel = (s: Selection) => {
    setSel(null);
    streamCard("번역", "translate", { text: s.text, page: s.page }, s.rect);
  };
  const askSel = (s: Selection) => { setQuote({ text: s.text, page: s.page }); setTab("chat"); setSel(null); };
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
    setDraft(""); setQuote(null); setAttach(null);
    // optimistic user bubble
    setChats((cs) => cs.map((c) => c.id === cid ? { ...c, messages: [...c.messages, { role: "user", content: (q ? `> ${q.text}\n\n` : "") + (msg || "이 영역을 설명해 줘"), has_image: !!a }] } : c));
    const res = await run("chat", async () => {
      setLiveKey("chat", { text: "", status: "" });
      try {
        return await api.streamChat(id, cid!, msg || "이 영역을 설명해 줘", {
          quote: q?.text, page: q?.page ?? a?.page, images: a ? [a.image] : undefined }, {
          onDelta: (_, full) => setLiveKey("chat", { text: full }),
          onStatus: (t) => setLiveKey("chat", { status: t }),
        });
      } finally { setLive((l) => { const n = { ...l }; delete n.chat; return n; }); }
    });
    if (res) setChats((cs) => cs.map((c) => (c.id === res.id ? res : c)));
    else setChats((cs) => cs.map((c) => c.id === cid ? { ...c, messages: c.messages.slice(0, -1) } : c));
  };

  const curChat = chats.find((c) => c.id === chatId);
  const shownHl = [...(showAiHl ? aiHl : []), ...myHl];
  if (!paper) return <div className="center-msg">{err ? <p className="err">{err}</p> : <span className="spin" />}</div>;

  return (
    <div className="reader">
      <header className="rbar">
        <button className="ghost" onClick={() => go("/")}>← 라이브러리</button>
        <div className="rtitle" title={paper.title}>{paper.title || "제목 없음"}
          <small>{paper.authors.slice(0, 3).join(", ")}{paper.authors.length > 3 ? " 외" : ""} · {paper.venue} {paper.venue?.includes(paper.year) ? "" : paper.year}</small></div>
        <div className="rtools">
          <span className="pager"><input value={page} onChange={(e) => { const n = +e.target.value; if (n >= 1 && n <= numPages) toPage(n); }} /> / {numPages}</span>
          <button className="ghost" onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))}>−</button>
          <span className="zoom">{Math.round(zoom * 100)}%</span>
          <button className="ghost" onClick={() => setZoom((z) => Math.min(2.5, +(z + 0.1).toFixed(2)))}>＋</button>
          <button className={showOutline ? "" : "ghost"} title="PDF 목차" onClick={() => setShowOutline(!showOutline)}>목차</button>
          <button className={captureMode ? "" : "ghost"} title="그림·표·수식 영역 캡처" onClick={() => setCaptureMode(!captureMode)}>⬚ 영역</button>
          <CopyBibButton paper={paper} />
          <button className="ghost" onClick={onSettings}>설정</button>
        </div>
      </header>
      <div className="rbody">
        <div className="rpdf">
          {paper.has_pdf ? (
            <PdfView ref={pdf} url={api.pdfUrl(id)} zoom={zoom} highlights={shownHl} captureMode={captureMode}
              onPage={setPage} onNumPages={setNumPages} onSelect={setSel}
              onCapture={(c) => setCap(c)} onCaptureEnd={() => setCaptureMode(false)} onLink={onLink} onCite={onCite}
              previewText={async (t) => entryAt(await references(), t.page, t.x, t.y, t.name)?.text ?? null}
              showOutline={showOutline} onCloseOutline={() => setShowOutline(false)} initialPage={saved?.page}
              equations={eqs} onEquation={(c) => { setSel(null); setCap(null); setEqCap(c); }} />
          ) : (
            <div className="center-msg">
              <p>이 논문에는 PDF가 없습니다.</p>
              {paper.url && <p><a href={paper.url} target="_blank" rel="noreferrer">원문 페이지 열기</a></p>}
              <label className="btn">PDF 첨부<input type="file" accept="application/pdf" hidden
                onChange={async (e) => { const f = e.target.files?.[0]; if (f) setPaper(await api.attachPdf(id, f)); }} /></label>
            </div>
          )}
          {sel && (
            <div className="popover" style={{ left: Math.min(innerWidth - 360, Math.max(8, sel.rect.left)), top: Math.max(8, sel.rect.top - 54) }}
              onMouseDown={(e) => e.preventDefault()}>
              <button onClick={() => explainSel(sel)}>설명</button>
              <button onClick={() => translateSel(sel)}>번역</button>
              <button onClick={() => askSel(sel)}>질문</button>
              <span className="sep" />
              {COLORS.map((c) => <button key={c} className="swatch" style={{ background: SWATCH[c] }} title="하이라이트" onClick={() => highlightSel(sel, c)} />)}
              <span className="sep" />
              <button onClick={() => { copyText(sel.text); setSel(null); }}>복사</button>
            </div>
          )}
          {cap && (
            <div className="popover" style={{ left: Math.min(innerWidth - 300, cap.rect.left), top: Math.min(innerHeight - 60, cap.rect.bottom + 8) }}>
              <img className="cap-thumb" src={"data:image/png;base64," + cap.image} />
              <button onClick={() => explainSel({ text: "(선택한 영역의 이미지)", page: cap.page, rect: cap.rect }, cap.image)}>설명</button>
              <button onClick={() => { setEqCap(cap); setCap(null); }} title="수식을 LaTeX로 읽어 복사">LaTeX</button>
              <button onClick={() => { setAttach({ image: cap.image, page: cap.page }); setTab("chat"); setCap(null); }}>채팅에 첨부</button>
              <button className="ghost" onClick={() => setCap(null)}>✕</button>
            </div>
          )}
          {eqCap && <EquationDialog paperId={id} cap={eqCap} onClose={() => setEqCap(null)} />}
          {cite && <CitationCard paperId={id} entry={cite.entry} at={{ x: cite.x, y: cite.y }} onClose={() => setCite(null)}
            onJump={(e) => { setCite(null); pdf.current?.scrollToPage(e.page, undefined, e.rect[1]); }}
            onOpen={(pid) => { setCite(null); go(`/paper/${pid}`); }} />}
          {card && (
            <div className="card-float" style={{ left: card.x, top: card.y }}>
              <div className="row between"><b>{card.title}</b>
                <span>
                  {!card.loading && card.text && <button className="link" onClick={() => copyText(card.text)}>복사</button>}
                  <button className="link" onClick={() => setCard(null)}>닫기</button>
                </span></div>
              {card.loading ? <LiveText live={{ text: card.text, status: card.status || "" }} onPage={(n) => toPage(n)} /> : <Markdown text={card.text} onPage={(n) => toPage(n)} />}
            </div>
          )}
        </div>

        <div className="resizer" onMouseDown={(e) => {
          const x0 = e.clientX, w0 = panelW;
          const mv = (ev: MouseEvent) => setPanelW(Math.min(800, Math.max(300, w0 - (ev.clientX - x0))));
          const up = () => { removeEventListener("mousemove", mv); removeEventListener("mouseup", up); localStorage.setItem("folio.panelW", String(panelW)); };
          addEventListener("mousemove", mv); addEventListener("mouseup", up);
        }} />

        <aside className="rpanel" style={{ width: panelW }}>
          <nav className="tabs">
            {([["summary", "요약"], ["chat", "질문"], ["highlights", "하이라이트"], ["translate", "번역"], ["bib", "서지·폴더"]] as [Tab, string][]).map(([k, l]) =>
              <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
          </nav>
          <div className="tabbody">
            {err && <div className="notice warn">{err} <button className="link" onClick={() => setErr("")}>닫기</button></div>}

            {tab === "summary" && <>
              <AIBlock title="3줄 요약" data={s3} loading={!!busy.s3} live={live.s3} cta="3줄 요약 만들기" onPage={toPage}
                onRun={(f) => runStream("s3", "summary3", {}, f).then((r) => r && setS3(r))} />
              <AIBlock title="상세 요약" data={sum} loading={!!busy.sum} live={live.sum} cta="상세 요약 만들기" onPage={toPage}
                onRun={(f) => runStream("sum", "summary", {}, f).then((r) => r && setSum(r))} />
              {paper.abstract && <section className="aiblock"><h3>초록</h3><p className="abstract">{paper.abstract}</p></section>}
            </>}

            {tab === "chat" && <div className="chat">
              <div className="row between chat-head">
                <select value={chatId || ""} onChange={(e) => setChatId(e.target.value || null)}>
                  {!chats.length && <option value="">새 대화</option>}
                  {chats.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
                </select>
                <span>
                  <button className="link" onClick={async () => { const c = await api.newChat(id); setChats([c, ...chats]); setChatId(c.id); }}>새 대화</button>
                  {chatId && <button className="link danger" onClick={async () => { if (!confirm("이 대화를 삭제할까요?")) return; await api.deleteChat(id, chatId); const rest = chats.filter((c) => c.id !== chatId); setChats(rest); setChatId(rest[0]?.id || null); }}>삭제</button>}
                </span>
              </div>
              <div className="msgs">
                {!curChat?.messages.length && <p className="hint">논문 전체를 읽은 상태로 답합니다. 본문을 드래그해 “질문”을 누르거나, ⬚ 영역으로 그림을 캡처해 물어볼 수 있어요.</p>}
                {curChat?.messages.map((m, i) => (
                  <div key={i} className={"msg " + m.role}>
                    {m.role === "assistant" ? <Markdown text={m.content} onPage={toPage} /> : <div className="utext">{m.has_image && <span className="badge muted">이미지</span>} {m.content}</div>}
                    {m.role === "assistant" && <div className="prov">{m.provider}{m.routed ? ` · Jev: ${m.routed}` : ""}</div>}
                  </div>
                ))}
                {busy.chat && <div className="msg assistant"><LiveText live={live.chat} onPage={toPage} hint="답변 작성 중…" /></div>}
                <div ref={chatEnd} />
              </div>
              <div className="composer">
                {quote && <div className="quote">“{quote.text.slice(0, 220)}{quote.text.length > 220 ? "…" : ""}” <small>p.{quote.page}</small><button className="link" onClick={() => setQuote(null)}>✕</button></div>}
                {attach && <div className="quote"><img className="cap-thumb" src={"data:image/png;base64," + attach.image} /> <small>p.{attach.page}</small><button className="link" onClick={() => setAttach(null)}>✕</button></div>}
                <textarea value={draft} placeholder="논문에 대해 질문하세요 (Enter 전송, Shift+Enter 줄바꿈)" onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); sendChat(); } }} />
                <button onClick={sendChat} disabled={!!busy.chat}>보내기</button>
              </div>
            </div>}

            {tab === "highlights" && <>
              <section className="aiblock">
                <div className="row between"><h3>AI 하이라이트</h3>
                  <label className="check"><input type="checkbox" checked={showAiHl} onChange={(e) => setShowAiHl(e.target.checked)} /> 본문에 표시</label></div>
                <div className="legend">{Object.entries(CAT_LABEL).map(([k, l]) => <span key={k} className={"hl hl-" + k}>{l}</span>)}</div>
                {busy.hl ? <p className="muted"><span className="spin" /> 핵심 문장을 고르는 중…</p>
                  : <button className={aiHl.length ? "link" : ""} onClick={() => run("hl", () => api.ai<{ items: Highlight[] }>(id, "highlights", {}, aiHl.length > 0)).then((r) => r && setAiHl(r.items))}>
                      {aiHl.length ? "다시 고르기" : "핵심 문장 자동 하이라이트"}</button>}
                {Object.keys(CAT_LABEL).map((cat) => {
                  const xs = aiHl.filter((h) => h.category === cat);
                  if (!xs.length) return null;
                  return <div key={cat}><h4>{CAT_LABEL[cat]}</h4>
                    {xs.map((h) => <div key={h.id} className={"hlitem hlb-" + cat} onClick={() => toPage(h.page, h.text)}>{h.text}<small> p.{h.page}</small></div>)}</div>;
                })}
              </section>
              <section className="aiblock">
                <h3>내 하이라이트</h3>
                {!myHl.length && <p className="hint">본문을 드래그하고 색을 고르면 저장됩니다.</p>}
                {myHl.map((h) => (
                  <div key={h.id} className={"hlitem hlb-" + (h.color || "yellow")}>
                    <div onClick={() => toPage(h.page, h.text)}>{h.text}<small> p.{h.page}</small></div>
                    <input className="note" placeholder="메모" value={h.note || ""} onChange={(e) => saveMine(myHl.map((x) => x.id === h.id ? { ...x, note: e.target.value } : x))} />
                    <button className="link danger" onClick={() => saveMine(myHl.filter((x) => x.id !== h.id))}>삭제</button>
                  </div>
                ))}
              </section>
            </>}

            {tab === "translate" && <section className="aiblock">
              <div className="row between"><h3>{page}쪽 번역</h3>
                {pageTr[page] && <button className="link" onClick={() => runStream("tp", "translate-page", { page }, true).then((r) => r && setPageTr((t) => ({ ...t, [page]: r })))}>다시 번역</button>}</div>
              <p className="hint">문장 단위 번역은 본문을 드래그해 “번역”을 누르세요. 페이지 번역은 한 번 만들면 저장됩니다.</p>
              {busy.tp ? <LiveText live={live.tp} onPage={toPage} hint="번역 요청 중…" />
                : pageTr[page] ? <Markdown text={pageTr[page].text} onPage={toPage} />
                : <button onClick={() => runStream("tp", "translate-page", { page }).then((r) => r && setPageTr((t) => ({ ...t, [page]: r })))}>이 페이지 번역</button>}
            </section>}

            {tab === "bib" && <>
              <section className="aiblock">
                <h3>폴더</h3>
                <div className="folderpick">
                  {folders.map((f) => (
                    <label key={f.id} className="check">
                      <input type="checkbox" checked={paper.folders.includes(f.id)} onChange={async (e) => {
                        const next = e.target.checked ? [...paper.folders, f.id] : paper.folders.filter((x) => x !== f.id);
                        setPaper(await api.patchPaper(id, { folders: next }));
                      }} /> {pathOf(f, folders)}
                    </label>
                  ))}
                  {!folders.length && <p className="hint">라이브러리 화면에서 폴더를 만드세요.</p>}
                </div>
              </section>
              <section className="aiblock"><h3>BibTeX</h3><BibPanel paper={paper} onChange={setPaper} /></section>
            </>}
          </div>
        </aside>
      </div>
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
