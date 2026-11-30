import { useEffect, useState } from "react";
import { api, conn } from "./api";

const FEATURES: [string, string][] = [["summary", "요약 (3줄·상세)"], ["explain", "설명"], ["translate", "번역"], ["chat", "질문(채팅)"], ["highlights", "AI 하이라이트"]];
const TYPES: [string, string][] = [["codex_cli", "Codex CLI"], ["claude_cli", "Claude Code CLI"], ["anthropic", "Anthropic API"], ["openai", "OpenAI 호환 API (OpenRouter·로컬 포함)"]];

export default function Settings({ onClose }: { onClose: () => void }) {
  const [s, setS] = useState<any>(null);
  const [server, setServer] = useState(conn.server);
  const [token, setToken] = useState(conn.token);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => { api.settings().then(setS).catch((e) => setErr("서버에 연결할 수 없습니다: " + e.message)); }, []);

  const set = (path: string[], v: any) => setS((old: any) => {
    const n = structuredClone(old);
    let o = n;
    path.slice(0, -1).forEach((k) => { o[k] = o[k] ?? {}; o = o[k]; });
    o[path[path.length - 1]] = v;
    return n;
  });
  const save = async () => {
    setErr(""); setMsg("");
    const changedConn = server !== conn.server || token !== conn.token;
    conn.server = server; conn.token = token;
    if (changedConn) { location.reload(); return; }
    const newTok: string = s.server?.token || "";
    try {
      setS(await api.saveSettings(s));
      if (newTok && !newTok.startsWith("••••") && newTok !== conn.token) { conn.token = newTok; setToken(newTok); }
      setMsg("저장했습니다.");
    } catch (e: any) { setErr(e.message); }
  };
  const providerNames = s ? Object.keys(s.providers) : [];

  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <div className="row between"><h2>설정</h2><button className="ghost" onClick={onClose}>✕</button></div>

        <h3>연결 (이 브라우저)</h3>
        <label>서버 주소 <small>비워 두면 이 페이지를 연 서버를 씁니다. 예: http://homeserver.local:8765</small>
          <input value={server} onChange={(e) => setServer(e.target.value)} placeholder="(같은 서버)" /></label>
        <label>접속 토큰 <small>서버를 외부에 열 때 지정한 토큰</small>
          <input value={token} onChange={(e) => setToken(e.target.value)} type="password" /></label>

        {err && <div className="notice warn">{err}</div>}
        {s && <>
          <h3>라이브러리 (서버)</h3>
          <label>라이브러리 폴더 <small>Google Drive·Dropbox 동기화 폴더 안에 두면 여러 기기에서 같은 라이브러리를 씁니다. 바꾼 뒤 서버를 다시 시작하세요.</small>
            <input value={s.library_dir} onChange={(e) => set(["library_dir"], e.target.value)} /></label>
          <div className="grid2">
            <label>인용 키 규칙 <small>{"{auth} {year} {title} {Title}"}</small>
              <input value={s.citekey_pattern} onChange={(e) => set(["citekey_pattern"], e.target.value)} /></label>
            <label className="check"><input type="checkbox" checked={s.protect_title} onChange={(e) => set(["protect_title"], e.target.checked)} /> 제목 속 약어 중괄호 보호 ({"{SAM}"}, {"{ViT}"})</label>
            <label>번역 언어<input value={s.translate_to} onChange={(e) => set(["translate_to"], e.target.value)} /></label>
            <label>답변 언어<input value={s.answer_language} onChange={(e) => set(["answer_language"], e.target.value)} /></label>
          </div>

          <h3>기능별 AI</h3>
          <div className="grid2">
            {FEATURES.map(([k, l]) => (
              <label key={k}>{l}
                <select value={s.features[k]} onChange={(e) => set(["features", k], e.target.value)}>
                  {providerNames.map((n) => <option key={n} value={n}>{n}</option>)}
                </select></label>
            ))}
          </div>

          <h3>AI 제공자</h3>
          <p className="hint">API 키는 이 서버의 설정 파일(~/.config/folio/config.json)에만 저장되고 동기화 폴더로 가지 않습니다. <code>env:이름</code>으로 쓰면 환경 변수를 읽습니다.</p>
          {providerNames.map((n) => {
            const p = s.providers[n];
            const cli = p.type?.endsWith("_cli");
            return (
              <div key={n} className="provider">
                <div className="row between"><b>{n}</b>
                  <button className="link danger" onClick={() => { const c = structuredClone(s); delete c.providers[n]; setS(c); }}>삭제</button></div>
                <div className="grid2">
                  <label>종류<select value={p.type} onChange={(e) => set(["providers", n, "type"], e.target.value)}>
                    {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
                  <label>모델 <small>{cli ? "비우면 CLI 기본값" : ""}</small><input value={p.model || ""} onChange={(e) => set(["providers", n, "model"], e.target.value)} /></label>
                  {cli ? <>
                    <label>명령<input value={p.command || ""} onChange={(e) => set(["providers", n, "command"], e.target.value)} /></label>
                    {p.type === "codex_cli" && <label>추론 강도 <small>low / medium / high</small><input value={p.effort || ""} onChange={(e) => set(["providers", n, "effort"], e.target.value)} /></label>}
                  </> : <>
                    <label>Base URL<input value={p.base_url || ""} onChange={(e) => set(["providers", n, "base_url"], e.target.value)} /></label>
                    <label>API 키<input value={p.api_key || ""} onChange={(e) => set(["providers", n, "api_key"], e.target.value)} type="password" /></label>
                  </>}
                </div>
              </div>
            );
          })}
          <button className="ghost" onClick={() => { const n = prompt("새 제공자 이름 (예: local-vllm)"); if (n && !s.providers[n]) set(["providers", n], { type: "openai", model: "", base_url: "http://127.0.0.1:8000/v1", api_key: "" }); }}>＋ 제공자 추가</button>

          <h3>Jev (OpenRouter 결정 모델)</h3>
          <label className="check"><input type="checkbox" checked={s.jev.enabled} onChange={(e) => set(["jev", "enabled"], e.target.checked)} /> 사용</label>
          <div className="grid2">
            <label>OpenRouter API 키<input type="password" value={s.jev.api_key} onChange={(e) => set(["jev", "api_key"], e.target.value)} /></label>
            <label>모델<input value={s.jev.model} onChange={(e) => set(["jev", "model"], e.target.value)} /></label>
            <label className="check"><input type="checkbox" checked={s.jev.verify_bib} onChange={(e) => set(["jev", "verify_bib"], e.target.checked)} /> 애매한 DBLP 매칭을 Jev로 검증</label>
            <label>자동 채택 기준 확률<input type="number" step="0.01" min="0.5" max="1" value={s.jev.accept_threshold} onChange={(e) => set(["jev", "accept_threshold"], +e.target.value)} /></label>
            <label className="check"><input type="checkbox" checked={s.jev.route_chat} onChange={(e) => set(["jev", "route_chat"], e.target.checked)} /> 채팅 질문 난이도별 자동 배정</label>
            <span />
            <label>쉬운 질문 →<select value={s.jev.light} onChange={(e) => set(["jev", "light"], e.target.value)}>{providerNames.map((n) => <option key={n}>{n}</option>)}</select></label>
            <label>어려운 질문 →<select value={s.jev.strong} onChange={(e) => set(["jev", "strong"], e.target.value)}>{providerNames.map((n) => <option key={n}>{n}</option>)}</select></label>
          </div>

          <h3>서버 접속 토큰</h3>
          <label>토큰 <small>홈서버처럼 다른 기기에서 접속하게 열 때 필수. 지정하면 이 브라우저에도 같은 값을 넣어야 합니다.</small>
            <input type="password" value={s.server.token} onChange={(e) => set(["server", "token"], e.target.value)} /></label>
        </>}
        <div className="row end">
          {msg && <span className="ok">{msg}</span>}
          <button className="ghost" onClick={onClose}>닫기</button>
          <button onClick={save}>저장</button>
        </div>
      </div>
    </div>
  );
}
