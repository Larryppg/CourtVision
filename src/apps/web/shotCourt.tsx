import { useState } from "react";
import { type Player, type Point, type Branch, type Snapshot, newId, timecode } from "./api";
import { CourtTemplate } from "./main";
import { Shot, zones, zoneName, zonePoint, sourceName } from "./shotTypes";
import { trackingColors } from "./playerColors";
import { branchSide, CoverageMap, observed, onCourt, useReference } from "./coverage";

export function ZoneOptions() { return <>{zones.map(z => <option key={z} value={z}>{zoneName(z)}</option>)}</>; }
const footStates:Record<string,string> = {lost:"丢号或遮挡",missing:"缺少脚点",ambiguous:"身份待确认",uninitialized:"尚未绑定",interpolated:"插值估计"};
type ShotBranch = Branch & {shot_ref?: string; shot_frame_id?: string};
export function ShotCourt({snapshot,token,shot,players,branches,matchId,canEdit,save,variant,setVariant}:{
  variant:string;setVariant:(id:string)=>void;
  snapshot:Snapshot; token:string;
  shot:Shot;players:Player[];branches:ShotBranch[];matchId:string;canEdit:boolean;
  save:(b:ShotBranch)=>Promise<boolean>;
}) {
  const [player,setPlayer]=useState(shot.hitter_id ?? players[0].id);
  const [zone,setZone]=useState("");
  const [busy,setBusy]=useState(false);
  const saved=branches.filter(b=>b.state==="SAVED" && (!b.rally_id || b.rally_id===shot.rally_id)
    && (!b.frame_id || b.frame_id===shot.frame_id)
    && (b.shot_ref ? b.shot_ref===shot.id : b.t_ms===shot.t_ms));
  const branch=saved.find(b=>b.id===variant);
  const moved=Boolean(branch?.shot_frame_id && branch.shot_frame_id!==shot.frame_id);
  const actual=new Map<string,Point>();
  for (const p of shot.positions) {
    const zoneLocation=p.zone ? zonePoint(p.zone,p.team===shot.near_team) : null;
    const loc:Point|null=p.zone_source==="manual" ? zoneLocation
      : p.xy_m ? [p.xy_m[0]/6.1,1-p.xy_m[1]/13.4] : zoneLocation;
    if(loc) actual.set(p.player_id,loc);
  }
  const reference = useReference(snapshot, branch, token);
  const team = players.find(p=>p.id===player)!.team;
  const preview = zonePoint(zone,team===shot.near_team);
  const side = branch && branchSide(branch,snapshot,snapshot.rallies.find(r=>r.id===shot.rally_id) ?? null);
  const planTeam = preview ? team : side?.team ?? team;
  const half = planTeam === shot.near_team ? "near" : "far";
  const version = branch ? reference : snapshot.room.revision;
  const atShot = observed(snapshot, version, shot.t_ms, planTeam, shot.frame_id);
  const sameTeam = (id:string) => players.find(p=>p.id===id)?.team===planTeam;
  const positions = (branch?.positions ?? []).filter(p => sameTeam(p.player_id) && (!preview || p.player_id!==player))
    .map(p => p.source === "actual_reference" && !atShot.some(a => a.player_id===p.player_id)
      ? {...p,source:"hypothesis" as const} : p);
  if (preview && !moved) {
    for (const p of atShot.filter(onCourt)) {
      if (p.player_id !== player && !positions.some(q=>q.player_id===p.player_id)) positions.push(p);
    }
    positions.push({player_id:player,xy_m:[preview[0]*6.1,(1-preview[1])*13.4],source:"hypothesis"});
  }
  const hypo = new Map<string,Point>(positions.map(p=>[p.player_id,[p.xy_m[0]/6.1,1-p.xy_m[1]/13.4]]));
  const proposal: Branch = {
    id:"draft",match_id:matchId,shot_ref:shot.id,shot_frame_id:shot.frame_id,rally_id:shot.rally_id,t_ms:shot.t_ms,rev:0,state:"DRAFT",
    reference_revision:atShot.length ? version!.id : null, positions, half,
    speed_m_s:branch?.speed_m_s ?? 3,window_s:branch?.window_s ?? 1,
  };
  const hitter=players.find(p=>p.id===shot.hitter_id);
  const from=hitter && shot.hitter_confirmed ? actual.get(hitter.id) : null;
  const to=shot.landing_zone && shot.hitting_team ? zonePoint(shot.landing_zone,shot.hitting_team!==shot.near_team) : null;
  async function saveVariant() {
    if(!preview || busy || moved)return;
    setBusy(true);
    const id=newId();
    try {
      const ok=await save({...proposal,id,state:"SAVED"});
      if(ok){setVariant(id);setZone("");}
    }finally{setBusy(false);}
  }
  return <section className="shot-court-block" aria-label="本拍站位"><h3>击球时站位</h3>
    {branch && moved && <p role="status">方案基于第 {Number(branch.shot_frame_id?.split(":").at(-1))+1} 帧（{timecode(branch.t_ms)}），本拍已移至第 {shot.frame_index+1} 帧（{timecode(shot.t_ms)}）。选择“仅看原站位”可从当前帧另建方案。</p>}
    <div className="shot-board"><CourtTemplate>
      {from && to && <svg className="shot-line" viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="标注球线示意">
        <line x1={100*from[0]} y1={100*from[1]} x2={100*to[0]} y2={100*to[1]} stroke="white" strokeDasharray="4 3" vectorEffect="non-scaling-stroke"/>
        <circle cx={100*to[0]} cy={100*to[1]} r="1.6" fill="white"/></svg>}
      {players.map((p,i)=>{const a=actual.get(p.id),b=hypo.get(p.id);return <span key={p.id}>
        {a && <span className="shot-dot" title={p.name} style={{left:a[0]*100+"%",top:a[1]*100+"%",background:trackingColors[i]}}>{i+1}</span>}
        {b && <span className="shot-dot hypothetical" title={p.name+" · 替代站位"} style={{left:b[0]*100+"%",top:b[1]*100+"%",color:trackingColors[i]}}>{i+1}</span>}
      </span>;})}</CourtTemplate></div>
    <p className="muted">近端 {shot.near_team} 队 · 实心为已知站位，空心为假设。人工分区显示在区中心。{from&&to ? "虚线示意击球站位至标注落区。" : "补齐击球者、站位和落区后可看球线示意。"}</p>
    <ul className="shot-positions">{players.map((p,i)=>{
      const pos=shot.positions.find(x=>x.player_id===p.id);
      const role=p.id===shot.hitter_id ? (shot.hitter_confirmed?"击球者":"待确认击球者") : !shot.hitting_team ? p.team+" 队" : p.team===shot.hitting_team ? (shot.hitter_confirmed?"队友":"击球方") : "对手";
      return <li key={p.id}><b style={{color:trackingColors[i]}}>{i+1} {p.name}</b>
        <span>{role} · {zoneName(pos?.zone)}{pos?.zone_source==="manual"?" · 人工分区":pos?.zone_source?" · "+sourceName(pos.zone_source):" · 分区待补"}
          {pos?.foot_px && pos.state==="observed" ? <small>原始脚点 {pos.foot_px.map(Math.round).join(", ")} px · {sourceName(pos.source)}{pos.xy_m&&" · 场地 "+pos.xy_m.map(v=>v.toFixed(2)).join(", ")+" m"}</small>
            : <small>{footStates[pos?.state ?? "missing"] ?? "脚点未知"}</small>}
        </span></li>;
    })}</ul>
    <details><summary>替代站位推演</summary>
    {saved.length>0 && <label>已存站位方案<select value={variant} onChange={e=>{setVariant(e.target.value);setZone("");}}><option value="">仅看原站位</option>{saved.map((b,i)=><option key={b.id} value={b.id}>方案 {i+1} · {timecode(b.t_ms)}{!b.shot_ref && " · 按同时间关联"}</option>)}</select></label>}
    <div className="field-pair"><label>推演球员<select value={player} onChange={e=>setPlayer(e.target.value)}>{players.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>替代区域<select value={zone} onChange={e=>setZone(e.target.value)}><option value="">选择区域</option><ZoneOptions/></select></label></div>
    <button disabled={!zone||busy||moved||!canEdit} onClick={()=>void saveVariant()}>保存替代站位</button>
    {!moved && (preview || branch) && <CoverageMap branch={preview ? proposal : branch!}
      half={half} team={planTeam} actual={atShot} proposed={positions}/>}
    </details>
  </section>;
}
