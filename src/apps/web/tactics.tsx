import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { trackingColors } from "./playerColors";
import { outcomeText, type Shot } from "./shotTypes";
import { newId, request, timecode, type Branch, type Point, type Rally, type Snapshot } from "./api";
import { CoverageMap, branchSide, includesTime, inReport, observed, onCourt, otherTeam, useReference } from "./coverage";

export interface TacticsHandle {
  markers: ReactNode;
  place: (point: Point) => void;
  heat: ReactNode;
  heatPicker?: ReactNode;
  heatLabel?: string;
}

type BranchCommand = (type: string, resourceId: string, rev: number, payload: object) => Promise<{ ok: boolean }>;
interface ReviewReport {
  shots?: Shot[];
  review_rev?: number; mode: string | null; revision_id: string | null;
  coverage: { measured: number; estimated: number; missing: number; expected: number } | null;
  players: ReportPlayer[];
  partner_spacing: { team: string; t_ms: number; distance_m: number }[];
}
interface ReportPlayer {
  player_id: string; measured: number; estimated: number; missing: number;
  distance_m: number | null; estimated_distance_m: number | null;
  coverage?: number; observed_ms?: number; duration_ms?: number; covered_area_m2?: number | null; spatial_coverage?: number | null;
  gaps?: { start_ms: number; end_ms: number; state: string }[];
  point_bins: Record<string, number>; dwell_bins: Record<string, number> | null;
}

function markerStyle(point: Point): CSSProperties {
  return { left: `${point[0] / 6.1 * 100}%`, top: `${(1 - point[1] / 13.4) * 100}%` };
}
function boundPoint(point: Point): Point {
  return [Math.min(6.1, Math.max(0, point[0])), Math.min(13.4, Math.max(0, point[1]))];
}
function fromPointer(event: ReactPointerEvent<HTMLButtonElement>): Point {
  const court = event.currentTarget.closest(".court-template")?.getBoundingClientRect();
  return court ? boundPoint([(event.clientX - court.left) / court.width * 6.1, (1 - (event.clientY - court.top) / court.height) * 13.4]) : [0, 0];
}
const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

export function Tactics({ motionMount, seekGap, onReportShot, refHandle, onVisualUpdate, snapshot, tMs, frameId, rally, token, useTactics, showHeat, command }: {
  frameId?: string;
  onReportShot: (shot: Shot, destination: "video" | "shot") => void;
  motionMount: HTMLDivElement | null; seekGap?: (ms: number) => void;
  refHandle: RefObject<TacticsHandle | null>; onVisualUpdate: () => void; snapshot: Snapshot;
  tMs: number; rally: Rally | null; token: string; useTactics: () => void; showHeat: () => void; command: BranchCommand;
}) {
  const [chosen, setBranch] = useState<Branch | null>(null);
  const newer = chosen?.state === "SAVED" && snapshot.room.branches.find(b => b.id === chosen.id && b.rev > chosen.rev);
  const current = newer || chosen;
  const branch = current && current.state !== "ARCHIVED" && inReport(current, snapshot, rally) ? current : null;
  useEffect(() => {
    if (chosen && !branch) setBranch(null);
    else if (newer) setBranch(newer);
  }, [chosen, branch, newer]);
  const [selected, setSelected] = useState("");
  const [pending, setPending] = useState(false);
  const [report, setReport] = useState<ReviewReport | null>(null);
  const [reportError, setReportError] = useState("");
  const [reportPending, setReportPending] = useState(false);
  const [reportOpened, setReportOpened] = useState(false);
  const [heatPlayer, setHeatPlayer] = useState("");
  const sample = snapshot.provenance?.example_id === "rally-19";
  const [retry, setRetry] = useState(0);
  const [heatMode, setHeatMode] = useState<"points" | "dwell">(sample ? "dwell" : "points");
  const update = useRef(onVisualUpdate);
  update.current = onVisualUpdate;
  const { players } = snapshot.match;
  const savedBranches = snapshot.room.branches.filter(item => item.state === "SAVED" && inReport(item, snapshot, rally));
  const canEdit = snapshot.role !== "viewer";
  const options = snapshot.rallies.filter(r => includesTime(r, tMs));
  const currentRally = rally ?? (options.length === 1 ? options[0] : null);
  const ambiguous = !rally && options.length > 1;
  const outside = rally && !includesTime(rally, tMs);
  const currentNear = currentRally ? snapshot.rally_sides?.[currentRally.id]?.near_team ?? "A" : "A";
  const {near,team,half} = branch ? branchSide(branch,snapshot,rally) : {near:currentNear,team:currentNear,half:"near" as const};
  const reference = useReference(snapshot, branch, token);
  const teammates = players.filter((player) => player.team === team);
  const playerId = teammates.some((player) => player.id === selected) ? selected : teammates[0]?.id;
  const revision = snapshot.room.revision;
  const [positionMode, setPositionMode] = useState(false);

  function start() {
    if (ambiguous || outside) return;
    const actual = observed(snapshot, revision, tMs, currentNear, frameId).filter(onCourt);
    setBranch({ id: newId(), match_id: snapshot.match.id, reference_revision: actual.length ? revision!.id : null,
      rally_id:currentRally?.id, frame_id:frameId, t_ms: tMs, rev: 0, state: "DRAFT", positions: actual, speed_m_s: 3, window_s: 1, half: "near" });
    setPositionMode(true);
    useTactics();
  }

  const path = reportPath("json");
  const geometryKey = JSON.stringify(snapshot.calibrations ?? snapshot.calibration);
  const shotVersions = JSON.stringify([snapshot.room.annotations.map(a => [a.id, a.rev]), snapshot.rally_sides,
    snapshot.room.branches.map(b => [b.id,b.rev]), rally?.start_ms, rally?.end_ms]);
  useEffect(() => {
    setReport(null);
    if (!sample && !reportOpened) return;
    const abort = new AbortController();
    setReportError("");
    setReportPending(true);
    request<ReviewReport>(path, { token, signal: abort.signal })
      .then((data) => { if (!abort.signal.aborted) setReport(data); })
      .catch((error) => { if (!abort.signal.aborted) setReportError(error.message ?? "无法读取运动分析"); })
      .finally(() => { if (!abort.signal.aborted) setReportPending(false); });
    return () => abort.abort();
  }, [sample, reportOpened, path, token, geometryKey, revision?.id, snapshot.observations.length, shotVersions, retry]);

  const heatRow = report?.players.find((player) => player.player_id === heatPlayer) ?? report?.players[0];
  const heatBins = heatMode === "dwell" ? heatRow?.dwell_bins : heatRow?.point_bins;
  const densityLabel = sample ? "跟踪观测密度" : "人工确认点密度";
  const heatName = players.find((player) => player.id === heatRow?.player_id)?.name ?? "球员";

  useEffect(() => {
    function placeFor(id: string, point: Point) {
      setBranch((current) => current && ({ ...current, state:"DRAFT", positions: [...current.positions.filter((item) => item.player_id !== id), { player_id: id, xy_m: boundPoint(point), source: "hypothesis" }] }));
    }
    refHandle.current = {
      place(point) { if (branch && playerId && positionMode && canEdit) placeFor(playerId, point); },
      heat: heatBins && Object.keys(heatBins).length > 0 ? <HeatLayer bins={heatBins} tracked={sample} /> : null,
      heatPicker: sample && heatRow && <div className="heat-picker" role="group" aria-label="切换个人热区">
        <strong>个人热区</strong>
        {players.map((p, i) => <button key={p.id} aria-pressed={heatRow.player_id === p.id}
          onClick={() => setHeatPlayer(p.id)}>
          <b style={{backgroundColor:trackingColors[i]}}>{i + 1}</b>{p.name}
        </button>)}
        {heatBins && Object.keys(heatBins).length > 0 && <div className="heat-scale">
          <span>0</span><i/>{Math.max(...Object.values(heatBins))} {heatMode === "dwell" ? "ms" : "点"}
        </div>}
      </div>,
      heatLabel: heatBins && Object.keys(heatBins).length > 0 ? `${heatName} · ${heatMode === "points" ? densityLabel : "有效驻留时间"} · 0.25 m 网格` : undefined,
      markers: branch?.positions.map((position) => {
        const slot = players.findIndex((item) => item.id === position.player_id);
        const player = players[slot];
        const style = { ...markerStyle(position.xy_m), background: trackingColors[slot] };
        return canEdit ? <button className="marker player" key={position.player_id} data-team={player?.team} data-source={position.source}
          aria-label={`${player?.name ?? "球员"}站位，可拖动或用方向键移动`} style={style}
          onPointerDown={(event) => { event.stopPropagation(); event.currentTarget.setPointerCapture(event.pointerId); setSelected(position.player_id); }}
          onPointerMove={(event) => { if (event.currentTarget.hasPointerCapture(event.pointerId)) placeFor(position.player_id, fromPointer(event)); }}
          onKeyDown={(event) => {
            const directions: Record<string, Point> = { ArrowLeft: [-.25, 0], ArrowRight: [.25, 0], ArrowUp: [0, .25], ArrowDown: [0, -.25] };
            const step = directions[event.key];
            if (!step) return;
            event.preventDefault(); event.stopPropagation();
            placeFor(position.player_id, [position.xy_m[0] + step[0], position.xy_m[1] + step[1]]);
          }}>{player?.name}</button>
          : <span className="marker player" key={position.player_id} data-team={player?.team} data-source={position.source} style={style}>{player?.name}</span>;
      }),
    };
    update.current();
  }, [branch, playerId, canEdit, heatBins, heatMode, heatName, heatRow, sample, densityLabel, players, positionMode, refHandle]);

  function setHalf(half: "near" | "far") {
    if (!branch) return;
    const nextTeam = half === "near" ? near : otherTeam(near);
    const ids = new Set(players.filter(p => p.team === nextTeam).map(p => p.id));
    const base = branch.reference_revision ? reference : branch.state === "DRAFT" ? revision : null;
    const positions = branch.positions.filter(p => ids.has(p.player_id));
    const available = observed(snapshot, base, branch.t_ms, nextTeam, branch.shot_frame_id ?? branch.frame_id).filter(onCourt);
    for (const position of available) {
      if (!positions.some(p => p.player_id === position.player_id)) positions.push(position);
    }
    setBranch({ ...branch, state:"DRAFT", half, positions, reference_revision:available.length ? base!.id : branch.reference_revision });
  }

  async function save() {
    if (!branch) return;
    setPending(true);
    try {
      if ((await command("branch.upsert", branch.id, branch.rev, { ...branch, state: "SAVED" })).ok) {
        setBranch({ ...branch, state: "SAVED", rev: branch.rev + 1 });
        setPositionMode(false);
      }
    } finally { setPending(false); }
  }

  function reportPath(format: string) {
    const query = new URLSearchParams({ format });
    if (rally?.id) query.set("rally_id", rally.id);
    if (branch?.state === "SAVED" && savedBranches.some(b => b.id === branch.id)) query.set("branch_id", branch.id);
    return `/matches/${encodeURIComponent(snapshot.match.id)}/report?${query}`;
  }

  async function download(format: "json" | "csv" | "html") {
    setReportError(""); setReportPending(true);
    try {
      const response = await fetch(`/api/v1${reportPath(format)}`, { headers: { Authorization: `Bearer ${token}` } });
      if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.message ?? `下载失败 (${response.status})`); }
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url; anchor.download = `CourtVision-${snapshot.match.id}.${format}`; anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (reason) { setReportError(reason instanceof Error ? reason.message : "无法导出报告"); }
    finally { setReportPending(false); }
  }

  const actualPositions = branch ? observed(snapshot, reference, branch.t_ms, team, branch.shot_frame_id ?? branch.frame_id) : [];
  const proposed = branch?.positions.filter(p => teammates.some(t => t.id === p.player_id)) ?? [];
  const sourceCoverage = report?.coverage;
  const paired = report?.partner_spacing?.filter((spacing) => spacing.t_ms === tMs);
  return <>
    {sample && motionMount && createPortal(<section className="motion-summary" data-testid="motion-stats"
      data-player-id={heatRow?.player_id} data-review-rev={report?.review_rev}>
      <h3>跑位分析 <small>{rally ? "所选回合" : "录像全段"}</small></h3>
      {reportError && <p role="alert">{reportError} <button onClick={() => setRetry(n => n + 1)}>重试</button></p>}
      {reportPending && !report && <p role="status">正在读取运动分析…</p>}
      {heatRow && <>
        <label>球员 <select aria-label="跑位热图球员" value={heatRow.player_id} onChange={event => { setHeatPlayer(event.target.value); showHeat(); }}>
          {players.map((p, i) => <option key={p.id} value={p.id}>{i + 1} · {p.name}</option>)}
        </select></label>
        <div className="metrics">
          <div><span>有效移动距离</span><strong data-testid="motion-distance" data-value={heatRow.distance_m}>{heatRow.distance_m == null ? "—" : heatRow.distance_m.toFixed(2) + " m"}</strong></div>
          <div><span>观测时长占比</span><strong data-testid="motion-coverage" data-value={heatRow.coverage}>{percent(heatRow.coverage ?? 0)}</strong></div>
          <div><span>到访网格面积</span><strong data-testid="motion-area" data-value={heatRow.covered_area_m2}>{heatRow.covered_area_m2 == null ? "—" : heatRow.covered_area_m2.toFixed(2) + " m²"}</strong></div>
        </div>
        <p className="muted">有效观测 {((heatRow.observed_ms ?? 0) / 1000).toFixed(2)} 秒 · 到访网格占全场 {heatRow.spatial_coverage == null ? "待验证" : percent(heatRow.spatial_coverage)}。距离仅累计相邻有效观测。</p>
        <details key={heatRow.player_id}><summary>跟踪缺口 · {heatRow.gaps?.length ?? 0} 段</summary>
          <ul className="motion-gaps" data-testid="motion-gaps">{heatRow.gaps?.map(gap =>
            <li key={gap.start_ms} data-start-ms={gap.start_ms} data-end-ms={gap.end_ms}><button disabled={!seekGap} onClick={() => seekGap?.(gap.start_ms)}>
              {timecode(gap.start_ms)} – {timecode(gap.end_ms)} · {({lost:"丢号 / 遮挡", ambiguous:"身份不确定", uninitialized:"尚未绑定", uncalibrated:"缺少有效标定"} as Record<string,string>)[gap.state] ?? gap.state}</button></li>)}</ul>
        </details>
      </>}
    </section>, motionMount)}
    <section id="branches" className="panel detail"><h2>战术分支</h2><div className="detail-body">
      {(outside || ambiguous) && <p className="muted">{outside ? "当前帧不在所选回合内，请返回该回合或取消选择。" : "当前帧属于多个回合，请先选择回合。"}</p>}
      <div className="actions">{canEdit && <button className="primary" disabled={!!outside || ambiguous} onClick={start}>{snapshot.media ? "从当前帧创建" : "创建战术分支"}</button>}{savedBranches.length > 0 && <label>保存的分支<select value={savedBranches.some(({ id }) => id === branch?.id) ? branch?.id : ""} onChange={(event) => {
        const chosen = savedBranches.find(({ id }) => id === event.target.value);
        setBranch(chosen ?? null); setPositionMode(false); useTactics();
      }}><option value="">选择分支</option>{savedBranches.map((item, index) => <option key={item.id} value={item.id}>分支 {index + 1} · {timecode(item.t_ms)} · v{item.rev}</option>)}</select></label>}</div>
      {branch ? <>
        <p className="muted">{timecode(branch.t_ms)} · {branch.reference_revision ? "绑定已发布轨迹" : "纯战术假设"}</p>
        <div className="field-pair"><label>覆盖半场<select value={half} onChange={(event) => setHalf(event.target.value as Branch["half"])} disabled={!canEdit}><option value="near">近端 · {near} 队</option><option value="far">远端 · {otherTeam(near)} 队</option></select></label><label>布置球员<select value={playerId} disabled={!canEdit} onChange={(event) => { setSelected(event.target.value); setPositionMode(true); useTactics(); }}>{teammates.map((player) => <option key={player.id} value={player.id}>{player.name}</option>)}</select></label></div>
        <div className="field-pair"><label>速度 (m/s)<input type="number" value={branch.speed_m_s} min="0" max="8" step="0.1" disabled={!canEdit} onChange={(event) => setBranch({ ...branch, state:"DRAFT", speed_m_s: Math.max(0, Math.min(8, Number(event.target.value))) })} /></label><label>时间窗 (s)<input type="number" value={branch.window_s} min="0" max="5" step="0.1" disabled={!canEdit} onChange={(event) => setBranch({ ...branch, state:"DRAFT", window_s: Math.max(0, Math.min(5, Number(event.target.value))) })} /></label></div>
        {canEdit && <div className="actions"><button aria-pressed={positionMode} onClick={() => { setPositionMode(!positionMode); useTactics(); }}>{positionMode ? "请在球场上布置站位" : "布置站位"}</button><button className="primary" disabled={pending || !branch.positions.length} onClick={() => void save()}>保存分支</button></div>}
        <CoverageMap branch={branch} half={half} team={team} actual={actualPositions} proposed={proposed}/>
        {branch.state === "DRAFT" && <p className="muted">草稿尚未保存，报告不包含本次调整。</p>}
      </> : <p className="muted">尚未选择战术分支。</p>}
    </div></section>
    {snapshot.media && <section id="report" className="panel detail"><h2>复盘报告</h2><div className="detail-body">
      <p className="muted">{rally ? `回合 ${timecode(rally.start_ms)} – ${timecode(rally.end_ms)}` : "录像全段"} · JSON 和 HTML 包含批注、逐拍记录及所选已保存方案。CSV 仅含统计摘要。</p>
      <div className="actions"><button disabled={reportPending} onClick={() => { setReportOpened(true); setRetry(n => n + 1); }}>查看分析</button>{(["json", "csv", "html"] as const).map((format) => <button key={format} disabled={reportPending} onClick={() => void download(format)}>导出 {format.toUpperCase()}</button>)}</div>
      {reportError && <p className="error" role="alert">{reportError}</p>}
      {report && <div className="form-stack">
        {!!report.shots?.length && <section aria-label="逐拍结论"><h3>逐拍结论</h3>{report.shots.map(shot => <article className="form-stack" key={shot.id} data-testid="report-shot" data-shot-id={shot.id}>
          <h4>{timecode(shot.t_ms)} · 第 {shot.frame_index + 1} 帧{shot.stroke && " · " + shot.stroke}</h4>
          <p>标注结果 · {outcomeText(shot)}</p>
          {shot.note && <p>原片备注 · {shot.note}</p>}
          {shot.adjustment && <p>标拍者的下场调整 · {shot.adjustment}</p>}
          {shot.actions?.map(action => <p key={action.id}>{action.actor_id === snapshot.actor_id ? "我的调整" : "成员调整"} · {action.actor_id} · {action.text}</p>)}
          <div className="actions"><button onClick={() => onReportShot(shot, "video")}>回到原片</button><button onClick={() => onReportShot(shot, "shot")}>打开逐拍卡</button></div>
        </article>)}</section>}
        <p className="muted">{report.mode === "manual" ? "人工辅助 · " : report.mode === "simulated" ? "模拟 · " : ""}{report.mode === "tracked" ? `模型跟踪 · 纠错版本 ${report.review_rev}` : report.revision_id ? `版本 ${report.revision_id}` : "暂无已发布版本"}</p>
        {sourceCoverage?.expected ? <div className="metrics"><div><span>观测覆盖</span><strong>{percent(sourceCoverage.measured / sourceCoverage.expected)}</strong></div><div><span>插值</span><strong>{percent(sourceCoverage.estimated / sourceCoverage.expected)}</strong></div><div><span>缺失</span><strong>{percent(sourceCoverage.missing / sourceCoverage.expected)}</strong></div></div> : <p className="muted">缺少可用于米制分析的观测。</p>}
        {paired?.map((item) => <p key={`${item.team}-${item.t_ms}`}>{item.team} 队当前帧搭档间距 {item.distance_m.toFixed(2)} m</p>)}
        {report.players?.some((row) => Object.keys(row.point_bins).length > 0) && <div className="field-pair"><label>热图球员<select value={heatRow?.player_id ?? ""} onChange={(event) => setHeatPlayer(event.target.value)}>{report.players.map((row) => <option key={row.player_id} value={row.player_id}>{players.find(({ id }) => id === row.player_id)?.name ?? row.player_id}</option>)}</select></label><label>热图类型<select value={heatMode} onChange={(event) => setHeatMode(event.target.value as "points" | "dwell")}><option value="points">点密度</option><option value="dwell">驻留时间</option></select></label><button disabled={!heatBins || Object.keys(heatBins).length === 0} onClick={showHeat}>在球场显示热图</button>{!heatBins && <p className="muted">样本间隔过大，驻留时间不可用。</p>}</div>}
        <ul className="item-list">{report.players?.map((row) => <li className="item-row" key={row.player_id}><span>{players.find(({ id }) => id === row.player_id)?.name ?? row.player_id}</span><span className="muted">{row.distance_m == null ? "局部距离不可用" : `局部距离 ${row.distance_m.toFixed(2)} m`}</span></li>)}</ul>
      </div>}
    </div></section>}
  </>;
}

function HeatLayer({ bins, tracked }: { bins: Record<string, number>; tracked: boolean }) {
  const max = Math.max(...Object.values(bins), 1);
  return <>{Object.entries(bins).map(([key, hits]) => {
    const [x, y] = key.split(",").map((cell) => Number(cell) * .25);
    const ratio = hits / max;
    const color = tracked ? { backgroundColor: `hsl(${100 - 94 * ratio} 94% 60%)`, opacity: .62 + .38 * ratio }
      : { opacity: .24 + .76 * ratio };
    return <span className="heat-cell" key={key} style={{ ...markerStyle([x, Math.min(y + .25, 13.4)]),
      width: `${Math.min(.25, 6.1 - x) / 6.1 * 100}%`, height: `${Math.min(.25, 13.4 - y) / 13.4 * 100}%`, ...color }} />;
  })}</>;
}
