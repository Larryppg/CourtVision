import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { request, roles, type Credentials } from "./api";
import { Workspace } from "./workspace";
import "./workspace.css";

const historyKey = "courtvision.rooms";
const activeKey = "courtvision.active";
interface RecentRoom { name: string; credentials: Credentials }

function recentRooms(): RecentRoom[] {
  try { return JSON.parse(localStorage.getItem(historyKey) ?? "[]"); }
  catch { return []; }
}

function initialCredentials() {
  try { return JSON.parse(sessionStorage.getItem(activeKey) ?? "null") as Credentials | null; }
  catch { return null; }
}

function inviteFromLocation() {
  const params = new URLSearchParams(location.hash.slice(1));
  return { room: params.get("room") ?? "", token: params.get("invite") ?? "" };
}

function App() {
  const [invite] = useState(inviteFromLocation);
  const [credentials, setCredentials] = useState<Credentials | null>(() => invite.room && invite.token ? null : initialCredentials());
  const [entryError, setEntryError] = useState("");

  const remember = useCallback((active: Credentials, name: string) => {
    const previous = recentRooms();
    localStorage.setItem(historyKey, JSON.stringify([{ name, credentials: active }, ...previous.filter((room) => room.credentials.actor_id !== active.actor_id)].slice(0, 20)));
  }, []);

  function openRoom(next: Credentials) {
    sessionStorage.setItem(activeKey, JSON.stringify(next));
    setEntryError("");
    setCredentials(next);
    if (location.hash) history.replaceState(null, "", `${location.pathname}${location.search}`);
  }

  const closeRoom = useCallback(() => {
    sessionStorage.removeItem(activeKey);
    setCredentials(null);
  }, []);

  const authorizationLost = useCallback(() => {
    setEntryError("房间访问已过期或已撤回。请使用新的邀请。");
    closeRoom();
  }, [closeRoom]);

  return credentials
    ? <Workspace key={credentials.room_id} credentials={credentials} onClose={closeRoom} onAuthorizationLost={authorizationLost} remember={remember} />
    : <Entry onOpen={openRoom} invite={invite} initialError={entryError} />;
}

export function Topbar({ children, connection, status }: { children?: ReactNode; connection: string; status: string }) {
  return <header className="topbar">
    <span className="brand"><span className="brand-mark" aria-hidden="true" /><span>Court<span className="brand-accent">Vision</span></span></span>
    <span className="workspace-name">复盘工作台</span>
    <div className="topbar-actions"><span className="connection" data-state={status} role="status">{connection}</span>{children}</div>
  </header>;
}

function Entry({ onOpen, invite, initialError }: { onOpen: (credentials: Credentials) => void; invite: { room: string; token: string }; initialError: string }) {
  const [service, setService] = useState("checking");
  const [tab, setTab] = useState(invite.room && invite.token ? "join" : "create");
  const [pending, setPending] = useState<"room" | "rally-19" | "doubles-review" | null>(null);
  const [error, setError] = useState(initialError);
  const rooms = recentRooms();

  useEffect(() => {
    const controller = new AbortController();
    request<{ status: string }>("/health", { signal: controller.signal })
      .then((response) => setService(response?.status === "ok" ? "connected" : "offline"))
      .catch(() => { if (!controller.signal.aborted) setService("offline"); });
    return () => controller.abort();
  }, []);

  async function openExample(example: "rally-19" | "doubles-review") {
    setPending(example);
    setError("");
    try {
      const credentials = await request<Credentials>("/examples/" + example, { method: "POST" });
      onOpen(credentials);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "示例暂时无法打开");
    } finally {
      setPending(null);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setPending("room");
    setError("");
    try {
      const credentials = tab === "create"
        ? await request<Credentials>("/matches", { method: "POST", body: { name: String(values.get("name")).trim(), players: [1, 2, 3, 4].map((number) => String(values.get(`player${number}`)).trim()) } })
        : await request<Credentials>(`/rooms/${encodeURIComponent(String(values.get("room")).trim())}/join`, { method: "POST", body: { token: String(values.get("token")).trim() } });
      onOpen(credentials);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "无法打开房间"); }
    finally { setPending(null); }
  }

  return <>
    <Topbar status={service} connection={service === "connected" ? "服务已连接" : service === "offline" ? "服务未连接" : "正在连接服务"} />
    <main className="entry">
      <div className="entry-overview"><p className="section-kicker">羽毛球双打</p><h1>比赛复盘</h1><p>对手出手时，谁来补后场？打开自己的录像，与搭档对照同场站位，记下下一次怎么接。</p><CourtTemplate /></div>
      <section className="panel entry-card" aria-label="比赛设置">
        <div className="example-entry">
          <button type="button" className="primary" disabled={pending !== null} onClick={() => void openExample("doubles-review")}>
            {pending === "doubles-review" ? "正在打开复盘…" : "体验多回合复盘"}
          </button>
          <p>从一拍找到其他回合的相似站位，并排看救回和丢分的区别。</p>
          <button type="button" disabled={pending !== null} onClick={() => void openExample("rally-19")}>
            {pending === "rally-19" ? "正在打开示例…" : "体验已分析示例"}
          </button>
          <p>Rally 19 后场双打 · 可播放、可纠错。每次体验都会打开新的副本。</p>
        </div>
        <div className="tabs" aria-label="进入比赛">
          <button type="button" aria-pressed={tab === "create"} onClick={() => { setTab("create"); setError(""); }}>新建</button>
          <button type="button" aria-pressed={tab === "join"} onClick={() => { setTab("join"); setError(""); }}>加入</button>
        </div>
        <form key={tab} className="form-stack" onSubmit={submit}>
          {tab === "create" ? <>
            <label>比赛名称<input name="name" placeholder="例如 周五双打练习" maxLength={120} required /></label>
            <fieldset><legend>蓝队</legend><div className="field-pair"><label>球员 1<input name="player1" maxLength={80} required /></label><label>球员 2<input name="player2" maxLength={80} required /></label></div></fieldset>
            <fieldset><legend>橙队</legend><div className="field-pair"><label>球员 3<input name="player3" maxLength={80} required /></label><label>球员 4<input name="player4" maxLength={80} required /></label></div></fieldset>
          </> : <>
            <label>房间 ID<input name="room" defaultValue={invite.room} required /></label>
            <label>邀请令牌<input name="token" defaultValue={invite.token} type="password" autoComplete="off" required /></label>
          </>}
          <button className="primary" type="submit" disabled={pending !== null}>{pending === "room" ? "正在连接…" : tab === "create" ? "创建比赛" : "加入房间"}</button>
          {error && <p className="error" role="alert">{error}</p>}
        </form>
        {rooms.length > 0 && <div className="recent"><h2>最近房间</h2>{rooms.map(({ name, credentials }) => <button className="recent-room" type="button" key={credentials.actor_id} onClick={() => onOpen(credentials)}><span>{name}</span><span>{roles[credentials.role]}</span></button>)}</div>}
      </section>
    </main>
  </>;
}

export function CourtTemplate({ children, onClick }: { children?: ReactNode; onClick?: React.MouseEventHandler<HTMLDivElement> }) {
  return <div className="court-template" aria-label="羽毛球双打球场" role={children || onClick ? undefined : "img"} onClick={onClick}>
    <div className="court-singles" aria-hidden="true" /><div className="court-net" aria-hidden="true" /><div className="court-service-short" aria-hidden="true" /><div className="court-service-long" aria-hidden="true" /><div className="court-center-top" aria-hidden="true" /><div className="court-center-bottom" aria-hidden="true" />{children}
  </div>;
}

createRoot(document.getElementById("app")!).render(<App />);
