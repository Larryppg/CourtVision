import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { request, roles, type Credentials } from "./api";
import { Workspace } from "./workspace";
import { Icon } from "./icons";
import "./workspace.css";
import "./entry.css";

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

export function Topbar({ children, navigation, connection, status }: { children?: ReactNode; navigation?: ReactNode; connection: string; status: string }) {
  return <header className="topbar">
    <span className="brand"><span className="brand-mark" aria-hidden="true" />CourtVision</span>
    {navigation}
    <div className="topbar-actions"><span className="connection" data-state={status} role="status">{connection}</span>{children}</div>
  </header>;
}

function EntryHelp() {
  const dialog = useRef<HTMLDialogElement>(null);
  return <>
    <button className="icon-button" type="button" aria-label="使用帮助" title="使用帮助" onClick={() => dialog.current?.showModal()}>
      <Icon name="help" size={22} />
    </button>
    <dialog className="entry-help" aria-labelledby="help-title" ref={dialog}>
      <div className="panel-heading">
        <h2 id="help-title">开始复盘</h2>
        <button className="icon-button" aria-label="关闭帮助" onClick={() => dialog.current?.close()}><Icon name="close" /></button>
      </div>
      <div className="detail">
        <h3>使用自己的录像</h3>
        <p>新建比赛，填写四名球员的名字。进入房间后，导入获准使用的 MP4 或 WebM 录像。</p>
        <h3>和搭档一起看</h3>
        <p>房主可在「邀请队友」中设置权限。收到邀请后，打开链接或在「加入」中填写房间 ID 和邀请令牌。</p>
        <h3>先试用示例</h3>
        <p>示例需要本机已准备好对应素材。每次打开都会创建独立副本，之后可从「最近房间」继续。</p>
      </div>
    </dialog>
  </>;
}

const examples = [
  { id: "doubles-review", icon: "compare", name: "体验多回合复盘", description: "对照相似站位下的救球与丢分" },
  { id: "rally-19", icon: "chart", name: "体验已分析示例", description: "回看并修正 Rally 19 的四人跑位" },
] as const;
type ExampleId = typeof examples[number]["id"];

function TeamFields({ team, numbers }: { team: string; numbers: number[] }) {
  return <fieldset className="team">
    <legend>{team}</legend>
    <div className="field-pair">
      {numbers.map(number => <label className="player-field" key={number}>
        <Icon name="person" size={17} />
        <input name={`player${number}`} aria-label={`球员 ${number}`} placeholder={`球员 ${number}`} maxLength={80} required />
      </label>)}
    </div>
  </fieldset>;
}

function Entry({ onOpen, invite, initialError }: { onOpen: (credentials: Credentials) => void; invite: { room: string; token: string }; initialError: string }) {
  const [service, setService] = useState("checking");
  const [tab, setTab] = useState(invite.room && invite.token ? "join" : "create");
  const [pending, setPending] = useState<"room" | ExampleId | null>(null);
  const [error, setError] = useState(initialError);
  const [exampleError, setExampleError] = useState("");
  type ExampleStatus = Record<string, {ready:boolean; missing:string[]; error?:string}>;
  const [assets, setAssets] = useState<ExampleStatus>();
  const [attempt, setAttempt] = useState(0);
  const rooms = recentRooms();

  useEffect(() => {
    const controller = new AbortController();
    setService("checking");
    setAssets(undefined);
    setExampleError("");
    request<{ status: string }>("/health", { signal: controller.signal })
      .then((response) => setService(response?.status === "ok" ? "connected" : "offline"))
      .catch(() => { if (!controller.signal.aborted) setService("offline"); });
    request<ExampleStatus>("/examples/status", {signal:controller.signal})
      .then(data => { if (!controller.signal.aborted) setAssets(data); })
      .catch(() => { if (!controller.signal.aborted) setExampleError("无法检查示例，请确认本机服务已启动。"); });
    return () => controller.abort();
  }, [attempt]);

  async function openExample(example: ExampleId) {
    setPending(example);
    setError("");
    setExampleError("");
    try {
      const credentials = await request<Credentials>("/examples/" + example, { method: "POST" });
      onOpen(credentials);
    } catch (reason) {
      setExampleError(reason instanceof Error ? reason.message : "示例暂时无法打开");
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

  return <div className="home">
    <Topbar status={service} connection={service === "connected" ? "服务已连接" : service === "offline" ? "服务未连接" : "正在连接服务"}>
      <EntryHelp />
    </Topbar>
    <main className="entry">
      <div className="entry-overview">
        <p><Icon name="people" size={19} />羽毛球双打</p>
        <h1>比赛复盘</h1>
        <p>和搭档逐帧回看，<br />找到下一拍的补位时机。</p>
      </div>
      <section className="panel entry-card" aria-label="比赛设置">
        <div className="segments" role="group" aria-label="进入比赛">
          <button type="button" aria-pressed={tab === "create"} disabled={pending !== null} onClick={() => { setTab("create"); setError(""); }}>新建</button>
          <button type="button" aria-pressed={tab === "join"} disabled={pending !== null} onClick={() => { setTab("join"); setError(""); }}>加入</button>
        </div>
        <form className="entry-form" onSubmit={submit}>
          <fieldset className="form-stack" hidden={tab !== "create"} disabled={tab !== "create"}>
            <label>比赛名称<input name="name" placeholder="例如，周五双打练习" maxLength={120} required /></label>
            <TeamFields team="蓝队" numbers={[1, 2]} />
            <TeamFields team="橙队" numbers={[3, 4]} />
          </fieldset>
          <fieldset className="form-stack" hidden={tab !== "join"} disabled={tab !== "join"}>
            <label>房间 ID<input name="room" defaultValue={invite.room} required /></label>
            <label>邀请令牌<input name="token" defaultValue={invite.token} type="password" autoComplete="off" required /></label>
            <p className="muted">请向房主索取邀请信息，也可以直接打开邀请链接。</p>
          </fieldset>
          <button className="primary" type="submit" disabled={pending !== null}>
            {pending === "room" ? "正在连接…" : tab === "create" ? "创建比赛" : "加入房间"}
            {pending !== "room" && <Icon name="arrow" size={18} />}
          </button>
          {error && <p className="error" role="alert">{error}</p>}
        </form>
        <p className="entry-hint"><Icon name={tab === "create" ? "video" : "people"} size={17} />
          {tab === "create" ? "创建后可导入 MP4 或 WebM 录像" : "原片观看权限由房主设置"}</p>
      </section>
      <section className="panel example-entry" aria-label="示例比赛">
        {examples.filter(({id}) => assets?.[id]?.ready).map(({ id, icon, name, description }) =>
          <button type="button" key={id} aria-label={name} aria-describedby={id} aria-busy={pending === id} disabled={pending !== null} onClick={() => void openExample(id)}>
            <span className="example-icon"><Icon name={icon} size={24} /></span>
            <span><strong>{pending === id ? "正在打开示例…" : name}</strong><small id={id}>{description}</small></span>
            <Icon name="chevron" size={17} />
          </button>
        )}
        {!assets && !exampleError && <p className="muted">正在检查本机示例…</p>}
        {assets && examples.some(({id}) => !assets[id]?.ready) && <details className="example-help">
          <summary>示例素材未就绪 · 可新建比赛导入自己的录像</summary>
          {examples.filter(({id}) => !assets[id]?.ready).map(({id,name}) => <div key={id}>
            <strong>{name}</strong>
            <p>{assets[id]?.error ?? "缺少 " + assets[id]?.missing.join("、")}</p>
            {id === "doubles-review" ? <p>准备获准使用的 BD12 四段后场录像，在项目根目录运行 <code>python -m src.tests.vision.prepare_doubles_review</code>。</p>
              : <p>按 src/tests/vision/R19-REPLAY.md 准备授权原片和对应分析结果。</p>}
          </div>)}
        </details>}
        {exampleError && <p className="error" role="alert">{exampleError}</p>}
        {(exampleError || assets && examples.some(({id}) => !assets[id]?.ready)) &&
          <button className="retry-examples" type="button" disabled={pending !== null} onClick={() => setAttempt(n=>n+1)}>重新检查本机示例</button>}
      </section>
      {rooms.length > 0 && <section className="recent">
        <h2><Icon name="clock" />最近房间</h2>
        <div className="panel">
          {rooms.map(({ name, credentials }) =>
            <button className="recent-room" type="button" key={credentials.actor_id} disabled={pending !== null} onClick={() => onOpen(credentials)}>
              <strong>{name}</strong><small>{roles[credentials.role]}</small><Icon name="chevron" size={16} />
            </button>
          )}
        </div>
      </section>}
    </main>
  </div>;
}

export function CourtTemplate({ children, onClick }: { children?: ReactNode; onClick?: React.MouseEventHandler<HTMLDivElement> }) {
  return <div className="court-template" aria-label="羽毛球双打球场" role={children || onClick ? undefined : "img"} onClick={onClick}>
    <div className="court-singles" aria-hidden="true" /><div className="court-net" aria-hidden="true" /><div className="court-service-short" aria-hidden="true" /><div className="court-service-long" aria-hidden="true" /><div className="court-center-top" aria-hidden="true" /><div className="court-center-bottom" aria-hidden="true" />{children}
  </div>;
}

createRoot(document.getElementById("app")!).render(<App />);
