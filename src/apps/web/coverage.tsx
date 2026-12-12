import { useEffect, useId, useState } from "react";
import { activeCalibration, request, type Branch, type Position, type Rally, type Revision, type Snapshot } from "./api";
import "./coverage.css";

const width = 6.1, depth = 6.7, cell = .25;
export const otherTeam = (team: string) => team === "A" ? "B" : "A";
export const includesTime = (r: Rally, ms: number) => r.start_ms <= ms && ms <= r.end_ms;

function owner(branch: Branch, snapshot: Snapshot) {
  return branch.rally_id ?? snapshot.room.annotations.find(a => a.id === branch.shot_ref)?.shot?.rally_id;
}

export function inReport(branch: Branch, snapshot: Snapshot, rally: Rally | null) {
  if (!rally) return true;
  return includesTime(rally, branch.t_ms) && (!(branch.shot_ref || branch.rally_id) || owner(branch, snapshot) === rally.id);
}

export function branchSide(branch: Branch, snapshot: Snapshot, rally: Rally | null) {
  const ids = new Set(branch.positions.map(p => p.player_id));
  const teams = new Set(snapshot.match.players.filter(p => ids.has(p.id)).map(p => p.team));
  const onlyTeam = teams.size === 1 ? [...teams][0] : undefined;
  const candidates = snapshot.rallies.filter(r => includesTime(r, branch.t_ms));
  const id = owner(branch, snapshot) ?? rally?.id ?? (candidates.length === 1 ? candidates[0].id : undefined);
  const near = id ? snapshot.rally_sides?.[id]?.near_team ?? "A"
    : onlyTeam ? (branch.half === "near" ? onlyTeam : otherTeam(onlyTeam)) : "A";
  const team = onlyTeam ?? (branch.half === "near" ? near : otherTeam(near));
  const half: Branch["half"] = team === near ? "near" : "far";
  return {near, team, half};
}

// Older plans stay bound to the published revision they were created from.
export function useReference(snapshot: Snapshot, branch: Branch | null | undefined, token: string) {
  const latest = snapshot.room.revision;
  const [older, setOlder] = useState<{path:string; revision:Revision}>();
  const id = branch?.reference_revision;
  const path = id && id !== latest?.id
    ? `/matches/${encodeURIComponent(snapshot.match.id)}/tracks?revision_id=${encodeURIComponent(id)}&start_ms=${branch?.t_ms}&end_ms=${branch?.t_ms}`
    : "";
  useEffect(() => {
    if (!path) return;
    const ctl = new AbortController();
    request<{revision:Revision}>(path, { token, signal:ctl.signal })
      .then(({revision}) => { if (!ctl.signal.aborted) setOlder({path,revision}); })
      .catch(() => { if (!ctl.signal.aborted) setOlder(undefined); });
    return () => ctl.abort();
  }, [path, token]);
  return id === latest?.id ? latest : older?.path === path ? older.revision : null;
}

export function observed(snapshot: Snapshot, revision: Revision | null, ms: number, team: string, frameId?:string): Position[] {
  const ids = new Set(snapshot.match.players.filter(p => p.team === team).map(p => p.id));
  const evidence = new Set(frameId ? snapshot.observations.filter(o=>o.frame_id===frameId).map(o=>o.id) : []);
  return revision?.samples.flatMap(p => p.t_ms === ms && ids.has(p.player_id) && p.xy_m &&
    (!frameId || (p.observation_ids.length && p.observation_ids.every(id=>evidence.has(id)))) &&
    p.state === "observed" && activeCalibration(snapshot, ms, p.calibration_id)
    ? [{player_id:p.player_id, xy_m:p.xy_m, source:"actual_reference" as const}] : []) ?? [];
}

export function onCourt(p: Position) {
  const [x,y] = p.xy_m;
  return x >= 0 && x <= width && y >= 0 && y <= depth * 2;
}

const percent = (fraction: number) => `${(100 * Math.min(1, fraction)).toFixed(1)}%`;

export function CoverageMap({ branch, half, team, proposed, actual }: {
  branch: Branch; half: Branch["half"]; team: string; proposed: Position[]; actual: Position[];
}) {
  const pattern = useId();
  if (!proposed.length) return <p className="muted">添加站位后显示覆盖估计。</p>;
  const comparable = actual.length === proposed.length && actual.every(p => proposed.some(q => q.player_id === p.player_id));
  const radius = branch.speed_m_s * branch.window_s;
  const base = half === "near" ? 0 : depth;
  let before = 0, after = 0, overlap = 0, gained = 0, lost = 0;
  const regions = { retained:"", gained:"", lost:"", overlap:"" };
  for (let x=0; x<width; x+=cell) {
    const dx = Math.min(cell,width-x);
    for (let y=0; y<depth; y+=cell) {
      const dy = Math.min(cell,depth-y);
      const area = dx * dy / (width * depth);
      const covers = (p:Position) => Math.hypot(x + dx/2 - p.xy_m[0], base + y + dy/2 - p.xy_m[1]) <= radius;
      const was = comparable && actual.some(covers);
      const hits = proposed.filter(covers).length;
      const square = `M${x} ${y}h${dx}v${dy}h-${dx}Z`;
      if (was) before += area;
      if (hits) {
        after += area;
        if (comparable && !was) { gained += area; regions.gained += square; }
        else regions.retained += square;
        if (hits > 1) { overlap += area; regions.overlap += square; }
      } else if (was) { lost += area; regions.lost += square; }
    }
  }
  return <figure className="coverage-map" aria-label="补位覆盖示意" data-comparable={comparable}>
    <svg role="img" aria-label={comparable ? "半场补位差异图" : "假设半场覆盖图"} viewBox="0 0 6.1 6.7">
      <defs><pattern id={pattern} width=".17" height=".17" patternUnits="userSpaceOnUse">
        <path d="M0 .17L.17 0" stroke="#ffffff" strokeWidth=".045"/></pattern></defs>
      <g transform="translate(0 6.7) scale(1 -1)">
        <path d={regions.retained} fill="#437997"/><path d={regions.gained} fill="#0bab88"/>
        <path d={regions.lost} fill="#dc7042"/><path d={regions.overlap} fill={`url(#${pattern})`}/>
        <g transform={half === "far" ? "translate(0 6.7) scale(1 -1)" : undefined}>
          <path d="M.46 0V6.7 M5.64 0V6.7 M0 .76H6.1 M0 4.72H6.1 M3.05 0V4.72" stroke="#ffffff99" strokeWidth=".035"/>
          <path d="M0 6.65H6.1" stroke="white" strokeWidth=".1"/>
        </g>
        {comparable && actual.map(p => <circle key={p.player_id} cx={p.xy_m[0]} cy={p.xy_m[1]-base} r=".13" fill="white" stroke="#152d38" strokeWidth=".04"/>)}
        {proposed.map(p => <circle key={p.player_id} cx={p.xy_m[0]} cy={p.xy_m[1]-base} r=".19" fill="none" stroke="#ffda69" strokeWidth=".07"/>)}
      </g>
    </svg>
    <figcaption>
      <strong>{team} 队 · {half === "near" ? "近端" : "远端"} · {branch.state === "SAVED" ? "方案 v"+branch.rev : "草稿"}</strong>
      <span>假设 {proposed.length} 人 · 覆盖 {percent(after)} · 空缺 {percent(1-after)}</span>
      {comparable ? <>
        <span>● 已发布观测 {actual.length} 人 · 覆盖 {percent(before)}</span>
        <span><i className="gain"/>新增 {percent(gained)}　<i className="loss"/>让出 {percent(lost)}</span>
      </> : <span>纯战术示意 · 缺少同帧、同一组球员的有效观测</span>}
      <span>○ 假设站位 · 斜线为双人重叠 {proposed.length > 1 ? percent(overlap) : "—"}</span>
      <small>{branch.speed_m_s} m/s × {branch.window_s} s · 按半场面积估计</small>
      {comparable && <small>参考轨迹 {branch.reference_revision}</small>}
    </figcaption>
  </figure>;
}
