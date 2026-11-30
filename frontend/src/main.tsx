import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "katex/dist/katex.min.css";
import "./styles.css";
import { api, conn } from "./api";

// The extension may open "#/paper/<id>?token=..." — store the token and drop it from the URL.
(() => {
  const [p, q] = location.hash.split("?");
  const sp = new URLSearchParams(q || "");
  const t = sp.get("token");
  if (t) { conn.token = t; sp.delete("token"); history.replaceState(null, "", location.pathname + p + (sp.toString() ? "?" + sp : "")); }
})();

function TokenGate() {
  const [t, setT] = useState("");
  return (
    <div className="center-msg">
      <h2>접속 토큰이 필요합니다</h2>
      <p className="hint">이 Folio 서버는 토큰으로 보호되어 있습니다.</p>
      <div className="row"><input type="password" value={t} onChange={(e) => setT(e.target.value)} placeholder="토큰"
        onKeyDown={(e) => { if (e.key === "Enter") { conn.token = t; location.reload(); } }} />
        <button onClick={() => { conn.token = t; location.reload(); }}>확인</button></div>
    </div>
  );
}
import Library from "./Library";
import Reader from "./Reader";
import Settings from "./Settings";

function useHash() {
  const [h, setH] = useState(location.hash);
  useEffect(() => {
    const on = () => setH(location.hash);
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  return h;
}

export const go = (path: string) => { location.hash = path; };

function ImportFromLink({ q }: { q: URLSearchParams }) {
  const [err, setErr] = useState("");
  useEffect(() => {
    const target = q.get("url") || "";
    api.importQuery(target, q.get("folder"))
      .then((p) => go(`/paper/${p.id}`))
      .catch((e) => setErr(String(e.message || e)));
  }, []);
  return (
    <div className="center-msg">
      {err ? <><p className="err">가져오기 실패: {err}</p><button onClick={() => go("/")}>라이브러리로</button></>
           : <p><span className="spin" /> 논문을 가져오는 중… <br /><small>{q.get("url")}</small></p>}
    </div>
  );
}

function App() {
  const hash = useHash();
  const [showSettings, setShowSettings] = useState(false);
  const [needToken, setNeedToken] = useState(false);
  useEffect(() => { api.health().catch((e) => { if (String(e.message).includes("토큰")) setNeedToken(true); }); }, []);
  const [path, query] = hash.replace(/^#/, "").split("?");
  const q = new URLSearchParams(query || "");
  if (needToken) return <TokenGate />;
  let page: React.ReactNode;
  const m = path.match(/^\/paper\/([\w-]+)/);
  if (m) page = <Reader key={m[1]} id={m[1]} onSettings={() => setShowSettings(true)} />;
  else if (path.startsWith("/import")) page = <ImportFromLink q={q} />;
  else page = <Library onSettings={() => setShowSettings(true)} />;
  return (
    <>
      {page}
      {showSettings && <Settings onClose={() => setShowSettings(false)} />}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
