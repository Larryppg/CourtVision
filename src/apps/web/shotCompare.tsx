import { useEffect, useRef, useState } from "react";
import { frameTime, timecode, type Frame, type Rally } from "./api";
import { outcomeText, type Shot } from "./shotTypes";

export function ShotCompare({source,target,stream,offset,firstFrame,rallies,jump}:{source:Shot;target:Shot;stream:string;offset:number;firstFrame:Frame;rallies:Rally[];jump:(s:Shot)=>void}) {
  const refs=useRef<(HTMLVideoElement|null)[]>([]);
  const [playing,setPlaying]=useState(false);
  const [error,setError]=useState("");
  const started=useRef(false);
  const shots=[source,target];
  const rallyFor=(s:Shot)=>rallies.find(r=>r.id===s.rally_id);
  const before=Math.min(1500,...shots.map(s=>Math.max(0,s.t_ms-(rallyFor(s)?.start_ms ?? s.t_ms))));
  const after=Math.min(2000,...shots.map(s=>Math.max(0,(rallyFor(s)?.end_ms ?? s.t_ms)-s.t_ms)));
  const at=(s:Shot)=>frameTime(s,firstFrame)+offset;
  function reset(i:number,leadIn:boolean) {
    const p=refs.current[i];if(p && p.readyState>=1)p.currentTime=Math.max(0,at(shots[i])+(leadIn?-before/1000:.0005));
  }
  function pause(){refs.current.forEach(p=>p?.pause());setPlaying(false);}
  async function play(){
    if(playing){pause();return;}
    try{
      if(!started.current)refs.current.forEach((_,i)=>reset(i,true));
      await Promise.all(refs.current.map(p=>p?.play()));
      started.current=true;setPlaying(true);setError("");
    }catch{pause();setError("片段无法播放，请重新打开对照。");}
  }
  useEffect(()=>{
    if(!playing)return;
    let id=0;
    const tick=()=>{
      const [a,b]=refs.current;if(!a||!b)return;
      const delta=a.currentTime-at(source);
      if(delta>=after/1000 || a.ended || b.ended){started.current=false;pause();return;}
      if(Math.abs(b.currentTime-at(target)-delta)>.12)b.currentTime=at(target)+delta;
      id=requestAnimationFrame(tick);
    };
    id=requestAnimationFrame(tick);
    return ()=>cancelAnimationFrame(id);
  },[playing,source,target,after,offset]);
  return <section className="shot-compare"><h3>并排回看</h3><div className="shot-compare-grid">
    {shots.map((s,i)=><div key={s.id}><strong>{i===0?"当前拍":"相似拍"} · {outcomeText(s)}</strong>
      <video aria-label={i===0?"当前拍原片":"相似拍原片"} ref={el=>{refs.current[i]=el;}} src={stream} playsInline muted preload="auto" onLoadedMetadata={()=>reset(i,false)} onError={()=>setError("无法读取对照片段")}/>
      <button onClick={()=>{pause();jump(s);}}>{i===0?"定位当前拍原片":"定位相似拍原片"} · {timecode(s.t_ms)}</button></div>)}
    </div><div className="actions"><button onClick={()=>void play()} disabled={!stream||before+after<=0}>{playing?"暂停对照":"播放对照"}</button>
      <span className="muted">以各自击球帧对齐，前 {(before/1000).toFixed(1)} 秒、后 {(after/1000).toFixed(1)} 秒</span></div>
    {error&&<p role="alert">{error}</p>}</section>;
}
