import { useEffect, useMemo, useState } from "react";
import { trackingColors } from "./playerColors";
import { createPortal } from "react-dom";
import { request, timecode, type Calibration, type Sample, type Frame, type Media, type Observation, type Player, type Point } from "./api";

type Status = "QUEUED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELED" | "STALE";
interface Job {
  id: string; status: Status; model_version: string; progress: number | null; error: string | null;
}
interface Readiness { enabled: boolean; ready: boolean; model_version: string; message: string; ball?:boolean }
export interface VisionCandidate extends Observation {
  bbox: [number, number, number, number] | null;
  score: number | null; model_version: string | null; jobId?: string;
}
interface Assignment {
  player_id: string; state: string; candidate_id: string | null; track_id: number | null;
  foot_px?: Point | null; source?: string; correction_id?: string | null;
}
interface TrackedFrame extends Frame { players: Assignment[] }
interface JobState {
  job: Job; candidates: VisionCandidate[]; diagnostics: {elapsed_ms?: number} | null;
  tracking?: { initial_frame_id: string | null; frames: TrackedFrame[]; review_rev?: number; binding_method?:string; line_revision?:number };
}
const statusLabels: Record<Status, string> = { QUEUED: "排队中", RUNNING: "正在跟踪", SUCCEEDED: "跟踪完成", FAILED: "跟踪失败", CANCELED: "已取消", STALE: "结果已过期" };
const states: Record<string, string> = {observed: "可见", ambiguous: "身份待确认", lost: "漏检 / 遮挡", missing: "已标记不可见", uninitialized: "等待四人绑定", interpolated: "插值估计"};

export function useVision(matchId: string | undefined, media: Media | null | undefined, token: string, observationCount: number, example: boolean) {
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [scan, setScan] = useState<JobState | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const job = scan?.job;
  const pending = job?.status === "QUEUED" || job?.status === "RUNNING";
  const base = matchId ? `/matches/${encodeURIComponent(matchId)}/jobs` : "";
  useEffect(() => {
    if (!media || example) return;
    const ctl = new AbortController();
    request<{vision: Readiness;features:{ball_track:boolean}}>("/health", {signal:ctl.signal})
      .then((data) => {if (!ctl.signal.aborted) setReadiness({...data.vision,ball:data.features.ball_track});})
      .catch((e) => {if (!ctl.signal.aborted) setNotice(e.message);});
    return () => ctl.abort();
  }, [media?.id, example]);
  useEffect(() => {setScan(null); setNotice("");}, [base, media?.id]);
  useEffect(() => {
    if ((!example && !readiness?.enabled) || !media?.id || !base) return;
    const ctl = new AbortController();
    setLoading(true);
    request<JobState | null>(base + "/latest", {token, signal:ctl.signal})
      .then((data) => {if (!ctl.signal.aborted) {setScan(data); setNotice("");}})
      .catch((e) => {if (!ctl.signal.aborted) setNotice(e.message);})
      .finally(() => {if (!ctl.signal.aborted) setLoading(false);});
    return () => ctl.abort();
  }, [base, media?.id, token, readiness?.enabled, observationCount, example]);
  useEffect(() => {
    if (!job || !pending) return;
    const ctl = new AbortController();
    let timeout: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const data = await request<JobState>(`/jobs/${job!.id}`, {token, signal:ctl.signal});
        if (!ctl.signal.aborted) {setScan(data); setNotice("");}
      } catch { if (!ctl.signal.aborted) setNotice("无法读取进度，正在重试。"); }
      if (!ctl.signal.aborted) timeout = setTimeout(poll, 700);
    }
    void poll();
    return () => {ctl.abort(); clearTimeout(timeout);};
  }, [job?.id, pending, token]);
  async function start(startMs: number, endMs: number, orientation:string, divider:number, net:Point[]) {
    if (!media || !base) return;
    setBusy(true); setNotice("");
    try {
      const result = await request<Job>(base, {method:"POST", token, body:{interval_ms:0, start_ms:startMs, end_ms:endMs,
        orientation,divider,net:orientation==="net"?net:undefined}});
      setScan({job:result, candidates:[], diagnostics:null});
    } catch(e) {setNotice(e instanceof Error ? e.message : "无法启动跟踪");}
    finally {setBusy(false);}
  }
  async function cancel() {
    if (!job) return;
    setBusy(true);
    try {
      await request(`/jobs/${job.id}/cancel`, {method:"POST", token});
      setScan(await request<JobState>(`/jobs/${job.id}`, {token}));
    } catch(e) {setNotice(e instanceof Error ? e.message : "无法取消任务");}
    finally {setBusy(false);}
  }
  const index = useMemo(() => {
    const candidates = new Map<string, VisionCandidate>();
    const byFrame = new Map<string, VisionCandidate[]>();
    for (const c of scan?.candidates ?? []) {
      candidates.set(c.id, c);
      const group = byFrame.get(c.frame_id);
      if (group) group.push(c); else byFrame.set(c.frame_id, [c]);
    }
    const frames = scan?.tracking?.frames ?? [];
    return {candidates, byFrame, frames, positions:new Map(frames.map((f,i) => [f.frame_id,i]))};
  }, [scan]);
  return {scan, example, readiness, pending, notice, busy:busy || loading, start, cancel, ...index};
}
type Vision = ReturnType<typeof useVision>;

function position(p: Assignment, v:Vision) {
  if (p.state !== "observed" && p.state !== "interpolated") return null;
  return p.foot_px ?? (p.candidate_id ? v.candidates.get(p.candidate_id)?.foot_px : null);
}
interface TrailPoint {
  pixel: Point; court: Point | null; assignment: Assignment; tMs: number;
}
type Trails = Map<string, TrailPoint[]>;

function courtPosition(pixel: Point, calibration?: Calibration): Point | null {
  if (!calibration?.H) return null;
  const [x, y, w] = calibration.H.map(([a,b,c]) => a * pixel[0] + b * pixel[1] + c);
  return Math.abs(w) >= 1e-9 && Number.isFinite(x/w) && Number.isFinite(y/w) ? [x/w, y/w] : null;
}

export function currentTrails(vision: Vision, frame?: Frame, calibration?: Calibration): Trails | null {
  const at = frame && vision.positions.get(frame.frame_id);
  if (!frame || at === undefined) return null;
  const trails: Trails = new Map();
  for (const current of vision.frames[at].players) {
    const tail: TrailPoint[] = [];
    let expectedIndex = frame.frame_index;
    for (let index = at; index >= 0; index--, expectedIndex--) {
      const sample = vision.frames[index];
      if (sample.frame_index !== expectedIndex || sample.t_ms < frame.t_ms - 2000) break;
      const assignment = sample.players.find(p => p.player_id === current.player_id);
      const pixel = assignment && position(assignment, vision);
      if (!assignment || !pixel) break;
      const court = calibration && sample.t_ms >= calibration.start_ms ? courtPosition(pixel, calibration) : null;
      const next = tail[tail.length - 1];
      if (next) {
        const dt = next.tMs - sample.t_ms;
        if (dt <= 0 || dt > 500) break;
      }
      tail.push({pixel, court, assignment, tMs:sample.t_ms});
    }
    trails.set(current.player_id, tail.reverse());
  }
  return trails;
}

export function projectedTracking(vision: Vision, trails: Trails, calibration: Calibration): (Sample & { reviewLabel: string })[] {
  return Array.from(trails.values()).flatMap(tail => tail.map(({assignment:p, court, tMs}) => ({
    reviewLabel:provenance(p, vision), player_id:p.player_id, t_ms:tMs, xy_m:court, state:p.state,
    source:p.source ?? (p.candidate_id ? vision.candidates.get(p.candidate_id)?.source : undefined) ?? "model",
    calibration_id:calibration.id, observation_ids:[],
  })));
}

function provenance(p: Assignment, v: Vision) {
  const source = p.source ?? (p.candidate_id ? v.candidates.get(p.candidate_id)?.source : undefined);
  if (p.state === "interpolated" || p.source === "interpolated") return "插值";
  if (p.correction_id) {
    if (p.candidate_id) return source === "simulated" ? "人工绑定 · 模拟脚点" : "人工绑定 · 模型脚点";
    return p.state === "observed" ? "人工补点" : "人工标记";
  }
  return source === "simulated" ? "模拟" : "模型";
}

export function TrackingOverlay({vision:v, frame, players, media, trails}: {vision: Vision; trails: Trails | null; frame?: Frame; players: Player[]; media: Media}) {
  const at = frame ? v.positions.get(frame.frame_id) : undefined;
  if (at === undefined || !frame) return null;
  const f = v.frames[at];
  return <div className="tracking-overlay" data-testid="tracking-overlay" data-frame-id={frame.frame_id}>
    <svg viewBox={`0 0 ${media.width_px} ${media.height_px}`} preserveAspectRatio="none" aria-hidden="true">
      {players.map((player, i) => {
        const d = trails?.get(player.id)?.map(({pixel},j) => `${j === 0 ? "M" : "L"}${pixel[0]},${pixel[1]}`).join(" ");
        return <path key={player.id} data-player-id={player.id} d={d} fill="none" stroke={trackingColors[i]} strokeWidth="2" vectorEffect="non-scaling-stroke"/>;
      })}
    </svg>
    <div className="tracking-gaps">{players.map((player, i) => {
      const row = f.players.find(p => p.player_id === player.id);
      return row && !position(row, v) ? <span key={player.id}>{i+1} {player.name} · {states[row.state] ?? row.state}</span> : null;
    })}</div>
    {players.map((player,i) => {
      const p = f.players.find(p => p.player_id === player.id);
      const xy = p && position(p,v);
      if (!p || !xy) return null;
      return <span key={player.id} className="tracking-marker" data-testid="tracking-marker" data-player-id={player.id} data-source={p.source ?? (p.candidate_id ? v.candidates.get(p.candidate_id)?.source : undefined)} data-state={p.state} data-x={xy[0]} data-y={xy[1]} style={{left:`${100*xy[0]/media.width_px}%`,top:`${100*xy[1]/media.height_px}%`,color:trackingColors[i]}}><b>{i+1}</b><span>{player.name} · {provenance(p,v)}</span></span>;
    })}
  </div>;
}

export function VisionReview({vision:v, frame, media, players, host, seek, onSelect, onReview, onCorrect,clean,lines,overlay,showVideo}: {
  showVideo:()=>void;
  clean:boolean; lines:number; overlay:HTMLDivElement|null;
  vision: Vision; frame?: Frame; media: Media; players: Player[]; host:boolean;
  seek:(frame:TrackedFrame)=>void; onSelect:(candidate:VisionCandidate)=>void; onReview:(open:boolean)=>void; onCorrect:()=>void;
}) {
  const [range, setRange] = useState({start:0,end:Math.min(60000, media.duration_ms)});
  const [view,setView]=useState("");
  const [divider,setDivider]=useState(50);
  const [net,setNet]=useState<Point[]>([]);
  const [picking,setPicking]=useState("");
  const mode=view || (lines || clean ? "court":"rear");
  const directionOK=mode==="court" ? !!lines : mode==="net" ? net.length===2 : true;
  useEffect(()=>{setPicking("");},[frame?.frame_id]);
  const method=v.scan?.tracking?.binding_method;
  if (!v.example && !v.readiness?.enabled && !v.notice) return null;
  const job = v.scan?.job;
  const at = frame ? v.positions.get(frame.frame_id) : undefined;
  const current = at != null ? v.frames[at] : null;
  const candidates = frame ? v.byFrame.get(frame.frame_id) ?? [] : [];
  const uncertain = v.frames.filter(f => f.players.some(p => p.state !== "observed"));
  const hasGap = (f:TrackedFrame) => f.players.some(p => p.state !== "observed");
  const gapStarts = uncertain.filter(f => {
    const i = v.positions.get(f.frame_id)!;
    return i === 0 || !hasGap(v.frames[i-1]);
  });
  const next = gapStarts.find(f => f.frame_index > (frame?.frame_index ?? -1)) ?? gapStarts[0];
  return <section className="panel detail" id="tracking-tools" aria-label="四人自动跟踪"><h2>四人自动跟踪</h2><div className="detail-body">
    {v.example ? <p>Rally 19 已分析示例 · 纠错仅保存到本次副本。</p> : <p>{v.readiness?.ready ? "模型就绪" : "模型未就绪"} · {v.readiness?.model_version} {v.readiness?.ready ? "" : v.readiness?.message}</p>}
    {host && !v.example && <div className="field-pair"><label>扫描开始 (ms)<input type="number" min="0" max={media.duration_ms} value={range.start} onChange={e => setRange({...range,start:Number(e.target.value)})}/></label><label>扫描结束 (ms)，最长 60 秒<input type="number" min="1" max={media.duration_ms} value={range.end} onChange={e => setRange({...range,end:Number(e.target.value)})}/></label></div>}
    {host && !v.example && <>
      <label>分队依据<select value={mode} onChange={e=>{setView(e.target.value);setPicking("");}} disabled={v.pending}>
        <option value="court">按场线分队 · A 队近端</option>
        <option value="rear">后场全景 · 按前后距离</option>
        <option value="net">斜拍 · 点选网柱脚</option>
        <option value="left">侧拍 · A 队在左</option>
        <option value="right">侧拍 · A 队在右</option>
        <option value="near">低位 · A 队在下</option>
      </select></label>
      {mode==="court" && <small>{lines ? "只在有场线的帧按脚点分队。请核对方向及名单。":"请先分析场线，或选择机位方向。"}</small>}
      {["left","right","near"].includes(mode) && <label>分隔线距{mode==="near"?"上":"左"}边 {divider}%
        <input type="range" min={1} max={99} value={divider} onChange={e=>setDivider(+e.target.value)}/></label>}
      {mode==="net" && <>
        <small>固定镜头下，暂停后从远到近点两侧网柱与地面的交点。面向远端时左侧为 A 队。若分反请交换顺序。镜头移动后请分段重选。</small>
        <div className="actions"><button disabled={!frame || !overlay || v.pending} onClick={()=>{
          if(picking)setPicking("");else if(frame){showVideo();setNet([]);setPicking(frame.frame_id);document.getElementById("replay")?.scrollIntoView();}
        }}>{picking?"退出选点":"点选两根网柱"}</button>
        <span>已选 {net.length} / 2</span>
        {net.length===2 && <button onClick={()=>setNet([net[1],net[0]])}>交换顺序</button>}</div>
        {overlay && picking && picking===frame?.frame_id && createPortal(<div className="court-lines-pick" onPointerDown={e=>e.stopPropagation()}
          onClick={e=>{const box=e.currentTarget.getBoundingClientRect();
            const point:Point=[(e.clientX-box.left)/box.width,(e.clientY-box.top)/box.height];
            if(net.length===1)setPicking("");setNet([...net,point]);}}>
          <span>点选第 {net.length+1} 根网柱脚</span>
          {net.map(([x,y],i)=><b key={i} style={{left:x*100+"%",top:y*100+"%"}}>{i+1}</b>)}
        </div>,overlay)}
      </>}
      <div className="actions"><button className="primary" disabled={!directionOK || !v.readiness?.ready || v.busy || v.pending || range.start < 0 || range.end > media.duration_ms || range.end <= range.start || range.end - range.start > 60000} onClick={() => void v.start(range.start,range.end,mode,divider/100,net)}>开始自动跟踪</button>{v.pending && <button disabled={v.busy} onClick={() => void v.cancel()}>取消跟踪</button>}</div>
    </>}
    {job && <p role="status" data-testid="tracking-status">{statusLabels[job.status]}{job.progress == null ? "" : ` · ${Math.round(job.progress*100)}%`}{v.scan?.diagnostics?.elapsed_ms != null ? ` · ${(v.scan.diagnostics.elapsed_ms/1000).toFixed(1)} 秒` : ""}</p>}
    {(v.notice || job?.error) && <p className="error" role="alert">{v.notice || job?.error}</p>}
    {v.frames.length > 0 && <>
      <p className="muted">{!method || method.startsWith("near_pair") ? "近远两队各自从左到右暂编。" : "逐队暂编，侧拍按上下，斜拍沿网柱点选顺序，其余按左右。"}四人均有位置 {v.frames.length-uncertain.length} / {v.frames.length} 帧，待核对 {gapStarts.length} 段。{v.scan?.tracking?.review_rev ? `当前采用像素纠错 v${v.scan.tracking.review_rev}。` : ""}</p>
      {method==="court" && lines!==v.scan?.tracking?.line_revision && <p role="alert">场线已变更，请重新跟踪后再核对身份。</p>}
      <ul className="tracking-roster">{players.map((player,i) => {
        const p = current?.players.find(p => p.player_id === player.id);
        return <li key={player.id} data-testid="tracking-player" data-player-id={player.id} data-state={p?.state ?? "unanalyzed"}><b style={{color:trackingColors[i]}}>{i+1} {player.name}</b> {p ? states[p.state] ?? p.state : "此帧无分析"}{p?.correction_id ? ` · ${provenance(p,v)}` : ""}</li>;
      })}</ul>
      <div className="actions">{next && <button onClick={() => seek(next)}>下一处不确定</button>}{host && current && <button onClick={onCorrect}>纠正当前帧</button>}</div>
      {host && current && <details key={job?.id} onToggle={event => onReview(event.currentTarget.open)}><summary>审阅当前帧候选 ({candidates.length})</summary>
        <p className="muted">{timecode(current.t_ms)} · 选择候选后，在「人工脚点与轨迹版本」中指定球员并保存。也可以直接点选脚点或标记不可见。</p>
        <div className="actions">{candidates.map((c,i) => <button key={c.id} onClick={() => onSelect({...c,jobId:job!.id})}>当前帧候选 #{i+1}{c.score == null ? "" : ` · ${c.score.toFixed(2)}`}</button>)}</div>
      </details>}
    </>}
  </div></section>;
}
