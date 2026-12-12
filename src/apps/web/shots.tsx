import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError, newId, request, timecode, type Branch, type Frame, type Rally, type Snapshot } from "./api";
import { ShotCourt, ZoneOptions } from "./shotCourt";
import { ShotCompare } from "./shotCompare";
import { BallTrack } from "./ballTrack";
import { depthLabels, outcomes, outcomeText, zoneName, type Matches, type Shot, type ShotAction, type ShotBook } from "./shotTypes";

type Draft = Pick<Shot,"id"|"rev"|"rally_id"|"frame_id"|"frame_index"|"t_ms"|"hitter_id"|"hitting_team"|"hitter_confirmed"|"stroke"|"landing_zone"|"outcome"|"outcome_team"|"note"|"adjustment"|"zones"|"ball_marks">;
const criteriaLabels={team:"击球方",hitter_depth:"击球者前中后场",pair_zones:"双人站位分区"};
function errorText(e:unknown){return e instanceof Error ? e.message : "请求失败，请重试";}
function newDraft(frame:Frame,rally:Rally):Draft {
  return {id:newId(),rev:0,rally_id:rally.id,frame_id:frame.frame_id,frame_index:frame.frame_index,t_ms:frame.t_ms,
    hitter_id:null,hitting_team:null,hitter_confirmed:false,stroke:null,landing_zone:null,outcome:null,note:"",adjustment:"",zones:{}};
}
function reason(item:string) {return (criteriaLabels as Record<string,string>)[item] ?? item;}

function MyAdjustment({action,save}:{action?:ShotAction;save:(text:string)=>Promise<void>}) {
  const [text,setText]=useState(action?.text ?? "");
  const [pending,setPending]=useState(false);
  return <form className="form-stack shot-personal-action" onSubmit={async e=>{
    e.preventDefault();setPending(true);
    try{await save(text.trim());}finally{setPending(false);}
  }}>
    <label>我的下场调整<textarea value={text} maxLength={2000} onChange={e=>setText(e.target.value)}/></label>
    <button disabled={pending || !text.trim() || text.trim()===action?.text}>保存我的调整</button>
  </form>;
}
export function Shots({snapshot,frame,roomPath,token,stream,offset,locked,playing,pin,overlay,frames,trackingRevision,pause,jump,jumpFreely,saveBranch,selectedRallyId,onSelectRally,markRequest,markHint}:{
  selectedRallyId:string; onSelectRally:(id:string)=>void; markRequest:number; markHint?:{index:number;hitter:string|null};
  playing:boolean;
  snapshot:Snapshot; frame:Frame|undefined;roomPath:string;token:string;stream:string;offset:number;locked:boolean;
  pause:()=>void;jump:(s:Pick<Shot,"t_ms"|"frame_index">)=>void; saveBranch:(b:Branch)=>Promise<boolean>;
  jumpFreely:(s:Shot)=>void;
  pin:{id:string}|null;
  overlay:HTMLDivElement|null;frames:Frame[];
  trackingRevision:string;
}) {
  const [book,setBook]=useState<ShotBook>({shots:[],sides:{}});
  const [selected,setSelected]=useState("");
  const [variant,setVariant]=useState("");
  const [draft,setDraft]=useState<Draft|null>(null);
  const [explicitTeam,setExplicitTeam]=useState(false);
  const [picking,setPicking]=useState(false);
  const frameMap=useMemo(()=>new Map(frames.map(f=>[f.frame_id,f])),[frames]);
  const [busy,setBusy]=useState(false),[error,setError]=useState(""),[status,setStatus]=useState("");
  const [criteria,setCriteria]=useState(["team","hitter_depth"]);
  const [results,setResults]=useState<Matches|null>(null),[compareId,setCompareId]=useState("");
  const [leftId,setLeftId]=useState("");
  const [query,setQuery]=useState<{id:string}|null>(null);
  const [repair,setRepair]=useState<{source:Shot;missing:string[]}|null>(null);
  const [searching,setSearching]=useState(false);
  const compare=results?.matches.find(m=>m.shot.id===compareId)?.shot;
  const [epoch,setEpoch]=useState(0);
  const rallies=snapshot.rallies ?? [];
  const players=snapshot.match.players;
  const editable=snapshot.role!=="viewer";
  const canEditShot=(s:Shot)=>snapshot.role==="host" || (editable && s.actor_id===snapshot.actor_id);
  const invalidate=useCallback(()=>{setQuery(null);setResults(null);setCompareId("");setLeftId("");setSearching(false);setRepair(null);},[]);
  const openPin=useEffectEvent((id:string)=>{
    if(draft){setStatus("已保留编辑中的击球记录，请先保存或取消编辑。");return;}
    setSelected(id);setPicking(false);invalidate();
  });
  useEffect(()=>{if(pin)openPin(pin.id);},[pin]);
  const sideRevision=JSON.stringify(snapshot.rally_sides);
  const rallyRevision=(snapshot.rallies ?? []).map(r=>[r.id,r.start_ms,r.end_ms].join("/")).join(",");
  const calibrationRevision=(snapshot.calibrations ?? []).map(c=>[c.id,c.state,c.start_ms,c.end_ms].join("/")).join(",");
  const annotationRevision=useMemo(()=>snapshot.room.annotations.filter(a=>a.shot || a.shot_ref)
    .map(a=>a.id+"/"+a.rev).join(","),[snapshot.room.annotations]);
  const branchRevision=useMemo(()=>snapshot.room.branches.map(b=>b.id+"/"+b.rev).join(","),[snapshot.room.branches]);
  useEffect(()=>{
    const ctl=new AbortController();
    request<ShotBook>(roomPath+"/shots",{token,signal:ctl.signal})
      .then(b=>{if(!ctl.signal.aborted){setBook(prev=>JSON.stringify(prev)===JSON.stringify(b)?prev:b);}})
      .catch(e=>{if(!ctl.signal.aborted)setError(errorText(e));});
    return ()=>ctl.abort();
  },[roomPath,token,epoch,sideRevision,rallyRevision,calibrationRevision,annotationRevision,branchRevision,trackingRevision,snapshot.room.revision?.id,snapshot.observations?.length]);
  // An overlap has no default owner. A draft stays with its original rally even after seeking.
  const touching=frame ? rallies.filter(r=>r.start_ms<=frame.t_ms && frame.t_ms<=r.end_ms) : [];
  const activeRally=touching.length===1 ? touching[0] : touching.find(r=>r.id===selectedRallyId);
  const inSelection=(s:Shot)=>!selectedRallyId || s.rally_id===selectedRallyId;
  const displayed=book.shots.find(s=>s.id===selected && inSelection(s)) ?? book.shots.find(inSelection);
  const displayedId=displayed?.id;
  useEffect(()=>{
    if(!query || repair)return;
    if(query.id!==displayedId){invalidate();return;}
    const ctl=new AbortController();
    setSearching(true);
    request<Matches>(roomPath+"/shots/"+query.id+"/similar?criteria="+encodeURIComponent(criteria.join(",")),{token,signal:ctl.signal})
      .then(data=>{if(!ctl.signal.aborted){
        setResults(data);setCompareId(id=>data.matches.some(m=>m.shot.id===id)?id:"");
        setLeftId(id=>data.matches.some(m=>m.shot.id===id)?id:"");
      }})
      .catch(e=>{if(!ctl.signal.aborted)setError(errorText(e));})
      .finally(()=>{if(!ctl.signal.aborted)setSearching(false);});
    return ()=>ctl.abort();
  },[query,criteria,book,roomPath,token,displayedId,repair,invalidate]);
  const leftOptions=results?.matches.map(m=>m.shot).filter(s=>s.rally_id!==compare?.rally_id) ?? [];
  const comparisonLeft=leftOptions.find(s=>s.id===leftId) ?? displayed;
  const marks=draft ? draft.ball_marks ?? [] : displayed?.ball_marks ?? [];
  const orderedMarks=marks.slice().sort((a,b)=>(frameMap.get(a.frame_id)?.frame_index ?? 0)-(frameMap.get(b.frame_id)?.frame_index ?? 0));
  const currentIndex=orderedMarks.findIndex(m=>m.frame_id===frame?.frame_id);
  let firstIndex=currentIndex;
  let expectedFrame=frame?.frame_index ?? 0;
  while(firstIndex>0 && frameMap.get(orderedMarks[firstIndex-1].frame_id)?.frame_index===expectedFrame-1){
    firstIndex--;
    expectedFrame--;
  }
  const allManualMarks=useMemo(()=>{
    const entries=book.shots.filter(s=>s.id!==draft?.id).flatMap(s=>s.ball_marks ?? []);
    return new Map([...entries,...(draft?.ball_marks ?? [])].map(m=>[m.frame_id,m]));
  },[book.shots,draft]);
  const manualFrames=useMemo(()=>new Set(allManualMarks.keys()),[allManualMarks]);
  const currentMark=orderedMarks[currentIndex] ?? (frame && allManualMarks.get(frame.frame_id));
  const currentSegment=orderedMarks.slice(firstIndex,currentIndex+1);
  const draftRally=rallies.find(r=>r.id===draft?.rally_id);
  const canMarkBall=!!frame && !!draftRally && frame.t_ms>=draftRally.start_ms && frame.t_ms<=draftRally.end_ms;
  const rallyNumber=(id:string)=>rallies.findIndex(r=>r.id===id)+1;
  function title(s:Shot) {
    const index=book.shots.filter(other=>other.rally_id===s.rally_id).findIndex(other=>other.id===s.id);
    return "回合 "+rallyNumber(s.rally_id)+" · 第 "+(index+1)+" 拍";
  }
  function focus(s:Shot){
    onSelectRally(s.rally_id);setDraft(null);setPicking(false);setSelected(s.id);setError("");setStatus("");invalidate();if(!locked)jump(s);
  }
  function mark(hitter:string|null=null) {
    if(!frame || !editable || locked || busy || draft)return;
    jump(frame);
    if(!activeRally)return;
    onSelectRally(activeRally.id);invalidate();setPicking(false);setError("");setStatus("");
    const old=book.shots.find(s=>s.frame_id===frame.frame_id && s.rally_id===activeRally.id);
    setExplicitTeam(!!old?.hitting_team && !old.hitter_confirmed);
    if(old){setSelected(old.id);if(canEditShot(old))setDraft({...old,zones:{...old.zones}});else{setDraft(null);setStatus("此帧已有其他队友的击球记录");}}
    else setDraft({...newDraft(frame,activeRally),hitter_id:hitter});
  }
  const lastMark=useRef(markRequest);
  const quickMark=useEffectEvent(()=>{
    mark(markHint?.hitter);
    requestAnimationFrame(()=>document.querySelector(".shot-editor, #shot-review .shot-owner, #shot-review .shot-guide")?.scrollIntoView({block:"start"}));
  });
  useEffect(()=>{
    if(markRequest===lastMark.current || (markHint && frame?.frame_index!==markHint.index))return;
    lastMark.current=markRequest;quickMark();
  },[markRequest,markHint,frame?.frame_index]);
  function edit(s:Shot){
    onSelectRally(s.rally_id);setSelected(s.id);if(!locked)jump(s);
    setExplicitTeam(!!s.hitting_team&&!s.hitter_confirmed);setDraft({...s,zones:{...s.zones}});
  }
  function original(s:Shot) {
    if(draft){setStatus("已保留编辑中的击球记录，请先保存或取消编辑。");return;}
    if(locked){onSelectRally(s.rally_id);setSelected(s.id);setDraft(null);setPicking(false);invalidate();jumpFreely(s);setStatus("已切换为自由回放");}
    else focus(s);
    document.getElementById("video-title")?.scrollIntoView({block:"start"});
  }
  function completeEvidence(s:Shot,missing:string[]){
    if(!results || !canEditShot(s))return;
    setRepair({source:results.source,missing});setError("");setStatus("");
    if(locked){jumpFreely(s);setStatus("已切换为自由回放");}
    edit(s);
    document.getElementById("video-title")?.scrollIntoView({block:"start"});
  }
  function closeEditor(saved?:Shot){
    setDraft(null);setPicking(false);
    if(repair){
      const source=book.shots.find(s=>s.id===repair.source.id) ?? repair.source;
      setRepair(null);onSelectRally(source.rally_id);setSelected(source.id);
      if(!locked)jump(saved?.id===source.id ? saved : source);
      setStatus(saved ? "已保存补录，沿用原检索条件" : "已返回原检索");
      requestAnimationFrame(()=>document.querySelector(".shot-results")?.scrollIntoView({block:"center"}));
    }else if(saved){
      onSelectRally(saved.rally_id);setSelected(saved.id);setStatus("已保存这一拍");
    }
  }
  function patch(changes:Partial<Draft>){setDraft(d=>d && {...d,...changes});}
  async function save() {
    if(!draft || busy)return;
    setBusy(true);setError("");
    const {id,rev,t_ms,frame_index,...fields}=draft;
    const body={base_rev:rev,op_id:newId(),rally_id:fields.rally_id,frame_id:fields.frame_id,
      hitter_id:fields.hitter_id,hitting_team:fields.hitting_team,hitter_confirmed:fields.hitter_confirmed,stroke:fields.stroke,
      landing_zone:fields.landing_zone,outcome:fields.outcome,outcome_team:fields.outcome ? (fields.outcome_team===undefined?fields.hitting_team:fields.outcome_team) : null,note:fields.note,adjustment:fields.adjustment,zones:fields.zones,
      ball_marks:(fields.ball_marks ?? []).map(({frame_id,pixel})=>({frame_id,pixel}))};
    try{
      const s=await request<Shot>(roomPath+"/shots/"+id,{method:"PUT",token,body});
      setBook(b=>({...b,shots:[...b.shots.filter(x=>x.id!==s.id),s].sort((a,z)=>a.t_ms-z.t_ms)}));
      closeEditor(s);setEpoch(n=>n+1);
    }catch(e){setError(errorText(e));if(e instanceof ApiError && e.status===409)setEpoch(n=>n+1);}
    finally{setBusy(false);}
  }
  async function side(rallyId:string,value:string) {
    setBusy(true);setError("");
    try{
      await request(roomPath+"/rallies/"+rallyId+"/side",{method:"PUT",token,
        body:{base_rev:book.sides[rallyId]?.rev ?? 0,op_id:newId(),near_team:value}});
      setEpoch(n=>n+1);setStatus("已更新本回合近端球队");
    }catch(e){setError(errorText(e));}finally{setBusy(false);}
  }
  async function exportShot(s:Shot) {
    setError("");
    try {
      const data=await request(roomPath+"/shots/"+s.id+"/export",{token});
      const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
      const a=document.createElement("a");a.href=url;a.download="courtvision-shot-"+s.frame_index+".json";a.click();
      setTimeout(()=>URL.revokeObjectURL(url),1500);
    }catch(e){setError(errorText(e));}
  }
  async function exportCard(source:Shot,other?:Shot){
    setError("");setBusy(true);
    const args=new URLSearchParams({format:"html",shot_id:source.id});
    const plan=snapshot.room.branches.find(b=>b.id===variant && b.state==="SAVED" && b.shot_ref===source.id
      && b.shot_frame_id===source.frame_id && (!b.rally_id || b.rally_id===source.rally_id));
    if(plan)args.set("branch_id",plan.id);
    if(other)args.set("compare_id",other.id);
    if(criteria.length)args.set("criteria",criteria.join(","));
    try{
      const response=await fetch("/api/v1/matches/"+encodeURIComponent(snapshot.match.id)+"/report?"+args,
        {headers:{Authorization:"Bearer "+token},cache:"no-store"});
      if(!response.ok){
        const body=await response.json().catch(()=>null);
        throw new Error(body?.message ?? "复盘卡导出失败，请重试");
      }
      const url=URL.createObjectURL(await response.blob());
      const link=document.createElement("a");link.href=url;link.download="CourtVision-搭档复盘卡-"+(source.frame_index+1)+".html";
      link.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
    }catch(e){setError(errorText(e));}finally{setBusy(false);}
  }
  const sideRally=draft?.rally_id ?? (touching.length>1 ? activeRally?.id : selectedRallyId || displayed?.rally_id || activeRally?.id);
  const media=snapshot.media;
  const myAction=displayed?.actions?.find(a=>a.actor_id===snapshot.actor_id);
  async function saveMyAction(text:string) {
    if(!displayed)return;
    setError("");
    try{
      const a=await request<ShotAction>(roomPath+"/shots/"+displayed.id+"/action",{method:"PUT",token,body:{text,base_rev:myAction?.rev ?? 0,op_id:newId()}});
      setBook(b=>({...b,shots:b.shots.map(s=>s.id===displayed.id ? {...s,actions:[...(s.actions ?? []).filter(old=>old.actor_id!==a.actor_id),a]}:s)}));
      setEpoch(n=>n+1);setStatus("已保存我的下场调整");
    }catch(e){setError(errorText(e));if(e instanceof ApiError&&e.status===409)setEpoch(n=>n+1);}
  }
  return <section id="shot-review" className="panel shot-panel" aria-labelledby="shot-heading">
    {overlay && media && createPortal(<>
      {currentMark && <svg className="shot-ball-evidence" data-source="manual" viewBox={`0 0 ${media.width_px} ${media.height_px}`} preserveAspectRatio="none" aria-label="原片人工球点">
        {currentSegment.length>1 && <polyline points={currentSegment.map(m=>m.pixel.join(",")).join(" ")} fill="none" strokeWidth="2" strokeDasharray="6 4" vectorEffect="non-scaling-stroke"/>}
        <circle cx={currentMark.pixel[0]} cy={currentMark.pixel[1]} r={media.width_px*.006} fill="none" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
      </svg>}
      {picking && draft && <><button className="shot-ball-pick" aria-label="在录像上标记可见羽毛球" onPointerDown={e=>e.stopPropagation()}
        onClick={e=>{
          if(!frame||!canMarkBall){setError("请定位到本拍所属回合内的原片帧");return;}
          const rect=e.currentTarget.getBoundingClientRect();
          const x=Math.min(media.width_px-1,Math.max(0,Math.floor((e.clientX-rect.left)/rect.width*media.width_px)));
          const y=Math.min(media.height_px-1,Math.max(0,Math.floor((e.clientY-rect.top)/rect.height*media.height_px)));
          patch({ball_marks:[...marks.filter(m=>m.frame_id!==frame.frame_id),{frame_id:frame.frame_id,pixel:[x,y]}]});setPicking(false);setStatus("球点已加入本拍，保存后生效");
        }}/><button className="shot-ball-cancel" onClick={()=>setPicking(false)}>取消点选</button></>}
    </>,overlay)}
    <div className="panel-heading"><h2 id="shot-heading">逐拍复盘</h2>
      {editable && <button className="primary" disabled={!activeRally||!frame||locked||busy||!!draft} onClick={()=>mark()}>标记当前帧为击球</button>}</div>
    <div className="shot-content">
      {touching.length>1 && !draft && <label className="shot-owner">当前帧位于重叠回合，请确认归属
        <select aria-label="当前帧所属回合" value={activeRally?.id ?? ""} onChange={e=>onSelectRally(e.target.value)}>
          <option value="" disabled>选择回合后标拍</option>
          {touching.map(r=><option key={r.id} value={r.id}>回合 {rallyNumber(r.id)} · {timecode(r.start_ms)} – {timecode(r.end_ms)}</option>)}
        </select>
      </label>}
      {media && <BallTrack clean={snapshot.provenance?.clean_analysis} key={media.id} path={roomPath+"/ball-track"} token={token} role={snapshot.role} locked={locked}
        playing={playing} shotPicking={picking} frame={frame} frames={frames} media={media} rallies={rallies} overlay={overlay}
        manualFrames={manualFrames} jump={jump} revision={snapshot.ball_track_revision ?? 0}/>}
      {!touching.length && <p className="muted shot-guide">当前帧未归入回合。<a href="#rally-tools">设置回合范围</a>后可标拍。</p>}
      {error&&<p className="error" role="alert">{error}</p>}{status&&<p role="status">{status}</p>}
      {book.shots.length>0 && <nav className="shot-list" aria-label="逐拍时间线">{book.shots.map(s=><button key={s.id} disabled={!!draft} aria-pressed={!draft && displayed?.id===s.id} onClick={()=>focus(s)}>
        {title(s)} · {timecode(s.t_ms)} <span>{s.hitter_confirmed?"已确认":"待确认"}</span></button>)}</nav>}
      {!book.shots.length && !draft && <p className="muted">回放到击球瞬间，标记当前帧即可开始。</p>}
      {sideRally && <label className="shot-side">回合 {rallyNumber(sideRally)} 近端球队<select aria-label="本回合近端球队" disabled={!editable||busy} value={book.sides[sideRally]?.near_team ?? "A"} onChange={e=>void side(sideRally,e.target.value)}><option value="A">A 队</option><option value="B">B 队</option></select></label>}
      {draft && <form className="form-stack shot-editor" onSubmit={e=>{e.preventDefault();void save();}}>
        <div className="actions"><h3>标注击球 · 回合 {rallyNumber(draft.rally_id)} · {timecode(draft.t_ms)} · 帧 {draft.frame_index+1}</h3>
          {!draft.rev && <button className="primary" disabled={busy}>快速保存拍点</button>}
          <button type="button" disabled={!frame||!canMarkBall||locked||frame.frame_id===draft.frame_id}
            onClick={()=>{if(frame){jump(frame);patch({frame_id:frame.frame_id,frame_index:frame.frame_index,t_ms:frame.t_ms});}}}>取当前帧为击球时刻</button></div>
        {repair ? <p role="status">待补录 · {repair.missing.join("、")}。已保留 {results?.matches.length ?? 0} 条对照。保存后返回{title(repair.source)}，按原条件重查。</p>
          : !draft.rev && <p className="muted">可以先保存击球时刻，再从逐拍时间线补充击球者与站位。</p>}
        <div className="field-pair"><label>击球方<select value={draft.hitting_team ?? ""} onChange={e=>{setExplicitTeam(!!e.target.value);patch({hitting_team:e.target.value||null,hitter_id:null,hitter_confirmed:false});}}><option value="">待确认</option><option value="A">A 队</option><option value="B">B 队</option></select></label>
          <label>击球球员<select value={draft.hitter_id ?? ""} onChange={e=>patch({hitter_id:e.target.value||null,hitting_team:explicitTeam?draft.hitting_team:null,hitter_confirmed:false})}><option value="">待确认</option>{players.filter(p=>!explicitTeam||p.team===draft.hitting_team).map(p=><option value={p.id} key={p.id}>{p.name}</option>)}</select></label></div>
        <label className="shot-check"><input type="checkbox" disabled={!draft.hitter_id} checked={draft.hitter_confirmed}
          onChange={e=>patch({hitter_confirmed:e.target.checked,hitting_team:e.target.checked?players.find(p=>p.id===draft.hitter_id)?.team ?? null : explicitTeam?draft.hitting_team:null})}/>已确认击球者</label>
        <div className="field-pair"><label>球路<input value={draft.stroke ?? ""} maxLength={80} placeholder="例如 平抽、吊球" onChange={e=>patch({stroke:e.target.value||null})}/></label>
          <label>落点区域<select value={draft.landing_zone ?? ""} onChange={e=>patch({landing_zone:e.target.value||null})}><option value="">未知</option><ZoneOptions/></select></label></div>
        <fieldset><legend>原片羽毛球观测</legend>
          <button type="button" disabled={!canMarkBall||locked} onClick={()=>{if(frame)jump(frame);setPicking(true);document.getElementById("video-title")?.scrollIntoView({block:"start"});}}>点选当前帧羽毛球</button>
          <p className="muted">在暂停画面点选看得清的球。每帧保留一个像素点，连续标注的相邻帧才显示连线。</p>
          {orderedMarks.map(m=>{const f=frameMap.get(m.frame_id);return f&&<div className="actions" key={m.frame_id}><button type="button" disabled={locked} onClick={()=>jump(f)}>球点 · {timecode(f.t_ms)}</button>
            <span>{m.pixel.join(", ")} px</span><button type="button" onClick={()=>patch({ball_marks:marks.filter(k=>k.frame_id!==m.frame_id)})}>移除此球点</button></div>;})}
        </fieldset>
        <details open={repair ? true : undefined}><summary>人工标注四人分区</summary><p className="muted">每名球员按自己底线面向球网判断左右；落点按接球方方向。</p>
          <div className="field-pair">{players.map(p=><label key={p.id}>{p.name}站位<select value={draft.zones[p.id] ?? ""} onChange={e=>{const z={...draft.zones};if(e.target.value)z[p.id]=e.target.value;else delete z[p.id];patch({zones:z});}}><option value="">采用已有观测</option><ZoneOptions/></select></label>)}</div></details>
        <div className="field-pair"><label>本拍结果<select value={draft.outcome ?? ""} onChange={e=>patch({outcome:e.target.value||null})}><option value="">未记录</option>{Object.entries(outcomes).map(([v,k])=><option key={v} value={v}>{k}</option>)}</select></label>
        <label>结果所属队<select value={(draft.outcome_team===undefined?draft.hitting_team:draft.outcome_team) ?? ""} disabled={!draft.outcome} onChange={e=>patch({outcome_team:e.target.value||null})}><option value="">未知</option><option value="A">A 队</option><option value="B">B 队</option></select></label></div>
        <label>复盘备注<textarea maxLength={2000} value={draft.note} onChange={e=>patch({note:e.target.value})}/></label>
        <label>下次调整<textarea maxLength={2000} value={draft.adjustment} onChange={e=>patch({adjustment:e.target.value})}/></label>
        <div className="actions"><button className="primary" disabled={busy}>{repair ? "保存并按原条件重查" : "保存这一拍"}</button><button type="button" disabled={busy} onClick={()=>closeEditor()}>取消编辑本拍</button></div>
      </form>}
      {displayed && !draft && <><div className="shot-analysis"><div className="form-stack">
        <h3>{title(displayed)} · {timecode(displayed.t_ms)}</h3>
        <p>{players.find(p=>p.id===displayed.hitter_id)?.name ?? "击球者未知"} · {displayed.hitter_confirmed?"已确认":"待确认"} · {displayed.stroke || "球路未知"} · 落点{zoneName(displayed.landing_zone)}</p>
        <p>本拍结果 · {outcomeText(displayed)}</p>
        <div className="actions" aria-label="已标注球点">{orderedMarks.length ? orderedMarks.map(m=>{const f=frameMap.get(m.frame_id);return f&&<button key={m.frame_id} disabled={locked} onClick={()=>{jump(f);document.getElementById("video-title")?.scrollIntoView({block:"start"});}}>查看人工球点 · {timecode(f.t_ms)}</button>;}) : <small className="muted">暂无已确认的原片球点。</small>}</div>
        {displayed.note && <p>复盘备注 · {displayed.note}</p>}
        <small className="muted">原片帧 {displayed.frame_index+1} · PTS {displayed.pts} × {displayed.time_base_num}/{displayed.time_base_den}</small>
        <div className="actions"><button title={locked?"切换为自由回放并定位原帧":undefined} onClick={()=>original(displayed)}>回到这一拍</button>{canEditShot(displayed)&&<button onClick={()=>edit(displayed)}>编辑这一拍</button>}<button onClick={()=>void exportShot(displayed)}>导出本拍记录</button></div>
        {editable&&<MyAdjustment key={displayed.id+"-"+(myAction?.rev ?? 0)} action={myAction} save={saveMyAction}/>}
        <fieldset><legend>相似片段条件</legend>{Object.entries(criteriaLabels).map(([code,label])=><label className="shot-check" key={code}><input type="checkbox" checked={criteria.includes(code)} onChange={e=>{invalidate();setCriteria(c=>e.target.checked?[...c,code]:c.filter(x=>x!==code));}}/>{label}</label>)}</fieldset>
        <button className="primary" disabled={busy||searching||!criteria.length} onClick={()=>{setError("");setQuery({id:displayed.id});}}>检索相似片段</button>
        {!compare && <button disabled={busy} onClick={()=>void exportCard(displayed)}>导出搭档复盘卡</button>}
      </div><ShotCourt key={displayed.id} variant={variant} setVariant={setVariant} snapshot={snapshot} token={token} shot={displayed} players={players} branches={snapshot.room.branches} matchId={snapshot.match.id} canEdit={editable} save={saveBranch}/></div>
      {results&&<section className="shot-results" aria-label="相似片段结果" aria-busy={searching}><h3>其他回合的相似拍 · {results.matches.length}</h3>
        {searching && <p role="status">正在更新，以下为上次检索结果。</p>}
        {results.source_missing?.length>0&&<div className="actions"><p>当前拍缺少证据 · {results.source_missing.map(reason).join("、")}</p>
          {canEditShot(results.source) ? <button disabled={busy||searching} onClick={()=>completeEvidence(results.source,results.source_missing)}>补录当前拍 · 回到原帧</button>
            : <button onClick={()=>original(results.source)}>查看当前拍原帧</button>}
        </div>}
        {!results.matches.length&&<p>没有符合所选条件的相似片段。</p>}
        {results.matches.map(({shot:s,reasons,values})=><article key={s.id}><div><strong>{title(s)} · {timecode(s.t_ms)} · {outcomeText(s)}</strong><p>{reasons.map(reason).join("；")}</p>
          {values&&<p>{[values.team&&values.team+" 队",values.hitter_depth&&"击球者"+(depthLabels[values.hitter_depth as keyof typeof depthLabels] ?? values.hitter_depth),
            values.pair_zones&&"两人 "+values.pair_zones.map(zoneName).join(" / ")].filter(Boolean).join(" · ")}</p>}</div><button onClick={()=>{pause();setLeftId("");setCompareId(s.id);}}>并排回看</button></article>)}
        {!!results.insufficient?.length&&<details><summary>证据不足 · {results.insufficient.length} 拍</summary>
          {results.insufficient.map(({shot:s,missing})=><div className="actions" key={s.id}><p>{title(s)} · {timecode(s.t_ms)} · {missing.map(reason).join("、")}</p>
            {canEditShot(s) ? <button disabled={busy||searching} onClick={()=>completeEvidence(s,missing)}>补录{title(s)} · 回到原帧</button>
              : <button onClick={()=>original(s)}>查看{title(s)}原帧</button>}
          </div>)}</details>}
      </section>}
      {compare&&comparisonLeft&&frames.length>0&&<>
        {!!leftOptions.length&&<label>左侧对照片段<select value={comparisonLeft.id} onChange={e=>setLeftId(e.target.value)}>
          {[displayed,...leftOptions].map(s=><option key={s.id} value={s.id}>{title(s)} · {outcomeText(s)}</option>)}</select></label>}
        <ShotCompare key={comparisonLeft.id+compare.id} source={comparisonLeft} target={compare} stream={stream} offset={offset} firstFrame={frames[0]} rallies={rallies} jump={original}/>
        <div className="actions"><button disabled={busy||searching} onClick={()=>void exportCard(comparisonLeft,compare)}>导出搭档复盘卡</button>
          <small>按当前左右两拍导出，含双方已保存的行动。</small></div></>}
      </>}
      {book.shots.some(s=>s.adjustment || s.actions?.length)&&<section className="shot-actions"><h3>下场行动</h3>
        {book.shots.flatMap(s=>[
          ...(s.adjustment?[{id:s.id,text:s.adjustment,owner:"标拍结论"}]:[]),
          ...(s.actions ?? []).map(a=>({id:a.id,text:a.text,owner:a.actor_id===snapshot.actor_id?"我的调整":"队友调整 · "+a.actor_id.slice(0,6)})),
        ].map(a=><div key={a.id}><span><small>{a.owner}</small> {a.text}</span><button title={locked?"切换为自由回放并定位原帧":undefined} onClick={()=>original(s)}>回跳原片 · {title(s)} · {timecode(s.t_ms)}</button></div>))}</section>}
    </div></section>;
}
