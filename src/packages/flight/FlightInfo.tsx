import { activeCalibration, timecode, type Frame, type Snapshot } from "../../apps/web/api";
import type { FlightScene, Point3 } from "./projection";

export type Cursor = Pick<Frame, "frame_index" | "t_ms">;
type Sample = Cursor & { point: Point3; model_pixel?: [number,number] };
export type Anchor = Cursor & {
  frame_id: string; kind: "hit" | "landing" | "unknown"; point: Point3 | null;
  source: string; clip_start: number; rally_id: string | null; end_note?: string;
};
export type Segment = {
  frame_id: string; number: number; start_index: number; end_index: number;
  start_ms: number; end_ms: number; color: string; color_rev: number;
  fit_status?: string;
  method: "image_fit" | "anchor_estimate"; inlier_count: number | null;
  evidence_count: number; manual_count: number; samples: Sample[];
  clip_start: number; rally_id: string | null;
};
export type Replay = {
  pixel_ranges?: [number,number,string][]; model_enabled?: boolean;
  enabled: boolean; rev: number; anchors: Anchor[]; segments: Segment[];
  warnings: string[]; anchor_revs: Record<string, number>; simulated: boolean;
};

export const sources: Record<string, string> = {
  zone_estimate: "击球者分区", stance_estimate: "击球者站位", manual_estimate: "手动设点",
  review_estimate: "人工读片", missing: "位置待补",
};
const pixels: Record<string,string> = {
  model:"本帧有二维模型候选", manual:"本帧有人工二维球点", invisible:"本帧模型未检出",
  manual_hidden:"本帧人工标记不可见", missing:"本帧未计算或离线结果缺帧", filtered:"本帧模型候选已筛除，可对照原始球点",
};
const fit: Record<string,string> = {
  no_calibration:"本拍无有效标定", camera_unavailable:"机位参数不足",
  no_pixels:"拍内缺少二维球点", insufficient_fit:"二维证据不足以拟合",
};

function range(s:Segment) {
  return timecode(s.start_ms)+" – "+timecode(s.end_ms);
}

function intervals(shots:Segment[]) {
  const spans: {first:Segment; last:Segment}[]=[];
  for (const shot of shots) {
    const tail=spans.at(-1);
    if (tail && tail.last.end_index===shot.start_index && tail.last.clip_start===shot.clip_start)
      tail.last=shot;
    else spans.push({first:shot,last:shot});
  }
  return spans.map(({first,last})=>timecode(first.start_ms)+" – "+timecode(last.end_ms)).join("、");
}

function gap(segments:Segment[], anchors:Anchor[], index:number) {
  const before = anchors.findLast(a=>a.frame_index<=index);
  const after = anchors.find(a=>a.frame_index>index);
  if (before?.kind==="landing" && !after) return "估计落地后";
  if (before?.kind==="landing") return "落地后，等待下一次击球";
  if (before?.kind==="unknown" || after?.kind==="unknown") return "击球位置待补";
  if (!before && segments.length && after?.frame_index===segments[0].start_index) return "首拍前";
  if (!before && !after) return "还没有击球点，请暂停后连续标两点";
  if (!before) return "缺起点";
  if (!after) return before.end_note ?? "缺下一次击球或落地点";
  if (after.clip_start!==before.clip_start) return "原片切换，球路断开";
  if (after.t_ms<=before.t_ms) return "端点时间重合";
  if (after.t_ms-before.t_ms>4000) return "端点相隔超过 4 秒";
  return "本段依据不足，请核对端点与回合";
}

/** Use the same ordinal, point and curve split as every virtual camera. */
export function FlightPlan({ scene, shot, index, simulated }: {
  scene:FlightScene; shot:Segment; index:number; simulated:boolean;
}) {
  if (!scene.ball) return null;
  const coords = ([x,y]:Point3) => [244*x,536*(1-y)];
  const line = (points:Point3[]) => points.map(p=>coords(p).join(",")).join(" ");
  const [cx,cy]=coords(scene.ball);
  const label=(simulated ? "模拟 · " : "")+(shot.method==="image_fit" ? "拟合估算" : "端点估算")+" · 第 "+shot.number+" 拍";
  return <>
    <svg className="cf-plan" viewBox="0 0 244 536" preserveAspectRatio="none" role="img"
      aria-label={label} data-frame={index} data-shot={shot.number} fill="none" strokeLinecap="round" strokeLinejoin="round">
      {scene.future.length>1 && <polyline className="cf-future" stroke="#f4f9f5" opacity=".88" strokeWidth="2.8"
        strokeDasharray="4 7" points={line(scene.future)}/>}
      {scene.past.length>1 && <polyline className="cf-past" stroke={scene.color} strokeWidth="4" points={line(scene.past)}/>}
      <circle cx={cx} cy={cy} r="7.5" stroke="#102829" strokeWidth="2" fill={scene.color}/>
    </svg>
    <span className="cf-plan-label">{label}</span>
  </>;
}

export function FlightInfo({data, snapshot, frame, current, locate, add}:{
  data:Replay; snapshot:Snapshot; frame:Frame; current?:Segment;
  locate?: (s:Segment)=>void; add?:()=>void;
}) {
  const {t_ms:ms,frame_index:index}=frame;
  const matches=snapshot.rallies.filter(r=>r.start_ms<=ms && ms<=r.end_ms);
  const rally=matches[0];
  const scope=rally?.id ?? null;
  const shots=data.segments.filter(s=>s.rally_id===scope);
  const anchors=data.anchors.filter(a=>a.rally_id===scope);
  const target=shots.find(s=>s.start_index>index) ?? shots.at(-1);
  const name=rally ? "回合 "+(snapshot.rallies.indexOf(rally)+1) : snapshot.rallies.length ? "回合外" : "全片";
  const status=data.pixel_ranges?.find(([start,end])=>start<=index && index<=end)?.[2];
  const evidence=status ? pixels[status] : data.model_enabled===false ? "二维模型已关闭" : "本帧无二维球点记录";
  const start=anchors.find(a=>a.frame_index===current?.start_index);
  const end=anchors.find(a=>a.frame_index===current?.end_index);
  const origin=[...new Set([start,end].map(a=>a && sources[a.source]).filter(Boolean))].join("、");
  const reason=matches.length>1 ? "重叠回合，已断开" :
    !rally && snapshot.rallies.length && !anchors.length ? "回合间隙" : gap(shots,anchors,index);
  return <div className="cf-status">
    <span><b>{name} · {shots.length} 拍</b>{shots.length>0 && " · 可回看 "+intervals(shots)}</span>
    <span>{current ? "第 "+current.number+" 拍 · "+range(current) : reason}</span>
    {current ? <span>{current.method==="image_fit"
      ? "二维球点拟合 · "+current.inlier_count+"/"+current.evidence_count+" 点（人工 "+current.manual_count+"）"
      : ["端点估算",origin,fit[current.fit_status ?? ""]].filter(Boolean).join(" · ")}</span>
      : <>
        <span>{evidence}{!activeCalibration(snapshot,ms) ? " · 未标定，可手动估算" : ""}</span>
        {target && locate && matches.length<=1 && <button onClick={()=>locate(target)} title={range(target)}>定位有效拍</button>}
        {add && <button onClick={add}>补球点</button>}
      </>}
  </div>;
}
