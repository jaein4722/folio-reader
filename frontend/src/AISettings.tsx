import { useEffect, useRef, useState } from "react";
import { api, ChatGPTAuth, conn, ProviderStatus } from "./api";

type P = Record<string, any>;

const FEATURES: [string, string][] = [["summary", "요약 (3줄·상세)"], ["explain", "설명"], ["translate", "번역"], ["chat", "질문(채팅)"], ["highlights", "AI 하이라이트"], ["equation", "수식 → LaTeX (이미지 인식 필요)"]];

/** What "＋ 연결 추가" offers. `name` is the suggested provider name. */
const CATALOG: { name: string; label: string; desc: string; make: () => P }[] = [
  { name: "codex", label: "ChatGPT 요금제", desc: "ChatGPT로 로그인해서 Codex 모델 사용 (Plus·Pro)",
    make: () => ({ type: "chatgpt", model: "", effort: "medium" }) },
  { name: "claude", label: "Claude Code CLI", desc: "이 컴퓨터에 로그인된 claude 명령 실행",
    make: () => ({ type: "claude_cli", model: "", command: "claude", lean: true, extra_args: "" }) },
  { name: "anthropic", label: "Anthropic API", desc: "Claude Console API 키",
    make: () => ({ type: "anthropic", model: "claude-sonnet-5-5", api_key: "env:ANTHROPIC_API_KEY", base_url: "https://api.anthropic.com" }) },
  { name: "openrouter", label: "OpenRouter", desc: "키 하나로 여러 회사 모델",
    make: () => ({ type: "openai", model: "typesafe/jev-router", api_key: "env:OPENROUTER_API_KEY", base_url: "https://openrouter.ai/api/v1" }) },
  { name: "local", label: "로컬 모델", desc: "Ollama · LM Studio · vLLM (OpenAI 호환 주소)",
    make: () => ({ type: "openai", model: "", api_key: "", base_url: "http://127.0.0.1:11434/v1" }) },
  { name: "openai", label: "OpenAI 호환 API", desc: "OpenAI API 키 또는 다른 호환 엔드포인트",
    make: () => ({ type: "openai", model: "", api_key: "env:OPENAI_API_KEY", base_url: "https://api.openai.com/v1" }) },
  { name: "custom", label: "사용자 정의 명령", desc: "표준입력 → 표준출력 명령 (예: ollama run)",
    make: () => ({ type: "custom_cli", model: "", command: "" }) },
];

// Reasoning effort is a Responses API request field; which values a model accepts varies.
const EFFORTS: [string, string][] = [["", "모델 기본값"], ["low", "low"], ["medium", "medium"], ["high", "high"], ["xhigh", "xhigh"]];

const PRESETS: Record<string, { label: string; patch: P; note?: string }[]> = {
  chatgpt: [
    { label: "빠르게", patch: { effort: "low" }, note: "추론을 줄여요. 번역·설명에 적합" },
    { label: "기본", patch: { effort: "medium" } },
    { label: "깊게", patch: { effort: "high" }, note: "요약·어려운 질문용. 느려요" },
  ],
  claude_cli: [
    { label: "가볍게", patch: { lean: true }, note: "짧은 시스템 프롬프트, 도구·MCP 끔, 세션 저장 안 함" },
    { label: "기본 에이전트", patch: { lean: false } },
  ],
};

export function typeLabel(p: P): string {
  const base = String(p?.base_url || "");
  switch (p?.type) {
    case "chatgpt": return "ChatGPT 요금제";
    case "claude_cli": return "Claude Code CLI";
    case "custom_cli": return "사용자 정의 명령";
    case "anthropic": return "Anthropic API";
    case "openai":
      if (base.includes("openrouter.ai")) return "OpenRouter";
      if (/\/\/(localhost|127\.0\.0\.1|\[::1\])/.test(base)) return "로컬 모델";
      return "OpenAI 호환";
    default: return String(p?.type || "?");
  }
}

const isLocalPage = () => {
  const host = conn.server ? new URL(conn.server, location.href).hostname : location.hostname;
  return ["localhost", "127.0.0.1", "[::1]", "::1"].includes(host);
};

// ------------------------------------------------------------ ChatGPT account
function ChatGPTAccount({ onChange }: { onChange: (a: ChatGPTAuth) => void }) {
  const [a, setA] = useState<ChatGPTAuth | null>(null);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [paste, setPaste] = useState("");
  const [busy, setBusy] = useState(false);
  const poll = useRef<number>();
  const update = (x: ChatGPTAuth) => { setA(x); onChange(x); };
  const refresh = () => api.chatgpt().then(update).catch((e) => setErr(e.message));
  useEffect(() => { refresh(); }, []);
  const waiting = !!a?.pending && !a.pending.error;
  useEffect(() => {
    window.clearInterval(poll.current);
    if (waiting) poll.current = window.setInterval(refresh, 1500);
    return () => window.clearInterval(poll.current);
  }, [waiting]);

  const run = async (f: () => Promise<ChatGPTAuth>) => {
    setErr(""); setNote(""); setBusy(true);
    try { const r = await f(); update(r); return r; } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  const login = async (opts: { new_account?: boolean; consent?: boolean } = {}) => {
    setErr(""); setNote("");
    const w = window.open("", "_blank"); // open now, inside the click, so popup blockers allow it
    try {
      const r = await api.chatgptLogin(opts);
      update(r);
      if (w) w.location.href = r.auth_url; else window.open(r.auth_url, "_blank");
    } catch (e: any) { w?.close(); setErr(e.message); }
  };
  const logout = async () => {
    const r = await run(api.chatgptLogout);
    if (r && r.revoked === false) setNote("이 컴퓨터에서는 로그아웃했지만, OpenAI 쪽 세션 해제는 확인하지 못했어요. 필요하면 ChatGPT 설정에서 Folio 연결을 끊으세요.");
  };

  if (!a) return <div className="ai-acct muted">{err || "ChatGPT 로그인 상태 확인 중…"}</div>;
  const pe = a.pending;
  const manage = <a href={a.usage_url} target="_blank" rel="noreferrer">사용량 관리</a>;
  return (
    <div className="ai-acct">
      <div className="row between wrap">
        <div className="row">
          <span className={"sdot " + (a.logged_in ? "on" : a.signed_in ? "off" : "")} />
          <div>
            <b>ChatGPT 요금제 사용</b>
            <div className="muted">{a.logged_in
              ? <>{a.email || "로그인됨"} · ChatGPT 요금제 사용 중 · {manage}</>
              : a.signed_in
                ? <>{a.email} · 로그인했지만 ChatGPT 요금제 사용 권한을 허용하지 않았어요.</>
                : "ChatGPT Plus·Pro 요금제에 포함된 사용량으로 Codex 모델을 써요. API 키는 필요 없어요."}</div>
          </div>
        </div>
        <div className="row">
          {waiting
            ? <button className="ghost" disabled={busy} onClick={() => run(api.chatgptCancel)}>취소</button>
            : a.logged_in
              ? <button className="ghost" disabled={busy} onClick={logout}>로그아웃</button>
              : a.signed_in
                ? <><button disabled={busy} onClick={() => login({ consent: true })}>권한 다시 요청</button>
                  <button className="link" disabled={busy} onClick={logout}>로그아웃</button></>
                : <button className="chatgpt" disabled={busy} onClick={() => login()}>ChatGPT로 계속하기</button>}
        </div>
      </div>
      {a.welcome && <div className="notice">
        <b>이제 ChatGPT 요금제를 사용해요.</b> Folio에서 ChatGPT 연결로 보내는 AI 요청은 ChatGPT 요금제 사용량에서 차감돼요(Plus의 5시간 한도는 다른 앱과 함께 써요). 사용량은 {manage}에서 확인하고 앱별 한도도 정할 수 있어요.{" "}
        <button className="link" onClick={() => run(api.chatgptAck)}>확인</button></div>}
      {waiting && pe && <div className="ai-acct-step">
        <div>열린 탭에서 ChatGPT에 로그인하고 허용하세요. 끝나면 여기가 자동으로 바뀌어요.{" "}
          {pe.auth_url && <a href={pe.auth_url} target="_blank" rel="noreferrer">탭이 안 열렸다면 여기</a>}</div>
        <small className="muted">{isLocalPage()
          ? "허용한 뒤 '연결할 수 없음' 페이지가 뜨면(브라우저와 Folio 서버가 다른 컴퓨터일 때), 그 페이지 주소를 통째로 복사해 붙여 넣으세요."
          : "이 브라우저는 다른 컴퓨터의 Folio 서버에 연결되어 있어요. 허용한 뒤 '연결할 수 없음' 페이지가 뜨면 그 페이지 주소를 통째로 복사해 붙여 넣으세요."}</small>
        <div className="row"><input className="grow" placeholder="http://127.0.0.1:1455/auth/callback?code=…" value={paste} onChange={(e) => setPaste(e.target.value)} />
          <button className="ghost" disabled={!paste.trim() || busy} onClick={async () => { if (await run(() => api.chatgptComplete(paste.trim()))) setPaste(""); }}>완료</button></div>
      </div>}
      {pe?.error && <div className="notice warn">로그인 실패: {pe.error}</div>}
      {err && <div className="notice warn">{err}</div>}
      {note && <div className="notice soft">{note}</div>}
      {!waiting && (a.logged_in || a.registered) && <div className="row end">
        <button className="link" disabled={busy} onClick={() => login({ new_account: true })}>다른 계정으로 로그인</button></div>}
    </div>
  );
}

// ------------------------------------------------------------ one provider
function ProviderRow({ name, p, status, open, toggle, set, remove, rename }: {
  name: string; p: P; status?: ProviderStatus; open: boolean; toggle: () => void;
  set: (k: string, v: any) => void; remove: () => void; rename: () => void;
}) {
  const cli = String(p.type || "").endsWith("_cli");
  const [cmd, setCmd] = useState<string | null>(null);
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const timer = useRef<number>();
  useEffect(() => {
    if (!cli || !open) { setCmd(null); return; }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      api.previewCommand(p).then((r) => setCmd(r.command)).catch((e) => setCmd("⚠ " + e.message));
    }, 250);
  }, [JSON.stringify(p), open]);
  const runTest = async () => {
    setTest({ ok: true, text: "테스트 중…" });
    try {
      const r = await api.testProvider({ ...p, _name: name });
      setTest(r.ok
        ? { ok: true, text: `응답 "${r.reply}" · 첫 글자 ${r.first_token_seconds ?? "-"}초 · 전체 ${r.seconds}초` }
        : { ok: false, text: `실패 (${r.seconds}초): ${r.error}` });
    } catch (e: any) { setTest({ ok: false, text: "실패: " + e.message }); }
  };
  const model = p.model || (p.type === "chatgpt" ? "계정 기본 모델" : cli ? "CLI 기본값" : "");
  const effort = p.type === "chatgpt" && p.effort ? ` · ${p.effort}` : "";

  return (
    <div className={"ai-row" + (open ? " open" : "")}>
      <div className="ai-row-head" onClick={toggle}>
        <span className={"sdot " + (status?.ready ? "on" : status ? "off" : "")} title={status?.note} />
        <b>{name}</b>
        <span className="muted">{typeLabel(p)}</span>
        <span className="ai-row-model">{model}{effort}</span>
        <span className="grow" />
        {status && !status.ready && <span className="badge warn">{status.note}</span>}
        <button className="link" onClick={(e) => { e.stopPropagation(); runTest(); }}>테스트</button>
        <span className="chev">{open ? "▴" : "▾"}</span>
      </div>
      {test && <div className={"testres " + (test.ok ? "" : "danger")}>{test.text}</div>}
      {open && <div className="ai-row-body">
        {PRESETS[p.type] && <div className="presets"><small className="muted">프리셋</small>
          {PRESETS[p.type].map((x) => <button key={x.label} className="ghost" title={x.note}
            onClick={() => Object.entries(x.patch).forEach(([k, v]) => set(k, v))}>{x.label}</button>)}
        </div>}
        <div className="grid2">
          {p.type === "chatgpt" ? <>
            <label>모델 <small>계정에서 쓸 수 있는 모델 · 비우면 목록의 첫 모델</small>
              <input list="chatgpt-models" value={p.model || ""} placeholder="(계정 기본 모델)" onChange={(e) => set("model", e.target.value)} /></label>
            <label>추론 강도<select value={p.effort || ""} onChange={(e) => set("effort", e.target.value)}>
              {EFFORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          </> : <>
            <label>모델 <small>{cli ? "비우면 CLI 기본값" : ""}{p.type === "custom_cli" ? " · 명령의 {model} 자리에 들어감" : ""}</small>
              <input value={p.model || ""} onChange={(e) => set("model", e.target.value)} /></label>
            {p.type === "custom_cli" ? <span /> : cli
              ? <label>실행 파일<input value={p.command || ""} onChange={(e) => set("command", e.target.value)} /></label>
              : <label>Base URL<input value={p.base_url || ""} onChange={(e) => set("base_url", e.target.value)} /></label>}
          </>}
          {p.type === "custom_cli" && <label style={{ gridColumn: "1 / -1" }}>명령 <small>프롬프트를 표준입력으로 받아 답을 표준출력으로 내는 명령. 예: <code>ollama run {"{model}"}</code></small>
            <input value={p.command || ""} onChange={(e) => set("command", e.target.value)} /></label>}
          {(p.type === "anthropic" || p.type === "openai") &&
            <label style={{ gridColumn: "1 / -1" }}>API 키 <small><code>env:이름</code>으로 쓰면 환경 변수를 읽어요{p.type === "openai" ? " · 로컬 서버는 비워 둬도 돼요" : ""}</small>
              <input value={p.api_key || ""} onChange={(e) => set("api_key", e.target.value)} type="password" /></label>}
          {p.type === "claude_cli" && <>
            <label className="check" style={{ gridColumn: "1 / -1" }}><input type="checkbox" checked={!!p.lean} onChange={(e) => set("lean", e.target.checked)} /> 가볍게 실행 (논문 읽기 전용)</label>
            <label style={{ gridColumn: "1 / -1" }}>추가 인자 <small>명령 뒤에 그대로 붙어요. 예: --effort low · --bare는 API 키 인증만 써서 구독 로그인과 함께 쓸 수 없어요</small>
              <input value={p.extra_args || ""} onChange={(e) => set("extra_args", e.target.value)} placeholder="(없음)" /></label>
          </>}
        </div>
        {cmd && <><small className="muted">실행될 명령</small><pre className="cmdpreview">{cmd}</pre></>}
        <div className="row end">
          <button className="link" onClick={rename}>이름 바꾸기</button>
          <button className="link danger" onClick={remove}>삭제</button>
        </div>
      </div>}
    </div>
  );
}

// ------------------------------------------------------------ section
export default function AISettings({ s, setS }: { s: any; setS: (f: (old: any) => any) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [status, setStatus] = useState<Record<string, ProviderStatus>>({});
  const [authTick, setAuthTick] = useState(0);
  const lastLogin = useRef<boolean | null>(null);
  const names = Object.keys(s.providers);
  const timer = useRef<number>();

  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      api.providerStatus(s.providers).then(setStatus).catch(() => setStatus({}));
    }, 300);
  }, [JSON.stringify(s.providers), authTick]);

  const [models, setModels] = useState<{ slug: string; display_name: string }[]>([]);
  const onAuth = (a: ChatGPTAuth) => {
    if (lastLogin.current !== a.logged_in) {
      lastLogin.current = a.logged_in; setAuthTick((t) => t + 1);
      if (a.logged_in) api.chatgptModels().then(setModels).catch(() => setModels([])); else setModels([]);
    }
  };

  const update = (f: (n: any) => void) => setS((old: any) => { const n = structuredClone(old); f(n); return n; });
  const setField = (name: string, k: string, v: any) => update((n) => { n.providers[name][k] = v; });
  const used = (n: any, name: string) => [
    ...FEATURES.filter(([k]) => n.features[k] === name).map(([, l]) => l),
    ...(n.jev?.enabled && n.jev?.route_chat ? (["light", "strong"] as const).filter((k) => n.jev[k] === name).map((k) => `Jev ${k === "light" ? "쉬운" : "어려운"} 질문`) : []),
  ];

  const remove = (name: string) => {
    const u = used(s, name);
    if (u.length && !confirm(`'${name}'은(는) ${u.join(", ")}에 쓰이고 있어요. 삭제하면 그 기능은 다른 연결로 바꿔야 해요. 삭제할까요?`)) return;
    update((n) => { delete n.providers[name]; });
  };
  const rename = (name: string) => {
    const to = prompt("새 이름", name)?.trim();
    if (!to || to === name) return;
    if (s.providers[to]) { alert(`'${to}'은(는) 이미 있어요.`); return; }
    update((n) => {
      n.providers = Object.fromEntries(Object.entries(n.providers).map(([k, v]) => [k === name ? to : k, v]));
      for (const [k] of FEATURES) if (n.features[k] === name) n.features[k] = to;
      for (const k of ["light", "strong"]) if (n.jev?.[k] === name) n.jev[k] = to;
    });
    setOpen(to);
  };
  const add = (c: typeof CATALOG[number]) => {
    let name = c.name, i = 2;
    while (s.providers[name]) name = `${c.name}-${i++}`;
    update((n) => { n.providers[name] = c.make(); });
    setAdding(false); setOpen(name);
  };
  const opt = (n: string) => <option key={n} value={n}>{n} · {typeLabel(s.providers[n])}</option>;

  return <>
    <h3>AI 연결</h3>
    <ChatGPTAccount onChange={onAuth} />
    <datalist id="chatgpt-models">{models.map((m) => <option key={m.slug} value={m.slug}>{m.display_name}</option>)}</datalist>
    <div className="ai-list">
      {names.map((n) => <ProviderRow key={n} name={n} p={s.providers[n]} status={status[n]} open={open === n}
        toggle={() => setOpen(open === n ? null : n)} set={(k, v) => setField(n, k, v)}
        remove={() => remove(n)} rename={() => rename(n)} />)}
    </div>
    {adding
      ? <div className="ai-kinds">
        {CATALOG.map((c) => <button key={c.label} className="ai-kind" onClick={() => add(c)}><b>{c.label}</b><small>{c.desc}</small></button>)}
        <button className="ai-kind cancel" onClick={() => setAdding(false)}>취소</button>
      </div>
      : <button className="ghost" onClick={() => setAdding(true)}>＋ 연결 추가</button>}
    <p className="hint">같은 종류를 여러 개 만들어 설정만 다르게 둘 수 있어요(예: 빠른 번역용 codex-fast). API 키와 ChatGPT 로그인은 이 서버의 설정 폴더(~/.config/folio)에만 저장되고 동기화 폴더로 가지 않아요. <b>테스트</b>는 저장하지 않은 설정으로도 짧은 요청을 보내 응답 시간을 재요.</p>

    <h3>기능별 AI</h3>
    <div className="grid2">
      {FEATURES.map(([k, l]) => (
        <label key={k}>{l}
          <select value={s.features[k]} onChange={(e) => update((n) => { n.features[k] = e.target.value; })}>
            {!names.includes(s.features[k]) && <option value={s.features[k]}>{s.features[k]} (없음)</option>}
            {names.map(opt)}
          </select></label>
      ))}
    </div>
  </>;
}
