import { useEffect, useRef, useState, type FormEvent, type RefObject } from "react";
import { activeCalibration, sourceLabel, timecode, type Calibration, type Frame, type Point, type Snapshot } from "./api";
import type { VisionCandidate } from "./vision";

interface Pair { pixel: Point; court_m: Point }
interface PointDraft { player_id: string; foot_px: Point | null; state: "observed" | "missing" | "ambiguous"; candidate?: { id: string; jobId: string } }
type Transaction = <T = unknown>(path: string, body?: unknown, method?: string) => Promise<{ ok: true; result: T } | { ok: false }>;
export interface GeometryHandle { capture: (point: Point) => boolean; isCapturing: boolean; videoMarkers: Point[] }
const knownPoints = [
  { label: "近端双打底线左角", point: [0, 0] }, { label: "近端双打底线右角", point: [6.1, 0] },
  { label: "远端双打底线左角", point: [0, 13.4] }, { label: "远端双打底线右角", point: [6.1, 13.4] },
  { label: "近端前发球线 · 左边线", point: [0, 4.72] }, { label: "近端前发球线 · 右边线", point: [6.1, 4.72] },
  { label: "远端前发球线 · 左边线", point: [0, 8.68] }, { label: "远端前发球线 · 右边线", point: [6.1, 8.68] },
  { label: "近端前发球线 · 中线", point: [3.05, 4.72] }, { label: "远端前发球线 · 中线", point: [3.05, 8.68] },
  { label: "近端双打后发球线 · 中线", point: [3.05, .76] }, { label: "远端双打后发球线 · 中线", point: [3.05, 12.64] },
  { label: "近端单打底线左角", point: [.46, 0] }, { label: "近端单打底线右角", point: [5.64, 0] },
  { label: "远端单打底线左角", point: [.46, 13.4] }, { label: "远端单打底线右角", point: [5.64, 13.4] },
] as const;

export function GeometryTools({ refHandle, onVisualUpdate, snapshot, frame, candidate, transact, editOnVideo }: {
  refHandle: RefObject<GeometryHandle | null>; onVisualUpdate: () => void;
  snapshot: Snapshot; frame: Frame | undefined; candidate: VisionCandidate | null; transact: Transaction; editOnVideo:()=>void;
}) {
  const { media, calibration } = snapshot;
  const [fit, setFit] = useState<Pair[]>([]);
  const [checks, setChecks] = useState<Pair[]>([]);
  const [picked, setPicked] = useState("0");
  const [kind, setKind] = useState<"fit" | "check">("fit");
  const [captureKind, setCaptureKind] = useState<"" | "calibration" | "observation">("");
  const [selected, setSelected] = useState("");
  const [from, setFrom] = useState("0");
  const [to, setTo] = useState("");
  const [drafts, setDrafts] = useState<Record<string, PointDraft[]>>({});
  const [result, setResult] = useState<Calibration | null>(null);
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  const update = useRef(onVisualUpdate);
  update.current = onVisualUpdate;
  const width = media?.width_px ?? 1;
  const height = media?.height_px ?? 1;
  const playerId = selected || snapshot.match.players[0]?.id || "";
  const frameId = frame?.frame_id ?? "";
  const currentDraft = drafts[frameId];
  const latest = snapshot.observations?.filter((observation) => observation.frame_id === frameId) ?? [];
  const cover = frame && activeCalibration(snapshot, frame.t_ms);

  useEffect(() => {
    function stop(event: KeyboardEvent) { if (event.key === "Escape") setCaptureKind(""); }
    window.addEventListener("keydown", stop);
    return () => window.removeEventListener("keydown", stop);
  }, []);

  useEffect(() => {
    function setDraft(point: PointDraft) {
      setDrafts((previous) => ({ ...previous, [frameId]: [...(previous[frameId] ?? []).filter((item) => item.player_id !== point.player_id), point] }));
    }
    refHandle.current = {
      isCapturing: Boolean(captureKind),
      videoMarkers: [...fit, ...checks].map(({ pixel }) => [pixel[0] / width, pixel[1] / height] as Point).concat((currentDraft ?? []).flatMap(({ foot_px }) => foot_px ? [[foot_px[0] / width, foot_px[1] / height] as Point] : [])),
      capture(point) {
        if (!captureKind || !frameId) return false;
        const pixel = [Math.min(width - 1, point[0] * width), Math.min(height - 1, point[1] * height)] as Point;
        if (captureKind === "calibration") {
          const entry = knownPoints[Number(picked)];
          if (!entry) return true;
          const court_m: Point = [...entry.point];
          const isSame = (pair: Pair) => pair.court_m[0] === court_m[0] && pair.court_m[1] === court_m[1];
          const other = kind === "fit" ? checks : fit;
          if (other.some(isSame)) { setNotice("独立检查点需要选用尚未用于拟合的线交点。"); return true; }
          const setPairs = kind === "fit" ? setFit : setChecks;
          setPairs((previous) => [...previous.filter((pair) => !isSame(pair)), { pixel, court_m }]);
          setNotice("");
          setPicked((index) => String((Number(index) + 1) % knownPoints.length));
        } else if (playerId) {
          setDraft({ player_id: playerId, foot_px: pixel, state: "observed" });
          const index = snapshot.match.players.findIndex((player) => player.id === playerId);
          const next = snapshot.match.players[index + 1];
          if (next) setSelected(next.id);
          else setCaptureKind("");
        }
        return true;
      },
    };
    update.current();
  }, [captureKind, checks, currentDraft, fit, frameId, height, kind, picked, playerId, refHandle, snapshot.match.players, width]);

  function missing(state: "missing" | "ambiguous") {
    if (!playerId || !frameId) return;
    setDrafts((previous) => ({ ...previous, [frameId]: [...(previous[frameId] ?? []).filter((point) => point.player_id !== playerId), { player_id: playerId, foot_px: null, state }] }));
  }

  async function saveCalibration(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setPending(true);
    try {
      const response = await transact<Calibration>("/calibration", { start_ms: Number(from), end_ms: Number(to || media?.duration_ms), fit_points: fit, check_points: checks });
      if (response.ok) { setResult(response.result); setCaptureKind(""); }
    } finally { setPending(false); }
  }

  if (!media) return null;
  return <>
    <section id="calibration" className="panel detail"><h2>人工标定</h2><div className="detail-body">
      <p className="muted">{calibration?.state === "ACCEPTED" ? `已验收 · P95 ${calibration.p95_m?.toFixed(3)} m` : "米制未验证 · 请选择固定机位片段"}</p>
      {snapshot.role === "host" && <form className="form-stack" onSubmit={saveCalibration}>
        <div className="field-pair"><label>片段开始 (ms)<input type="number" min="0" max={media.duration_ms} value={from} onChange={(event) => setFrom(event.target.value)} required /></label><label>片段结束 (ms)<input type="number" min="1" max={media.duration_ms} value={to || media.duration_ms} onChange={(event) => setTo(event.target.value)} required /></label></div>
        <div className="actions"><button type="button" onClick={() => setFrom(String(frame?.t_ms ?? 0))}>取当前帧为开始</button><button type="button" onClick={() => setTo(String(frame?.t_ms ?? 0))}>取当前帧为结束</button></div>
        <div className="field-pair"><label>采点用途<select value={kind} onChange={(event) => setKind(event.target.value as "fit" | "check")}><option value="fit">拟合点 ({fit.length}/6+)</option><option value="check">独立检查点 ({checks.length}/6+)</option></select></label><label>球场线交点<select value={picked} onChange={(event) => setPicked(event.target.value)}>{knownPoints.map(({ label }, index) => <option value={index} key={label}>{label}</option>)}</select></label></div>
        <p className="muted">暂停录像，确认近端底线左角作为原点。为拟合与检查各选择至少六个不同交点。</p>
        <div className="actions"><button type="button" aria-pressed={captureKind === "calibration"} disabled={!frame} onClick={() => setCaptureKind(captureKind === "calibration" ? "" : "calibration")}>{captureKind === "calibration" ? "请在录像中点选线交点" : "开始采点"}</button><button type="button" onClick={() => { if (kind === "fit") setFit((current) => current.slice(0, -1)); else setChecks((current) => current.slice(0, -1)); }}>撤销上一点</button><button className="primary" disabled={pending || fit.length < 6 || checks.length < 6}>验证标定</button></div>
        {notice && <p className="banner">{notice}</p>}
        {result && <p className={result.state === "ACCEPTED" ? "muted" : "error"} role="status">{result.state === "ACCEPTED" ? "验证通过" : "验证未通过"}{result.p95_m == null ? "" : ` · 检查点 P95 ${result.p95_m.toFixed(3)} m`}</p>}
        {calibration?.state === "ACCEPTED" && <div><button type="button" onClick={async () => { if ((await transact("/calibration", undefined, "DELETE")).ok) setResult(null); }}>标记标定失效</button></div>}
      </form>}
    </div></section>
    <section className="panel detail" id="frame-corrections" tabIndex={-1}><h2>人工脚点与轨迹版本</h2><div className="detail-body">
      <p className="muted">{frame ? `当前帧 ${timecode(frame.t_ms)}` : "等待真实帧时间戳"} · {snapshot.room.revision ? `已发布 v${snapshot.room.revision.rev}` : "尚无已发布版本"}</p>
      {snapshot.role !== "viewer" && <>
        <label>标注球员<select value={playerId} onChange={(event) => setSelected(event.target.value)}>{snapshot.match.players.map((player) => <option value={player.id} key={player.id}>{player.name}</option>)}</select></label>
        {!cover && <p className="muted">视频像素可用于纠错。米制统计待标定验证。</p>}
        <div className="actions"><button type="button" aria-pressed={captureKind === "observation"} disabled={!frame} onClick={() => {
          if (captureKind !== "observation") editOnVideo();
          setCaptureKind(captureKind === "observation" ? "" : "observation");
        }}>{captureKind === "observation" ? "请在录像上点选接地脚点" : "点选脚点"}</button><button disabled={!frame} type="button" onClick={() => missing("missing")}>标记不可见</button><button disabled={!frame} type="button" onClick={() => missing("ambiguous")}>标记不确定</button></div>
        {candidate?.foot_px && candidate.jobId && frame && <button type="button" onClick={() => {
          const draft: PointDraft = { player_id: playerId, foot_px: candidate.foot_px, state: "observed", candidate: { id: candidate.id, jobId: candidate.jobId! } };
          setDrafts((previous) => ({ ...previous, [frameId]: [...(previous[frameId] ?? []).filter((point) => point.player_id !== playerId), draft] }));
        }}>把所选模型脚点绑定到当前球员</button>}
        <ul className="item-list">{snapshot.match.players.map((player) => {
          const draft = currentDraft?.find((point) => point.player_id === player.id);
          const existing = latest.findLast((point) => point.player_id === player.id);
          const point = draft ?? existing;
          const published = existing && snapshot.room.revision?.samples.some((sample) => sample.player_id === player.id && sample.t_ms === frame?.t_ms && sample.state === existing.state && sample.observation_ids?.includes(existing.id));
          return <li className="item-row" key={player.id}><span>{player.name}</span><span className="muted">{draft ? (draft.candidate ? "模型候选草稿 · " : "草稿 · ") : existing ? `${sourceLabel(existing.source, published)} · ` : ""}{point?.state === "observed" ? "可见脚点" : point?.state === "missing" ? "不可见" : point?.state === "ambiguous" ? "不确定" : "未标注"}</span></li>;
        })}</ul>
        <div className="actions"><button className="primary" disabled={!frame || !currentDraft?.length || pending} onClick={async () => {
          setPending(true);
          try {
            const points = currentDraft.map(({ candidate: origin, ...point }) => origin
              ? { ...point, foot_px: null, candidate_id: origin.id, candidate_job_id: origin.jobId, replace_binding: true }
              : point);
            if ((await transact("/observations", { frame_id: frameId, points })).ok) {
              setCaptureKind("");
              setDrafts((previous) => { const updated = { ...previous }; delete updated[frameId]; return updated; });
            }
          } finally { setPending(false); }
        }}>保存脚点</button>{snapshot.role === "host" && <button disabled={!cover || !snapshot.observations?.length || pending} onClick={async () => {
          setPending(true); try { await transact("/revisions", { base_rev: snapshot.room.revision?.rev ?? 0 }); } finally { setPending(false); }
        }}>确认发布轨迹</button>}</div>
      </>}
    </div></section>
  </>;
}
