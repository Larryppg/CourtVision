import { useEffect, useId, useState, type MouseEvent } from "react";
import { createPortal } from "react-dom";
import { ApiError, request, timecode, type Frame, type Point, type Snapshot } from "./api";
import "./courtLines.css";

interface Props {
  roomPath: string;
  token: string;
  snapshot: Snapshot;
  frame?: Frame;
  overlay: HTMLDivElement | null;
  planMount: HTMLDivElement | null;
  locked: boolean;
  playing: boolean;
  showVideo: () => void;
  jump: (f: { t_ms: number; frame_index: number }) => void;
}
type Pair = { court: Point; pixel: Point };
type Segment = [Point, Point];
interface Range {
  reference_frame?: number; frame_index: number; end_index: number; pts: number; t_ms: number;
  status: "candidate" | "manual" | "unavailable"; reason: string;
  H: number[][] | null; coverage: Point[];
  visible_lines: Segment[]; inferred_lines: Segment[];
  raw_lines?: Segment[]; registered?:boolean;
}
const jobLabel = { QUEUED: "排队中", RUNNING: "正在分析", SUCCEEDED: "分析完成", CANCELED: "已取消", FAILED: "分析失败" };
interface Result {
  enabled: boolean; ready: boolean; ranges: Range[]; rev: number;
  job: null | { id: string; status: keyof typeof jobLabel; done: number; total: number;
    elapsed_ms: number; error: string | null };
}

const edges = [
  ["左双打边线", 0], ["右双打边线", 1], ["左单打边线", .46 / 6.1],
  ["右单打边线", 5.64 / 6.1], ["中线", .5],
] as const;
const rows = [
  ["近端底线", 0], ["远端底线", 1], ["近端前发球线", 4.72 / 13.4],
  ["远端前发球线", 8.68 / 13.4], ["近端双打后发球线", .76 / 13.4],
  ["远端双打后发球线", 12.64 / 13.4],
] as const;
const anchors = [edges.slice(0, 2), edges.slice(2)].flatMap(group =>
  rows.flatMap(([name, y]) => group.map(([edge, x]) => ({ name: name + " · " + edge, court: [x, y] as Point }))));

function covers(range: Range, frame: Frame) {
  if (frame.frame_index < range.frame_index || frame.frame_index > range.end_index || frame.pts < range.pts) return false;
  if (frame.frame_index === range.frame_index) return frame.pts === range.pts;
  // Both timestamps are rounded from source PTS. Their difference can vary by 1 ms.
  const elapsed = (frame.pts - range.pts) * frame.time_base_num * 1000 / frame.time_base_den;
  return Math.abs(elapsed - (frame.t_ms - range.t_ms)) <= 1.001;
}

function Coverage({ polygon }: { polygon: Point[] }) {
  const pattern = useId();
  const area = polygon.map(([x, y]) => x * 100 + "," + (1 - y) * 100).join(" ");
  return <svg className="court-lines-plan" viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="斜纹为画外球场">
    <defs><pattern id={pattern} patternUnits="userSpaceOnUse" width="7" height="4">
      <path d="M0 4L7 0" stroke="#ffe395" strokeWidth=".6" opacity=".65" />
    </pattern></defs>
    <path fill={"url(#" + pattern + ")"} fillRule="evenodd" d={"M0 0H100V100H0Z M" + area + "Z"} />
    <polygon points={area} fill="#49deff" fillOpacity=".09" stroke="#69e7fc" vectorEffect="non-scaling-stroke" />
  </svg>;
}

function Lines({ range, width, height, frame }: { range: Range; width: number; height: number; frame: Frame }) {
  const path = (segments: Segment[]) => segments.map(([a, b]) => "M" + a.join(" ") + "L" + b.join(" ")).join("");
  return <svg className="court-lines-video" data-frame={frame.frame_index} data-pts={frame.pts} data-source={range.status}
    viewBox={"0 0 " + width + " " + height} preserveAspectRatio="none"
    aria-label="场线示意，实线为参考帧线索，虚线为模板推算">
    <path d={path(range.inferred_lines)} vectorEffect="non-scaling-stroke" stroke="#ffce58" strokeDasharray="6 5" />
    <path d={path(range.visible_lines)} vectorEffect="non-scaling-stroke" stroke="#54eeff" />
  </svg>;
}

export function CourtLines(props: Props) {
  const media = props.snapshot.media;
  if (!media) return null;
  return <CourtPanel key={props.roomPath + media.id} {...props} width={media.width_px} height={media.height_px}
    duration={media.duration_ms} />;
}

function CourtPanel({ roomPath, token, snapshot, frame, overlay, planMount, locked, playing, jump, showVideo, width, height, duration }:
  Props & { width: number; height: number; duration: number }) {
  const path = roomPath + "/analysis/court";
  const [data, setData] = useState<Result | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [show, setShow] = useState(true);
  const [start, setStart] = useState("0");
  const [end, setEnd] = useState(String(Math.min(10000, duration)));
  const [draft, setDraft] = useState<{ frame: Frame; picks: { anchor: number; pixel: Point }[] } | null>(null);
  const [anchor, setAnchor] = useState(0);
  const host = snapshot.role === "host";
  const job = data?.job;
  const active = job?.status === "RUNNING" || job?.status === "QUEUED";
  const range = frame && data?.ranges.find(item => covers(item, frame));
  const first = data?.ranges.find(item => item.H && item.status !== "unavailable");
  const valid = start !== "" && end !== "" && Number.isInteger(+start) && Number.isInteger(+end)
    && +start >= 0 && +end <= duration && +start < +end && +end - +start <= 60000;
  const canPick = host && data?.ready && !locked && !playing && !active && !!frame && !!overlay;
  const picking = canPick && draft && draft.frame.frame_id === frame?.frame_id;
  const visible = !draft && show && range?.H && range.status !== "unavailable";
  const [showEvidence,setShowEvidence]=useState(false);
  const hints=data?.ranges.filter(r=>!r.H && r.raw_lines?.length && r.reference_frame===r.frame_index) ?? [];
  const currentHint=showEvidence && !draft && !visible && range && hints.includes(range) && range.reference_frame===frame?.frame_index;
  const covered=data?.ranges.reduce((n,r)=>n+(r.H?r.end_index-r.frame_index+1:0),0) ?? 0;

  useEffect(() => {
    if (busy) return;
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: number | undefined;
    async function read() {
      try {
        const response = await request<Result>(path, { token, signal });
        if (signal.aborted) return;
        setData(response.enabled ? response : null);
        if (response.job && ["RUNNING", "QUEUED"].includes(response.job.status)) {
          timer = window.setTimeout(read, 950);
        }
      } catch (e) {
        if (signal.aborted) return;
        setData(null);
        if (!(e instanceof ApiError && e.status === 404)) setError(e instanceof Error ? e.message : "无法读取场线分析");
      }
    }
    void read();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, token, refresh, busy, snapshot.line_revision]);

  useEffect(() => {
    if (!draft) return;
    if (playing || locked || !host || active || (frame && draft.frame.frame_id !== frame.frame_id)) {
      setDraft(null);
      return;
    }
    const close = (event: KeyboardEvent) => { if (event.key === "Escape") setDraft(null); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [draft, frame, host, locked, playing, active]);

  async function submit(cancel = false) {
    if (!data || busy || !host || (!cancel && (!valid || active))) return;
    const points: Pair[] | undefined = draft?.picks.map(p => ({ pixel: p.pixel, court: anchors[p.anchor].court }));
    if (!cancel && draft && (!picking || points?.length !== 4)) return;
    const body = cancel ? { id: job?.id } : {
      start_ms: +start, end_ms: +end, rev: data.rev,
      correction: draft && points ? { frame_id: draft.frame.frame_id, points } : undefined,
    };
    setBusy(true);
    setError("");
    try {
      await request(path + (cancel ? "/cancel" : ""), { method: "POST", token, body });
      setDraft(null);
      if (!cancel) setShow(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "场线请求失败，请刷新后重试");
    } finally {
      setBusy(false);
      setRefresh(n => n + 1);
    }
  }

  function startAt(f: Frame) {
    setStart(String(f.t_ms));
    if (+end <= f.t_ms || +end - f.t_ms > 60000) setEnd(String(Math.min(duration, f.t_ms + 10000)));
  }
  function pick(event: MouseEvent<HTMLDivElement>) {
    event.stopPropagation();
    if (!picking || !draft || busy || draft.picks.length >= 4 || event.button !== 0) return;
    const box = event.currentTarget.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const pixel: Point = [Math.min(width - 1, (event.clientX - box.left) * width / box.width),
      Math.min(height - 1, (event.clientY - box.top) * height / box.height)];
    if (pixel.some(n => n < 0) || draft.picks.some(p => p.anchor === anchor)) return;
    const picks = [...draft.picks, { anchor, pixel }];
    setDraft({ ...draft, picks });
    setAnchor(anchors.findIndex((_, i) => !picks.some(p => p.anchor === i)));
  }

  if (!data?.enabled && !error) return null;
  return <section className="panel detail court-lines" id="line-tools" aria-label="场线补齐">
    <div className="actions">
      <h2>场线补齐</h2>
      <button disabled={busy} onClick={() => { setError(""); setRefresh(n => n + 1); }}>刷新场线</button>
    </div>
    {error && <p role="alert" className="error">{error}</p>}
    {data?.enabled && <>
      {!data.ready && <p className="muted">本机场线分析未就绪，仍可用原片复盘。</p>}
      {!!data.ranges.length && <>
        <div className="actions">
          {first && <button disabled={!!draft} onClick={() => {setShowEvidence(false);setShow(v => !v);}}>{show ? "查看原片" : "显示补线"}</button>}
          {first && <button disabled={locked || !!draft} onClick={() => { setShow(true); jump(first); }}>跳到首个候选</button>}
          <span>{range ? range.reason : "当前帧不在场线分析范围内"}</span>
        </div>
        <small>有投影 {covered} 帧 · 重新定位 {data.ranges.filter(r=>r.registered).length} 次</small>
        {!!hints.length && <div className="actions">
          <button disabled={locked || !!draft} onClick={()=>{
            const target=hints.find(r=>r.frame_index>(frame?.frame_index??-1))??hints[0];
            setShowEvidence(true);jump(target);
          }}>查看局部亮纹</button>
          {showEvidence && <button onClick={()=>setShowEvidence(false)}>隐藏亮纹</button>}
          <small>仅在取样帧画出紫色亮纹，可能含网带和背景。请核对后选点。</small>
        </div>}
        {first && <div className="court-lines-key">
          <span>蓝色实线 · 参考帧线索</span><span>黄色虚线 · 模板推算</span>
          <span>俯视斜纹 · 画面外</span>
        </div>}
        {range && <small>参考帧 {(range.reference_frame ?? range.frame_index) + 1} · 区间起点 PTS {range.pts} · {timecode(range.t_ms)} · 覆盖至第 {range.end_index + 1} 帧</small>}
      </>}
      {job && <>
        <div className="actions">
          <span role="status">{jobLabel[job.status]} · {job.done} / {job.total} 帧 · {(job.elapsed_ms / 1000).toFixed(1)} 秒</span>
          {host && active && <button disabled={busy} onClick={() => void submit(true)}>取消场线分析</button>}
        </div>
        {active && <progress aria-label="场线分析进度" max={job.total || 1} value={job.total ? job.done : undefined} />}
        {job.error && <p role="alert" className="error">{job.error}</p>}
      </>}
      {host && data.ready && !active && <>
        <div className="court-lines-range">
          <label>场线起点（毫秒）<input type="number" min={0} max={duration} disabled={!!draft || busy}
            value={start} onChange={e => setStart(e.target.value)} /></label>
          <label>场线终点（毫秒）<input type="number" min={0} max={duration} disabled={busy}
            value={end} onChange={e => setEnd(e.target.value)} /></label>
        </div>
        <small>{valid ? timecode(+start) + " – " + timecode(+end) + " · 建议先试 6–15 秒"
          : "请在录像内选择不超过 60 秒的有效区间。"}</small>
        {!draft ? <div className="actions">
          <button className="primary" disabled={!valid || busy} onClick={() => void submit()}>分析场线</button>
          <button disabled={!frame || busy} onClick={() => frame && startAt(frame)}>从当前帧开始</button>
          <button disabled={!canPick || busy} onClick={() => {
            if (!frame) return;
            startAt(frame);
            showVideo();
            setDraft({ frame, picks: [] });
            setAnchor(0);
          }}>四点校正</button>
        </div> : <div className="court-lines-edit">
          <p>校正第 {draft.frame.frame_index + 1} 帧 · 已选 {draft.picks.length} / 4</p>
          <small>保留此帧之前的场线。从此帧起按新交点重新定位，超出所选终点的旧投影将停用。</small>
          <small>选好交点名称，再点录像中对应位置。请分散选择，避开遮挡，任意三点不可共线。切换帧或播放会退出。</small>
          {draft.picks.length < 4 && <label>下一个交点<select value={anchor} onChange={e => setAnchor(+e.target.value)}>
            {anchors.map((a, i) => <option key={i} value={i} disabled={draft.picks.some(p => p.anchor === i)}>{a.name}</option>)}
          </select></label>}
          {draft.picks.length > 0 && <ol>{draft.picks.map(p => <li key={p.anchor}>{anchors[p.anchor].name}</li>)}</ol>}
          <div className="actions">
            <button className="primary" disabled={!valid || busy || draft.picks.length !== 4 || !picking}
              onClick={() => void submit()}>应用校正</button>
            <button disabled={busy || !draft.picks.length} onClick={() => {
              setAnchor(draft.picks.at(-1)!.anchor);
              setDraft({ ...draft, picks: draft.picks.slice(0, -1) });
            }}>撤回上一点</button>
            <button disabled={busy} onClick={() => setDraft(null)}>退出校正</button>
          </div>
        </div>}
        {!draft && !canPick && <small>请在自由回放中暂停到清晰画面，再选择四点校正。</small>}
      </>}
      <small>{!host && "仅主控可发起本地分析。"}补线仅供对照，朝向与画外范围待核实，不参与米制标定。</small>
      {visible && frame && overlay && createPortal(<Lines range={range} frame={frame} width={width} height={height} />, overlay)}
      {currentHint && overlay && createPortal(<svg className="court-lines-video court-clues" data-frame={frame?.frame_index}
        viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-label="局部亮纹，不代表场地">
        {range.raw_lines!.map(([[x1,y1],[x2,y2]],i)=><line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#d69fff" vectorEffect="non-scaling-stroke"/>)}
      </svg>,overlay)}
      {visible && planMount && range.coverage.length >= 3 && createPortal(<Coverage polygon={range.coverage} />, planMount)}
      {picking && draft && overlay && createPortal(<div className="court-lines-pick" onPointerDown={e => e.stopPropagation()} onClick={pick}>
        <span>{draft.picks.length < 4 ? "点选 " + (draft.picks.length + 1) + " · " + anchors[anchor].name : "已选 4 点，请在场线补齐面板应用校正"}</span>
        {draft.picks.map((p, i) => <b key={p.anchor} style={{ left: p.pixel[0] / width * 100 + "%", top: p.pixel[1] / height * 100 + "%" }}>{i + 1}</b>)}
      </div>, overlay)}
    </>}
  </section>;
}
