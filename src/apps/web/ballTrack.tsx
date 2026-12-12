import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError, request, type Frame, type Media, type Point, type Rally, type Role } from "./api";

interface Row {
  frame_id: string; frame_index: number; pts: number; pixel: Point | null; raw_pixel: Point | null;
  source_index:number;source_pts:number;
  score: number | null; state: "observed" | "missing" | "invisible" | "filtered"; source: "model" | "manual"; correction_rev: number;
  raw_state:"observed"|"missing"|"invisible";filter_reason?:string;filter_kind?:string;short_run?:boolean;
}
interface BallData {
  enabled: boolean;
  example_available?:boolean;
  track: null | {id:string;rev:number;local?:boolean;source_sha256:string;source_time_base_num:number;source_time_base_den:number;
    model:{name:string;revision:string;weight_name:string;weight_sha256:string;pipeline:string};rows:Row[]};
}
interface Props {
  clean?:boolean;
  path:string;token:string;role:Role;locked:boolean;playing:boolean;shotPicking:boolean;revision:number;
  frame?:Frame;frames:Frame[];media:Media;rallies:Rally[];overlay:HTMLDivElement|null;manualFrames:Set<string>;
  jump:(f:Frame)=>void;
}

function latest(previous:BallData|null, next:BallData) {
  return previous?.track && next.track && previous.track.rev>next.track.rev ? previous : next;
}
function pixelLabel(point:Point) {
  return point.map(v=>Math.round(v*10)/10).join(", ")+" px";
}

export function BallTrack({clean,path,token,role,locked,playing,shotPicking,revision,frame,frames,media,rallies,overlay,manualFrames,jump}:Props) {
  const [data,setData]=useState<BallData|null>(null);
  const [file,setFile]=useState<File|null>(null);
  const [show,setShow]=useState(true);
  const [showRaw,setShowRaw]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [epoch,refresh]=useState(0);
  const [pick,setPick]=useState("");
  const track=data?.track;
  useEffect(()=>{
    const ctl=new AbortController();
    request<BallData>(path,{token,signal:ctl.signal}).then(d=>{if(!ctl.signal.aborted)setData(old=>latest(old,d));})
      .catch(e=>{if(!ctl.signal.aborted)setError(e.message);});
    return ()=>ctl.abort();
  },[path,token,epoch,revision]);
  const byIndex=useMemo(()=>new Map(track?.rows.map(r=>[r.frame_index,r])),[track]);
  const rallyIds=useMemo(()=>{
    const ordered=rallies.slice().sort((a,b)=>a.start_ms-b.start_ms);
    let index=0;
    return frames.map(f=>{
      while(index<ordered.length && ordered[index].end_ms<f.t_ms)index++;
      const rally=ordered[index];
      if(!rally || rally.start_ms>f.t_ms)return undefined;
      if(ordered[index+1]?.start_ms<=f.t_ms)return null;
      return rally.id;
    });
  },[frames,rallies]);
  const row=frame && byIndex.get(frame.frame_index);
  const manual=!!frame && manualFrames.has(frame.frame_id);
  const visible=!!row?.pixel && row.state==="observed" && !manual;
  const jumpHint=!manual && row?.filter_kind==="jump" && row.state==="filtered";
  const tail:Point[]=[];
  if(show && visible && row && !row.short_run && frame){
    for(let i=frame.frame_index;i>=Math.max(0,frame.frame_index-9);i--){
      const r=byIndex.get(i);
      if(i<frame.frame_index && (rallyIds[i]===null || frames[i+1].pts<=frames[i].pts ||
        frames[i+1].time_base_den!==frames[i].time_base_den || frames[i+1].time_base_num!==frames[i].time_base_num ||
        (frames[i+1].pts-frames[i].pts)*frames[i].time_base_num*10>frames[i].time_base_den))break;
      if(!r?.pixel || r.short_run || r.state!=="observed" || r.source!==row.source || manualFrames.has(r.frame_id) || rallyIds[i]!==rallyIds[frame.frame_index])break;
      const newer=tail[0];
      if(track?.local && row.source==="model" && newer &&
        Math.hypot(newer[0]-r.pixel[0],newer[1]-r.pixel[1])>.12*Math.hypot(media.width_px,media.height_px))break;
      tail.unshift(r.pixel);
    }
  }
  const starts=useMemo(()=>frames.filter(f=>{
    const i=f.frame_index,r=byIndex.get(i),prev=byIndex.get(i-1);
    return r?.state==="observed" && r.pixel && (!prev?.pixel || prev.state!=="observed" || rallyIds[i]!==rallyIds[i-1]);
  }),[frames,byIndex,rallyIds]);
  const canCorrect=!!row && !!overlay && role!=="viewer" && !locked && !playing && !busy && show && !manual && !shotPicking;
  useEffect(()=>{setPick("");},[frame?.frame_id,locked,playing,show,shotPicking,track?.id]);
  async function write(mode:"import"|"example"|"point"|"invisible"|"restore",pixel:Point|null=null) {
    if(busy || locked || (mode==="example" ? role!=="host" : mode==="import" ? !file || role!=="host" : !canCorrect))return;
    setBusy(true);setError("");setPick("");
    try{
      let updated:BallData;
      if(mode==="import"){
        if(file!.size>=32*1024*1024)throw new Error("球路 JSON 超过 32 MiB 上传上限");
        const bundle=JSON.parse(await file!.text());
        updated=await request<BallData>(path,{token,method:"POST",body:{bundle,base_rev:track?.rev ?? 0}});
        setShow(true);
      }else if(mode==="example"){
        updated=await request<BallData>(path+"/example",{token,method:"POST",body:{base_rev:track?.rev ?? 0}});
        setShow(true);
      }else{
        updated=await request<BallData>(path+"/frames/"+row!.frame_index,{token,method:"PUT",
          body:{track_id:track!.id,base_rev:row!.correction_rev,mode,pixel}});
      }
      setData(old=>latest(old,updated));
    }catch(e){
      setError(e instanceof Error?e.message:"球轨迹请求失败");
      if(e instanceof ApiError && e.status===409)refresh(n=>n+1);
    }finally{setBusy(false);}
  }
  if(!data?.enabled && !error)return null;
  const stateName=manual?"逐拍人工球点优先":!row?"当前帧无球轨迹数据":row.state==="invisible"
    ? row.source==="manual"?"人工标记不可见":"模型未检出":row.state==="filtered"?(jumpHint?"橙圈待复核 · 已筛除连线 · ":"已筛除 · ")+row.filter_reason
    :row.state==="missing"?(track?.local?"未计算 · 可在本地球检测面板续算":"离线结果缺帧"):row.source==="manual"?"人工更正":"模型候选";
  return <section aria-label="羽毛球轨迹辅助" className="form-stack">
    <h3>羽毛球轨迹辅助</h3>
    {error && <p role="alert" className="error">{error} <button onClick={()=>{setError("");refresh(n=>n+1);}}>重新读取球轨迹</button></p>}
    {data?.enabled && <>
      {clean && !track && <p className="muted">当前没有二维球点，可直接手工标拍。</p>}
      {role==="host" && data.example_available && !track && <button disabled={busy||locked} onClick={()=>void write("example")}>载入 Rally 10 离线球路</button>}
      {!clean && role==="host" && <div className="actions"><label>本地球轨迹 JSON<input type="file" accept=".json,application/json" onChange={e=>setFile(e.target.files?.[0] ?? null)} /></label>
        <button disabled={!file||busy||locked} onClick={()=>void write("import")}>导入球轨迹</button></div>}
      {track && <>
        <div className="actions"><span>{track.model.name} · {track.model.weight_name}</span>
          {track.local && show && <button aria-pressed={showRaw} onClick={()=>setShowRaw(v=>!v)}>{showRaw?"关闭原始球点对照":"对照原始球点"}</button>}
          <button onClick={()=>setShow(!show)}>{show?"仅看人工球点":"显示辅助球轨迹"}</button></div>
        <details><summary>球路来源与版本</summary><p>{track.model.pipeline}</p>
          {row && <p>原片第 {row.source_index+1} 帧 · PTS {row.source_pts} × {track.source_time_base_num}/{track.source_time_base_den}</p>}
          <small>源码 {track.model.revision} · 权重 SHA-256 {track.model.weight_sha256} · 原片 SHA-256 {track.source_sha256}</small>
        </details>
        {show && <>
          <p data-testid="ball-track-current" data-frame-index={frame?.frame_index} data-source={manual?"shot":row?.source} data-state={manual?"observed":row?.state}>
            {stateName}{!manual && row?.pixel && " · "+pixelLabel(row.pixel)}
            {!manual && row?.short_run && " · 连续证据不足 5 帧，可能含背景亮点，暂不连线"}
            {row?.score!=null && " · 模型分数 "+row.score.toFixed(3)}
            {row && (showRaw || manual || row.source==="manual" || row.state==="filtered") && (row.raw_pixel ? " · 原始候选 "+pixelLabel(row.raw_pixel) : row.raw_state==="missing"?" · 原始帧未计算":" · 原始帧无可见候选")}
          </p>
          {manual && role!=="viewer" && <small>如需更改这个人工球点，打开所属拍的「编辑这一拍」。</small>}
          <div className="actions">
            <button disabled={!starts.length || locked} onClick={()=>{const f=starts.find(f=>f.frame_index>(frame?.frame_index ?? -1)) ?? starts[0];jump(f);}}>跳到可见段</button>
            {role!=="viewer" && <><button disabled={!canCorrect} onClick={()=>{setPick(frame!.frame_id);document.getElementById("video-title")?.scrollIntoView({block:"start"});}}>更正当前帧球点</button>
            <button disabled={!canCorrect || (row?.source==="manual" && row.state==="invisible")} onClick={()=>void write("invisible")}>标记当前帧不可见</button>
            <button disabled={!canCorrect || row?.source!=="manual"} onClick={()=>void write("restore")}>还原当前帧模型结果</button></>}
          </div>
          {overlay && createPortal(<>
            {jumpHint && row?.raw_pixel && <svg className="shot-ball-evidence" data-testid="ball-review-hint"
              aria-label="短跳待复核，不参加连线" viewBox={`0 0 ${media.width_px} ${media.height_px}`} preserveAspectRatio="none">
              <circle cx={row.raw_pixel[0]} cy={row.raw_pixel[1]} r={Math.hypot(media.width_px,media.height_px)*.008}
                fill="none" style={{stroke:"#ffad42"}} strokeWidth="2" vectorEffect="non-scaling-stroke"/>
            </svg>}
            {showRaw && row?.raw_pixel && <svg className="shot-ball-evidence" data-testid="ball-original" data-frame-index={row.frame_index}
              aria-label="原始模型候选，仅供对照" viewBox={`0 0 ${media.width_px} ${media.height_px}`} preserveAspectRatio="none">
              <circle cx={row.raw_pixel[0]} cy={row.raw_pixel[1]} r={Math.hypot(media.width_px,media.height_px)*.012}
                fill="none" style={{stroke:"#fc8cbb"}} strokeWidth="2" strokeDasharray="4 3" vectorEffect="non-scaling-stroke"/>
            </svg>}
            {visible && row?.pixel && <svg className="shot-ball-evidence" data-testid="ball-track-overlay" data-frame-index={row.frame_index} data-source={row.source}
              aria-label={stateName} viewBox={`0 0 ${media.width_px} ${media.height_px}`} preserveAspectRatio="none">
              {tail.length>1 && <polyline fill="none" strokeWidth="2" vectorEffect="non-scaling-stroke" points={tail.map(p=>p.join(",")).join(" ")}/>}
              <circle cx={row.pixel[0]} cy={row.pixel[1]} r={media.width_px*.005} fill="none" strokeWidth="2"
                style={row.short_run?{stroke:"#ffc867",strokeDasharray:"3 2"}:undefined} vectorEffect="non-scaling-stroke"/>
            </svg>}
            {canCorrect && pick && pick===frame?.frame_id && <><button className="shot-ball-pick" aria-label="在录像上更正球点" onPointerDown={e=>e.stopPropagation()} onClick={e=>{
              const rect=e.currentTarget.getBoundingClientRect();
              const x=Math.max(0,Math.min(media.width_px-1,Math.floor((e.clientX-rect.left)*media.width_px/rect.width)));
              const y=Math.max(0,Math.min(media.height_px-1,Math.floor((e.clientY-rect.top)*media.height_px/rect.height)));
              void write("point",[x,y]);
            }}/><button className="shot-ball-cancel" onClick={()=>setPick("")}>取消更正球点</button></>}
          </>,overlay)}
        </>}
        {!show && !manual && visible && row?.source==="manual" && row.pixel && overlay && createPortal(
          <svg className="shot-ball-evidence" data-source="manual" aria-label="人工更正球点" viewBox={`0 0 ${media.width_px} ${media.height_px}`} preserveAspectRatio="none">
            <circle cx={row.pixel[0]} cy={row.pixel[1]} r={media.width_px*.005} fill="none" strokeWidth="2" vectorEffect="non-scaling-stroke"/>
          </svg>,overlay)}
      </>}
    </>}
  </section>;
}
