import { useEffect, useState } from "react";
import { ApiError, request, timecode, type Frame, type Point, type Snapshot } from "./api";
import "./shuttleDetection.css";

type Position = Pick<Frame, "frame_index" | "t_ms">;
type Target = Position & Pick<Frame, "frame_id">;
interface Props {
  roomPath: string; token: string; frame?: Frame; snapshot: Snapshot; locked: boolean; playing: boolean;
  jump: (frame: Position) => void;
  tracking: string;
  onMark: (frame: Position, hitterId: string | null) => void;
}
interface Review extends Target {
  rev: number; state: "accepted" | "rejected"; hitter_id: string | null;
}
interface Candidate extends Target {
  pts: number; pixel: Point; raw_pixel: Point | null; hitter_id: string | null;
  evidence: string[]; steps_px: number[]; source: "model" | "manual" | "mixed";
  review?: Review | null;
}
const statusText = { QUEUED: "排队中", RUNNING: "检测中", SUCCEEDED: "检测完成", FAILED: "检测失败", CANCELED: "已取消" };
interface Analysis {
  enabled: boolean; ready: boolean; track_id: string | null; candidates: Candidate[];
  job: null | { id: string; status: keyof typeof statusText; done: number; total: number;
    elapsed_ms: number; error: string | null };
}
type Submit = (op: string, body: object) => Promise<void>;
const pointText = (xy: Point) => xy.map(n => n.toFixed(1)).join(", ") + " px";
const frameText = (f: Position) => timecode(f.t_ms) + " · 第 " + (f.frame_index + 1) + " 帧";
const stateText = (c: Candidate) => !c.review ? "待复核" : c.review.state === "accepted" ? "已确认" : "已拒绝";
const sources = { model: "模型球点", manual: "人工球点", mixed: "模型与人工球点" };

function ReviewContact({ candidate, trackId, snapshot, frame, locked, playing, jump, onMark, busy, submit }:
  Props & { candidate: Candidate; trackId: string; busy: boolean; submit: Submit }) {
  const reviewed = candidate.review;
  const [target, setTarget] = useState<Target>(reviewed ?? candidate);
  const [hitter, setHitter] = useState((reviewed ? reviewed.hitter_id : candidate.hitter_id) ?? "");
  const playerName = (id: string | null) => snapshot.match.players.find(p => p.id === id)?.name ?? "待确认";
  const changed = reviewed && (reviewed.frame_id !== target.frame_id || (reviewed.hitter_id ?? "") !== hitter);
  const editable = snapshot.role !== "viewer";
  function save(state: Review["state"]) {
    return submit("/review", {
      track_id: trackId, frame_id: candidate.frame_id, rev: reviewed?.rev ?? 0, state,
      target_frame_id: target.frame_id, hitter_id: hitter || null,
    });
  }
  return <article className="shuttle-review" data-frame-index={candidate.frame_index}>
    <div className="actions">
      <strong>候选原帧 · {frameText(candidate)}</strong>
      <button disabled={locked} onClick={() => jump(candidate)}>定位候选原帧</button>
    </div>
    <small>{sources[candidate.source]} · {candidate.evidence.join(" · ")}</small>
    <details><summary>查看球点与运动依据</summary>
      <p>PTS {candidate.pts} · 采用球点 {pointText(candidate.pixel)} · 原始模型球点 {candidate.raw_pixel ? pointText(candidate.raw_pixel) : "未检出"}</p>
      <p>连续四次位移 {candidate.steps_px.join(" / ")} px · 候选击球人 {playerName(candidate.hitter_id)}</p>
    </details>
    {reviewed && <div className="actions">
      <span>复核 v{reviewed.rev} · {stateText(candidate)} · {frameText(reviewed)} · {playerName(reviewed.hitter_id)}</span>
      <button disabled={locked} onClick={() => jump(reviewed)}>定位复核帧</button>
    </div>}
    {locked && <small>切到自由回放后可定位原帧、调整时刻和补录。</small>}
    {editable && <>
      <div className="actions">
        <span>复核时刻 · {frameText(target)}</span>
        <button disabled={busy || locked || playing || !frame || frame.frame_id === target.frame_id}
          onClick={() => frame && setTarget(frame)}>取当前帧修正</button>
        {target.frame_id !== candidate.frame_id && <button disabled={busy}
          onClick={() => setTarget(candidate)}>改用候选原帧</button>}
      </div>
      <div className="actions">
        <label>复核击球人<select disabled={busy} value={hitter} onChange={e => setHitter(e.target.value)}>
          <option value="">待确认</option>
          {snapshot.match.players.map(p => <option key={p.id} value={p.id}>{p.team} 队 · {p.name}</option>)}
        </select></label>
        <button className="primary" disabled={busy || playing || (reviewed?.state === "accepted" && !changed)}
          onClick={() => void save("accepted")}>确认触球</button>
        <button disabled={busy || playing || (reviewed?.state === "rejected" && !changed)}
          onClick={() => void save("rejected")}>拒绝候选</button>
        {reviewed?.state === "accepted" && <button disabled={busy || locked || !!changed}
          onClick={() => onMark(reviewed, reviewed.hitter_id)}>补录这一拍</button>}
      </div>
      <small>{playing ? "请暂停后再修正或确认。" : "复核记录单独保存。确认后点「补录这一拍」，在逐拍面板核对并保存。"}</small>
    </>}
  </article>;
}

export function ShuttleDetection(props: Props) {
  const media = props.snapshot.media;
  if (!media) return null;
  return <ShuttlePanel key={props.roomPath + media.id} {...props} duration={media.duration_ms} />;
}

function ShuttlePanel(props: Props & {duration: number}) {
  const { roomPath, token, snapshot, frame, duration } = props;
  const path = roomPath + "/analysis/shuttle";
  const [data, setData] = useState<Analysis | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [start, setStart] = useState("0");
  const [end, setEnd] = useState(String(Math.min(duration, 3000)));
  const [selection, setSelection] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const host = snapshot.role === "host";
  const job = data?.job;
  const active = job?.status === "RUNNING" || job?.status === "QUEUED";
  const candidates = data?.candidates ?? [];
  const candidate = candidates.find(c => c.frame_id === selection) ?? candidates[0];
  const rallies = JSON.stringify(snapshot.rallies);
  const valid = start !== "" && end !== "" && Number.isInteger(+start) && Number.isInteger(+end)
    && +start >= 0 && +end <= duration && +start < +end && +end - +start <= 60000;
  useEffect(() => {
    if (busy) return;
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: number | undefined;
    async function read() {
      try {
        const next = await request<Analysis>(path, { token, signal });
        if (signal.aborted) return;
        setData(next.enabled ? next : null);
        if (next.job?.status === "QUEUED" || next.job?.status === "RUNNING") {
          timer = window.setTimeout(read, 1100);
        }
      } catch (e) {
        if (signal.aborted) return;
        if (e instanceof ApiError && [401, 403].includes(e.status)) setData(null);
        setError(e instanceof Error ? e.message : "无法读取球检测状态");
      }
    }
    void read();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, token, refresh, busy, snapshot.ball_track_revision, snapshot.contact_revision, rallies, props.tracking]);

  const submit: Submit = async (op, body) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await request(path + op, { method: "POST", token, body });
      setRefresh(n => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "请求失败，请刷新后重试");
    } finally {
      setBusy(false);
    }
  };
  if (!data?.enabled && !error) return null;
  return <section className="panel detail shuttle-detection" id="shuttle-tools" aria-label="本地球检测">
    <div className="actions">
      <h2>本地球检测与触球复核</h2>
      <button disabled={busy} onClick={() => {setError(""); setRefresh(n => n + 1);}}>刷新球检测</button>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
    {data?.enabled && <>
      {!data.ready && <p className="muted">本机球检测模型未就绪，请检查 WFBARNet 权重和 ONNX Runtime。仍可手工标拍。</p>}
      {host && data.ready && !active && <>
        <p className="muted">WFBARNet 在本机逐帧检测二维球点。每次最多 60 秒，建议先试 3 秒。</p>
        <div className="shuttle-range">
          <label>球检测起点（毫秒）<input type="number" min={0} max={duration} value={start}
            onChange={e => setStart(e.target.value)} /></label>
          <label>球检测终点（毫秒）<input type="number" min={0} max={duration} value={end}
            onChange={e => setEnd(e.target.value)} /></label>
          <button disabled={!frame} onClick={() => frame && setStart(String(frame.t_ms))}>用当前帧作检测起点</button>
          <button disabled={!frame} onClick={() => frame && setEnd(String(frame.t_ms))}>用当前帧作检测终点</button>
        </div>
        <div className="actions">
          <button className="primary" disabled={busy || !valid}
            onClick={() => void submit("", { start_ms: +start, end_ms: +end })}>开始球检测</button>
          <small>{valid ? timecode(+start) + " – " + timecode(+end) : "请选择录像内不超过 60 秒的有效区间。"}</small>
        </div>
      </>}
      {job && <div className="shuttle-job" data-status={job.status}>
        <div className="actions">
          <span role="status">{statusText[job.status]} · {job.done} / {job.total} 帧 · {(job.elapsed_ms / 1000).toFixed(1)} 秒</span>
          {host && active && <button disabled={busy} onClick={() => void submit("/cancel", { id: job.id })}>取消球检测</button>}
        </div>
        {active && <progress aria-label="球检测进度" max={job.total || 1} value={job.total ? job.done : undefined} />}
        {job.error && <p className="error" role="alert">{job.error}</p>}
      </div>}
      {candidate && data.track_id ? <>
        <label>触球候选 · 共 {candidates.length} 处
          <select disabled={busy} value={candidate.frame_id} onChange={e => setSelection(e.target.value)}>
            {candidates.map(c => <option key={c.frame_id} value={c.frame_id}>{frameText(c)} · {stateText(c)}</option>)}
          </select>
        </label>
        <ReviewContact {...props} key={[data.track_id, candidate.frame_id, candidate.review?.rev].join("/")}
          candidate={candidate} trackId={data.track_id} busy={busy || active} submit={submit} />
      </> : <p className="muted">{data.track_id
        ? "暂无满足条件的触球候选。可查看已有二维球点，或在逐拍复盘中手工标拍。"
        : "连续球点的方向变化可用于查找触球时刻，需逐帧确认。"}</p>}
    </>}
  </section>;
}
