import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { newId, request, timecode, type Frame, type Snapshot } from "../../apps/web/api";
import { drawFlight, type FlightScene, type Point3, type View } from "./projection";
import "./flight.css";

import { FlightInfo, FlightPlan, sources, type Cursor, type Anchor, type Segment, type Replay } from "./FlightInfo";

type Props = {
  snapshot: Snapshot & { flight_revision?: number };
  frame?: Frame; token: string; roomId: string; locked: boolean;
  jump: (frame: Cursor, rally: string | null, preserveView?: boolean) => void; playing: boolean; showVideo: () => void;
  overlay: HTMLDivElement | null; courtActive: boolean; planMount: HTMLDivElement | null; showCourt: () => void;
  showPlayers?: (layer: "observations" | "heat") => void;
};
const views = { oblique: "斜上方", net: "网边", top: "正上方", reverse: "反向斜视" };
const cameras = Object.keys(views) as View[];
const colors = { 荧光黄: "#e3ff48", 红色: "#ff574a", 天蓝: "#62dfff", 橙色: "#ffaf44", 粉紫: "#ef9aff" };

function Camera({ view, scene, number, single, toggle }: {
  view: View; scene: FlightScene; number?: number; single: boolean; toggle: () => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const latest = useRef(scene);
  const paint = useRef<() => void>(() => {});
  useLayoutEffect(() => {
    const node = canvas.current!;
    const ctx = node.getContext("2d");
    if (!ctx) return;
    paint.current = () => {
      const w = node.clientWidth, h = node.clientHeight, scale = Math.min(2, window.devicePixelRatio);
      if (!w || !h) return;
      if (node.width !== Math.round(w*scale)) node.width = Math.round(w*scale);
      if (node.height !== Math.round(h*scale)) node.height = Math.round(h*scale);
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      drawFlight(ctx, w, h, view, latest.current);
    };
    const observer = new ResizeObserver(() => paint.current());
    observer.observe(node);
    return () => observer.disconnect();
  }, [view]);
  useLayoutEffect(() => {
    latest.current = scene;
    paint.current();
  }, [scene, view]);
  return <button type="button" className="cf-camera" aria-label={single ? "恢复四视角" : "放大"+views[view]} onClick={toggle}>
    <canvas ref={canvas} aria-label={views[view] + "球路"} data-view={view} />
    <span>{views[view]}</span>
    {number !== undefined && <b style={{color:scene.color}}>第 {number} 拍</b>}
  </button>;
}

function AnchorEditor({ frame, anchor, rev, busy, save }: {
  frame: Frame; anchor?: Anchor; rev: number; busy: boolean;
  save: (kind: string, point: Point3 | null) => void;
}) {
  const [x, setX] = useState(anchor?.point?.[0] ?? .5);
  const [y, setY] = useState(anchor?.point?.[1] ?? .25);
  const [z, setZ] = useState(anchor?.point?.[2] ?? .26);
  const [placed, setPlaced] = useState(!!anchor?.point);
  return <div className="cf-editor">
    <button type="button" className="cf-map" title="点选球在场地上方的大致位置" aria-label="估算球点位置"
      onClick={e => {
        if (!e.detail) return;
        const r = e.currentTarget.getBoundingClientRect();
        setPlaced(true);
        setX(Math.max(0, Math.min(1, (e.clientX-r.left)/r.width)));
        setY(Math.max(0, Math.min(1, (r.bottom-e.clientY)/r.height)));
      }} onKeyDown={e => {
        if (!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(e.key)) return;
        e.preventDefault(); e.stopPropagation();
        setPlaced(true);
        setX(Math.min(1, Math.max(0, x + (e.key==="ArrowLeft" ? -.02 : e.key==="ArrowRight" ? .02 : 0))));
        setY(Math.min(1, Math.max(0, y + (e.key==="ArrowDown" ? -.02 : e.key==="ArrowUp" ? .02 : 0))));
      }}>
      <span>远端</span><span>近端</span>
      {placed && <i style={{left:x*100+"%",bottom:y*100+"%"}} />}
    </button>
    <div>
      <strong>{timecode(frame.t_ms)} · {anchor ? sources[anchor.source] : "未设点"}</strong>
      <p>点选左侧球场，标记球在地面的投影。用连续两次击球或击球与落地生成一段球路。</p>
      <label>触球高度
        <select value={z} onChange={e => setZ(Number(e.target.value))}>
          {anchor?.point && ![0,.1,.18,.26,.34,.45].includes(anchor.point[2]) &&
            <option value={anchor.point[2]}>保留估计高度</option>}
          <option value={.1}>低位</option><option value={.18}>腰部</option><option value={.26}>网带附近</option>
          <option value={.34}>过顶</option><option value={.45}>跳起</option><option value={0}>落地</option>
        </select>
      </label>
      <div className="cf-row">
        <button className="primary" disabled={busy || !placed} onClick={() => save(z ? "hit" : "landing",[x,y,z])}>
          {z ? "保存击球点" : "保存落地点"}
        </button>
        {rev > 0 && anchor?.source === "manual_estimate" &&
          <button disabled={busy} onClick={() => save("reset",null)}>撤销设点</button>}
      </div>
    </div>
  </div>;
}

export function FlightReplay({ snapshot, frame, roomId, token, jump, locked, playing, showVideo, overlay, courtActive, planMount, showCourt, showPlayers }: Props) {
  const roomPath = "/rooms/" + encodeURIComponent(roomId);
  const [loaded, setLoaded] = useState<{ data:Replay; scope:string }>();
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [highlight, setHighlight] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reload, refresh] = useState(0);
  const [view, setView] = useState<View | "all">("all");
  const shotStrip = useRef<HTMLDivElement>(null);
  const index = frame?.frame_index ?? -1;
  const scope = JSON.stringify(snapshot.rallies);
  const data = loaded?.data;
  const current = loaded?.scope === scope
    ? data?.segments?.findLast(s => s.start_index <= index && s.end_index >= index) : undefined;
  useLayoutEffect(() => {
    const strip = shotStrip.current;
    const active = strip?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]');
    if (!strip || !active) return;
    const reveal = () => {
      const viewport = strip.getBoundingClientRect(), button = active.getBoundingClientRect();
      if (button.left < viewport.left || button.right > viewport.right) {
        strip.scrollLeft += (button.left + button.right - viewport.left - viewport.right) / 2;
      }
    };
    reveal();
    const observer = new ResizeObserver(reveal);
    observer.observe(strip);
    return () => observer.disconnect();
  }, [current?.frame_id, open]);
  const stamp = useMemo(() => JSON.stringify([
    snapshot.flight_revision, snapshot.ball_track_revision, snapshot.room.revision?.rev,
    snapshot.rallies, snapshot.rally_sides, snapshot.calibrations?.map(c=>[c.id,c.state]),
    snapshot.room.annotations.filter(a=>a.shot).map(a=>[a.id,a.rev]),
  ]), [snapshot]);
  const hasPreview = useMemo(() => data?.enabled && data.segments.some(s=>s.samples.some(p=>p.model_pixel)), [data]);
  useEffect(() => { if (courtActive) setOpen(false); }, [courtActive]);
  useEffect(() => {
    const abort = new AbortController();
    request<Replay>(roomPath+"/flight", { token, signal:abort.signal }).then(result => {
      if (!abort.signal.aborted) setLoaded({data:result, scope});
    }).catch(reason => {
      if (!abort.signal.aborted) {
        setLoaded(undefined);
        setError(reason instanceof Error ? reason.message : "无法读取球路");
      }
    });
    return () => abort.abort();
  }, [roomPath, token, reload, stamp, scope]);

  if (!data?.enabled) return error ? <div className="cf-alert">{error}
    <button onClick={() => { setError(""); refresh(n=>n+1); }}>重试球路</button></div> : null;
  const split = current ? index - current.start_index : -1;
  const candidate = current?.samples[split]?.model_pixel;
  const trail = current?.samples.map(s=>s.point) ?? [];
  const scene: FlightScene = {
    past: trail.slice(0, split+1), future: trail.slice(Math.max(0,split)),
    ball: trail[split] ?? null, color: current?.color ?? colors.荧光黄,
    contacts: current ? data.anchors.filter(a => a.clip_start === current.clip_start &&
      a.rally_id === current.rally_id && a.point && a.frame_index <= index).map(a => a.point!) : [],
  };
  const editable = snapshot.role !== "viewer" && !locked;
  const featured = snapshot.provenance?.example_id === "rally-19" && data.segments.find(s => s.number === 7);
  const anchor = data.anchors.find(a=>a.frame_index===index);
  const rev = frame ? data.anchor_revs[frame.frame_id] ?? 0 : 0;
  const select = (s: Segment, expand = true) => {
    if (expand) { showVideo(); setOpen(true); }
    setEditing(false);
    if (!locked) {
      const mid = (s.start_ms+s.end_ms)/2;
      const target = s.samples.slice(0,-1).reduce((p,q)=> Math.abs(p.t_ms-mid) <= Math.abs(q.t_ms-mid) ? p : q);
      jump(target,s.rally_id,!expand);
    }
  };
  async function save(type: string, frame_id: string, base_rev: number, payload: object) {
    setBusy(true);
    setError("");
    try {
      await request(roomPath+"/commands", { method:"POST", token, body:{
        op_id:newId(), type, resource_id:frame_id, base_rev, actor_id:snapshot.actor_id,
        room_id:roomId, payload:{frame_id, rev:base_rev, ...payload},
      }});
      if (type === "flight.anchor") setEditing(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "保存失败，请重试");
    } finally {
      refresh(n=>n+1);
      setBusy(false);
    }
  }

  const info = frame && <FlightInfo data={data} snapshot={snapshot} frame={frame} current={current}
    locate={!locked ? s=>select(s,open) : undefined}
    add={editable && !playing && !editing ? ()=>{ showVideo(); setOpen(true); setEditing(true); } : undefined}/>;
  return <section className={"panel cv-flight"+(open ? " cf-open" : "")} aria-label="多视角球路">
    {planMount && current && createPortal(
      <FlightPlan scene={scene} shot={current} index={index} simulated={data.simulated}/>, planMount)}
    <div className="cf-line">
      <strong>多视角球路</strong>
      <span className="cf-sub">{data.simulated ? "模拟 · " : ""}单机位估算{data.segments.length ? " · "+data.segments.length+" 拍" : ""}</span>
      {featured && !open && <button className="cf-feature" disabled={locked}
        onClick={() => { setView("all"); select(featured); }}>第 7 拍 · 四视角</button>}
      <button className="cf-toggle" aria-expanded={open} onClick={() => {
        if (!open) { showVideo(); setView("all"); }
        else { showCourt(); setEditing(false); }
        setOpen(!open);
      }}>
        {open ? "返回俯视图" : "打开四视角"}
      </button>
    </div>
    {showPlayers && <div className="cf-row" role="group" aria-label="实拍人物复盘">
      <button onClick={() => { setEditing(false); setOpen(false); showPlayers("observations"); }}>四人跟踪</button>
      <button onClick={() => { setEditing(false); setOpen(false); showPlayers("heat"); }}>个人热区</button>
    </div>}
    {!!data.segments.length && <div className="cf-shots" ref={shotStrip} aria-label="跳至拍内">
      {data.segments.map((s,i) => {
        const rally = snapshot.rallies.findIndex(r=>r.id===s.rally_id);
        const prefix = rally >= 0 ? "回合 "+(rally+1)+" · " : "";
        return <button key={s.frame_id} disabled={locked} aria-pressed={s===current}
          data-custom-color={s.color_rev > 0}
          title={prefix+"第 "+s.number+" 拍 · "+timecode(s.start_ms)+" – "+timecode(s.end_ms)}
          aria-label={"查看"+prefix+"第 "+s.number+" 拍"} onClick={() => select(s)}
          style={{"--cf-color":s.color} as CSSProperties}>
          {rally >= 0 && (!i || data.segments[i-1].rally_id!==s.rally_id) && <small>回合 {rally+1} · </small>}
          {s.number}
        </button>;
      })}
    </div>}
    {!open && info}
    {open && <>
      {overlay && highlight && candidate && snapshot.media && createPortal(
        <span className="cf-candidate" aria-label="二维球点候选" data-frame={index}
          style={{ left:candidate[0]/snapshot.media.width_px*100+"%", top:candidate[1]/snapshot.media.height_px*100+"%" }} />,
        overlay)}
      <div className="cf-row cf-views">
        {(["all",...cameras] as const).map(name => <button key={name} aria-pressed={view===name}
          onClick={() => setView(name)}>{name==="all" ? "四视角" : views[name]}</button>)}
      </div>
      <div className={"cf-cameras"+(view==="all" ? " cf-quad" : "")}
        data-frame={index} data-color={current?.color} data-shot={current?.number}>
        {(view==="all" ? cameras : [view]).map(v => <Camera key={v} view={v} scene={scene} number={current?.number}
          single={view!=="all"} toggle={()=>setView(view==="all" ? v : "all")} />)}
      </div>
      <div className="cf-foot">
        <div className="cf-row">
          <strong>{timecode(frame?.t_ms ?? 0)}</strong>
          {info}
        </div>
        {current && <p>实线已飞过，虚线为后续估算</p>}
        {current && editable && <div className="cf-row cf-colors" aria-label="当前拍颜色">
          <span>第 {current.number} 拍改色</span>
          {Object.entries(colors).map(([name,color]) => <button key={name} aria-label={"球路改为"+name}
            title={name} disabled={busy} aria-pressed={color===current.color}
            style={{"--cf-color":color} as CSSProperties}
            onClick={() => void save("flight.color", current.frame_id, current.color_rev, {color})} />)}
        </div>}
        <div className="cf-row">
        {editable && frame && <button disabled={playing} aria-expanded={editing} onClick={() => setEditing(!editing)}>
          {playing ? "暂停后设点" : editing ? "收起设点" : "在当前帧设点"}
        </button>}
        {hasPreview && <label className="cf-sub">
          <input type="checkbox" checked={highlight} onChange={e=>setHighlight(e.target.checked)} /> 原片标出模型候选
        </label>}
        </div>
        {editing && editable && frame && !playing && <AnchorEditor key={frame.frame_id+":"+rev} frame={frame}
          anchor={anchor} rev={rev} busy={busy}
          save={(kind,point) => void save("flight.anchor",frame.frame_id,rev,{kind,point})} />}
        {!!data.anchors.length && <details className="cf-anchors">
          <summary>击球与落地 · {data.anchors.length} 个时刻</summary>
          <div className="cf-row">
            {data.anchors.map(a=><button key={a.frame_id} disabled={locked} aria-pressed={a.frame_index===index}
              onClick={()=>jump(a,a.rally_id)}>{timecode(a.t_ms)} · {a.kind==="landing" ? "落地" : sources[a.source]}</button>)}
          </div>
        </details>}
        {error && <p role="alert">{error}</p>}
        {data.warnings.map((msg,i)=><p key={i}>{msg}</p>)}
        <p>虚拟机位共享录像时间轴。球高和纵深为估计值。</p>
      </div>
    </>}
  </section>;
}
