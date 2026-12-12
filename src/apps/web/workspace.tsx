import { useCallback, useEffect, useRef, useState, type CSSProperties, type FormEvent, type PointerEvent as ReactPointerEvent } from "react";
import { activeCalibration, ApiError, frameTime, nearestFrame, newId, request, roles, sourceLabel, timecode, type Annotation, type Credentials, type Frame, type Playback, type Point, type Rate, type Rally, type Sample, type Snapshot } from "./api";
import { CourtTemplate, Topbar } from "./main";
import { Icon } from "./icons";
import { useRoom } from "./room";
import { GeometryTools, type GeometryHandle } from "./geometry";
import { Tactics, type TacticsHandle } from "./tactics";
import { Shots } from "./shots";
import { CourtLines } from "./courtLines";
import { ShuttleDetection } from "./shuttleDetection";
import { FlightReplay } from "../../packages/flight/FlightReplay";
import { currentTrails, projectedTracking, TrackingOverlay, useVision, VisionReview, type VisionCandidate } from "./vision";
import { courtTrailColors, trackingColors } from "./playerColors";

type Toast = { text: string; error?: boolean };
type Pin = { point: Point; t_ms: number; frame_id: string };
type Boundary = { edge: "start" | "end"; ms: number };
interface ReplayStatus { index: number; ms: number; playing: boolean; rate: Rate }
const rates = [0.25, 0.5, 1, 1.5, 2] as const;
const emptyReplay: ReplayStatus = { index: 0, ms: 0, playing: false, rate: 1 };

export function Workspace({ credentials, onClose, onAuthorizationLost, remember }: {
  credentials: Credentials;
  onClose: () => void;
  onAuthorizationLost: () => void;
  remember: (credentials: Credentials, name: string) => void;
}) {
  const { snapshot, refresh, sampledAt, online, error } = useRoom(credentials, onAuthorizationLost);
  const roomPath = `/rooms/${encodeURIComponent(credentials.room_id)}`;
  const media = snapshot?.media;
  const mediaId = media?.id;
  const token = credentials.token;
  const vision = useVision(snapshot?.match.id, media, token, snapshot?.observations?.length ?? 0, snapshot?.provenance?.example_id === "rally-19");
  const video = useRef<HTMLVideoElement>(null);
  const pendingSeek = useRef<{mediaId:string; ms:number; index?:number; broadcast:boolean} | null>(null);
  const playbackBusy = useRef(false);
  const playbackQueue = useRef<Partial<Playback> | null>(null);
  const playbackRev = useRef(0);
  const geometry = useRef<GeometryHandle | null>(null);
  const tactics = useRef<TacticsHandle | null>(null);
  const [frames, setFrames] = useState<Frame[]>([]);
  const [streamUrl, setStreamUrl] = useState("");
  const [metadataReady, setMetadataReady] = useState(false);
  const [pictureReady, setPictureReady] = useState(false);
  const [mediaError, setMediaError] = useState("");
  const [offset, setOffset] = useState(0);
  const [replay, setReplay] = useState<ReplayStatus>(emptyReplay);
  const [toast, setToast] = useState<Toast | null>(null);
  const [modal, setModal] = useState<"" | "upload" | "invite">("");
  const [follow, setFollow] = useState(credentials.role !== "host");
  const [followPending, setFollowPending] = useState(false);
  const [annoPin, setAnnoPin] = useState<Pin | null>(null);
  const [boundary, setBoundary] = useState<Boundary>();
  const [lineMount, setLineMount] = useState<HTMLDivElement | null>(null);
  const [markHint, setMarkHint] = useState<{index:number; hitter:string|null}>();
  const [markRequest, setMarkRequest] = useState(0);
  const [pinning, setPinning] = useState(false);
  const [visionCandidate, setVisionCandidate] = useState<VisionCandidate | null>(null);
  const [reviewCandidates, setReviewCandidates] = useState(false);
  const [rallyId, setRallyId] = useState("");
  const rally = snapshot?.rallies.find(item => item.id === rallyId) ?? null;
  const [mobile, setMobile] = useState<"video" | "court">("video");
  const [courtLayer, setCourtLayer] = useState<"observations" | "tactics" | "heat">("observations");
  const [flightMount, setFlightMount] = useState<HTMLDivElement | null>(null);
  const [motionMount, setMotionMount] = useState<HTMLDivElement | null>(null);
  const [toolsEpoch, redrawTools] = useState(0);
  const [shotPin,setShotPin]=useState<{id:string}|null>(null);
  const [shotOverlay,setShotOverlay]=useState<HTMLDivElement|null>(null);
  const name = snapshot?.match.name;
  const role = snapshot?.role ?? credentials.role;

  const transact = useCallback(async <T,>(path: string, body?: unknown, method = "POST") => {
    try {
      const result = await request<T>(`${roomPath}${path}`, { method, body, token });
      await refresh();
      setToast(null);
      return { ok: true as const, result };
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 409) await refresh();
      setToast({ text: reason instanceof Error ? reason.message : "提交失败，请重试", error: true });
      return { ok: false as const };
    }
  }, [refresh, roomPath, token]);

  const command = useCallback((type: string, resource_id: string, base_rev: number, payload: object) => transact<{ rev: number }>("/commands", {
    type, resource_id, base_rev, payload, room_id: credentials.room_id,
    actor_id: snapshot?.actor_id ?? credentials.actor_id, op_id: newId(),
  }), [credentials.actor_id, credentials.room_id, snapshot?.actor_id, transact]);

  useEffect(() => { if (name) remember(credentials, name); }, [credentials, name, remember]);

  useEffect(() => {
    setFrames([]);
    setStreamUrl("");
    setMetadataReady(false);
    setPictureReady(false);
    setMediaError("");
    setReplay(emptyReplay);
    if (!mediaId) return;
    const abort = new AbortController();
    const id = encodeURIComponent(mediaId);
    function failed(reason: unknown) {
      if (!abort.signal.aborted) setMediaError(reason instanceof Error ? reason.message : "无法加载录像");
    }
    request<{ ticket: string }>(`/media/${id}/ticket`, { method: "POST", token, signal: abort.signal })
      .then(({ ticket }) => setStreamUrl(`/api/v1/media/${id}/stream?${new URLSearchParams({ ticket })}`))
      .catch(failed);
    request<{ frames: Frame[]; browser_offset_ms?: number }>(`/media/${id}/pts`, { token, signal: abort.signal })
      .then(({ frames, browser_offset_ms }) => { setFrames(frames); setOffset((browser_offset_ms ?? 0) / 1000); })
      .catch(failed);
    return () => abort.abort();
  }, [mediaId, token]);

  const readVideo = useCallback(() => {
    const player = video.current;
    if (!player) return;
    const sourceTime = Math.max(0, player.currentTime - offset);
    const index = nearestFrame(frames, sourceTime);
    setReplay({ index, ms: Math.round(sourceTime * 1000), playing: !player.paused && !player.ended, rate: player.playbackRate as Rate });
  }, [frames, offset]);

  useEffect(() => {
    const player = video.current;
    if (!player || !frames.length || !player.requestVideoFrameCallback) return;
    let id: number;
    const displayed: VideoFrameRequestCallback = (_, metadata) => {
      const index = nearestFrame(frames, Math.max(0, metadata.mediaTime - offset));
      const frame = frames[index];
      if (frame && !player.seeking) {
        setReplay({index, ms:frame.t_ms, playing:!player.paused && !player.ended, rate:player.playbackRate as Rate});
      }
      id = player.requestVideoFrameCallback(displayed);
    };
    id = player.requestVideoFrameCallback(displayed);
    return () => player.cancelVideoFrameCallback(id);
  }, [frames, offset, streamUrl]);

  const sharedPlayback = snapshot?.room.playback;
  useEffect(() => {
    playbackRev.current = Math.max(playbackRev.current, sharedPlayback?.rev ?? 0);
  }, [sharedPlayback]);
  const followTarget = useCallback(() => {
    const player = video.current;
    if (!player || player.readyState < 1 || !sharedPlayback || !follow || role === "host" || !online) return;
    const elapsed = Math.max(0, performance.now() - sampledAt);
    const ms = sharedPlayback.position_ms + (sharedPlayback.playing ? elapsed * sharedPlayback.rate : 0);
    const duration = (media?.duration_ms ?? ms) / 1000;
    const ended = ms >= duration * 1000;
    const target = Math.min(duration, ms / 1000) + offset;
    const error = target - player.currentTime;
    if (Math.abs(error) > (sharedPlayback.playing && !followPending ? .25 : .025)) player.currentTime = target;
    const correction = sharedPlayback.playing && Math.abs(error) > .1 && Math.abs(error) <= .25 ? Math.sign(error) * .04 : 0;
    player.playbackRate = sharedPlayback.rate * (1 + correction);
    if (!sharedPlayback.playing || ended) player.pause();
    else if (player.paused) void player.play().then(() => setFollowPending(false), () => setFollowPending(true));
  }, [follow, followPending, media?.duration_ms, offset, online, role, sampledAt, sharedPlayback]);

  useEffect(() => {
    followTarget();
    const timer = setInterval(followTarget, 200);
    return () => clearInterval(timer);
  }, [followTarget]);

  useEffect(() => {
    if (!online && follow && role !== "host") video.current?.pause();
    if (!online) playbackQueue.current = null;
  }, [follow, online, role]);

  useEffect(() => {
    if (!follow || role === "host") return;
    const timer = setInterval(() => { void refresh(); }, 2000);
    return () => clearInterval(timer);
  }, [follow, refresh, role]);

  const commitPlayback = useCallback(async (patch: Partial<Playback>) => {
    if (role !== "host" || !sharedPlayback || !online) return;
    playbackQueue.current = { ...playbackQueue.current, ...patch };
    if (playbackBusy.current) return;
    playbackBusy.current = true;
    let playback = sharedPlayback;
    try {
      while (playbackQueue.current) {
        playback = { ...playback, ...playbackQueue.current, rev: playbackRev.current };
        playbackQueue.current = null;
        const result = await command("playback.set", "playback", playback.rev, playback);
        if (!result.ok) { playbackQueue.current = null; return; }
        playbackRev.current = result.result.rev;
      }
    }
    finally { playbackBusy.current = false; }
  }, [command, online, role, sharedPlayback]);

  const seek = useCallback((ms: number, exactIndex?: number, broadcast = true) => {
    const player = video.current;
    if (!media) return;
    if (!player || player.readyState < 1 || !frames.length) {
      pendingSeek.current = {mediaId:media.id, ms, index:exactIndex, broadcast};
      return;
    }
    pendingSeek.current = null;
    const index = exactIndex ?? nearestFrame(frames, ms / 1000);
    const frame = frames[index];
    if (!frame) return;
    const at = frameTime(frame, frames[0]) + offset;
    const next = frames[index + 1];
    const inside = next ? Math.min(.0005, (frameTime(next, frames[0]) + offset - at) / 3) : 0;
    player.currentTime = Math.max(0, at + inside);
    setReplay((current) => ({ ...current, ms: frame.t_ms, index }));
    if (broadcast) {
      void commitPlayback({ position_ms: frame.t_ms, playing: !player.paused, rate: player.playbackRate as Rate });
    }
  }, [commitPlayback, frames, media, offset]);

  useEffect(() => {
    const pending = pendingSeek.current;
    if (!pending) return;
    if (pending.mediaId !== mediaId) pendingSeek.current = null;
    else if (metadataReady && frames.length) seek(pending.ms, pending.index, pending.broadcast);
  }, [frames, mediaId, metadataReady, seek]);

  const step = useCallback((direction: number) => {
    const player = video.current;
    if (!player || !frames.length || (follow && role !== "host")) return;
    player.pause();
    const index = Math.min(frames.length - 1, Math.max(0, replay.index + direction));
    seek(frames[index].t_ms, index);
  }, [follow, frames, replay.index, role, seek]);

  const togglePlay = useCallback(async () => {
    const player = video.current;
    if (!player || (follow && role !== "host")) return;
    if (!player.paused) player.pause();
    else {
      try { await player.play(); }
      catch { setToast({ text: "无法播放此录像", error: true }); return; }
    }
    await commitPlayback({ position_ms: Math.round(Math.max(0, player.currentTime - offset) * 1000), playing: !player.paused, rate: player.playbackRate as Rate });
  }, [commitPlayback, follow, offset, role]);

  const quick = useCallback((key: string) => {
    const frame = frames[replay.index];
    if (!frame || !metadataReady || !online || (follow && role !== "host")) return;
    if (key === "m" && role !== "viewer") {
      setMarkHint(undefined);
      setMarkRequest(value => value + 1);
      requestAnimationFrame(() => document.getElementById("shot-review")?.scrollIntoView({block:"start"}));
    } else if ((key === "i" || key === "o") && role === "host") {
      setBoundary({edge:key === "i" ? "start" : "end", ms:frame.t_ms});
    }
  }, [frames, replay.index, metadataReady, online, follow, role]);

  useEffect(() => {
    function hotkey(event: KeyboardEvent) {
      if (event.key === "Escape") { setPinning(false); setModal(""); return; }
      if (event.ctrlKey || event.altKey || event.metaKey || event.isComposing || modal) return;
      if (!event.repeat && /^[iom]$/i.test(event.key) && event.target instanceof HTMLElement &&
          !event.target.closest("input:not([type=range]), textarea, select, [contenteditable]")) {
        event.preventDefault(); quick(event.key.toLowerCase()); return;
      }
      if (!(event.target instanceof HTMLElement) || event.target.closest("input, textarea, select, button, summary, [contenteditable]")) return;
      if (event.code === "Space" && video.current) { event.preventDefault(); void togglePlay(); }
      if (event.key === "ArrowLeft" && video.current) { event.preventDefault(); step(-1); }
      if (event.key === "ArrowRight" && video.current) { event.preventDefault(); step(1); }
    }
    window.addEventListener("keydown", hotkey);
    return () => window.removeEventListener("keydown", hotkey);
  }, [step, togglePlay, quick, modal]);

  function normalizedPoint(event: ReactPointerEvent<HTMLDivElement>): Point {
    const rect = event.currentTarget.getBoundingClientRect();
    return [Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)), Math.min(1, Math.max(0, (event.clientY - rect.top) / rect.height))];
  }

  if (!snapshot) return <><Topbar status={error ? "offline" : "checking"} connection={error ? "连接失败" : "正在加载房间"}><button onClick={onClose}>房间列表</button></Topbar><main className="workspace"><p>{error || "正在加载复盘数据…"}</p>{error && <button onClick={() => void refresh()}>重试</button>}</main></>;
  const activeFrame = frames[replay.index];
  const candidateOnFrame = visionCandidate && visionCandidate.jobId === vision.scan?.job.id && visionCandidate.frame_id === activeFrame?.frame_id ? visionCandidate : null;
  const now = activeFrame?.t_ms ?? replay.ms;
  const locked = follow && role !== "host";
  const notes = snapshot.room.annotations.filter(n=>!n.shot&&!n.shot_ref);
  const shotPins=snapshot.room.annotations.filter(n=>n.shot);
  const displayedRallies = snapshot.rallies ?? [];
  const activeCourtLayer = courtLayer === "tactics" ? tactics.current : null;
  const visibleNotes = notes.filter(a => a.pixel_norm && (a.frame_id ? a.frame_id === activeFrame?.frame_id : a.t_ms === now));
  function seekNote(note: Pick<Annotation,"t_ms"|"frame_id">) {
    const index = frames.findIndex(f => f.frame_id === note.frame_id);
    if (locked) setFollow(false);
    setMobile("video");
    video.current?.pause();
    seek(note.t_ms, index < 0 ? undefined : index, !locked);
  }
  const latestObservations = new Map((snapshot.observations ?? []).filter((observation) => observation.frame_id === activeFrame?.frame_id).map((observation) => [observation.player_id, observation]));
  const visibleObservations = [...latestObservations.values()].filter((observation) => observation.foot_px);
  const calibration = activeCalibration(snapshot, now);
  const publishedTrail = calibration ? snapshot.room.revision?.samples.filter((sample) => sample.t_ms <= now && sample.t_ms >= now - 2000 && activeCalibration(snapshot, sample.t_ms, sample.calibration_id)) ?? [] : [];
  const tails = currentTrails(vision, activeFrame, calibration);
  const projected = tails && calibration ? projectedTracking(vision, tails, calibration) : null;
  const trail = projected ?? publishedTrail;
  const points = trail.filter((sample) => sample.t_ms === now && sample.xy_m);
  const keyframes = [...new Map((snapshot.observations ?? []).map((observation) => [observation.frame_id, observation])).values()];
  const player = video.current;
  const displayAspect = metadataReady && player?.videoHeight
    ? player.videoWidth / player.videoHeight : media ? media.width_px / media.height_px : 16 / 9;
  function locate(f:{t_ms:number;frame_index:number}) {
    setMobile("video");
    video.current?.pause();
    seek(f.t_ms, f.frame_index);
  }
  const videoStyle = { "--video-aspect": displayAspect } as CSSProperties;
  const coords = (point: Point) => ({ left: `${point[0] * 100}%`, top: `${point[1] * 100}%` });
  function selectCandidate(candidate: VisionCandidate) {
    setVisionCandidate(candidate);
    setMobile("video");
    video.current?.pause();
    const index = frames.findIndex((frame) => frame.frame_id === candidate.frame_id);
    seek(candidate.t_ms, index >= 0 ? index : undefined);
    document.getElementById("frame-corrections")?.focus();
  }

  return <>
    <Topbar status={online ? "connected" : "offline"} connection={online ? "房间已连接" : "正在重连"}
      navigation={media && <nav className="tool-nav" aria-label="复盘工具">
        <a href="#replay" onClick={() => setMobile("video")}>回放</a>
        <a href="#shot-review">逐拍</a>
        <a href="#rally-tools">回合</a>
        <a href="#notes">批注</a>
        <a href="#calibration">标定</a>
        <a href="#branches">战术</a>
        <a href="#report">报告</a>
      </nav>}>
      <button className="with-icon" onClick={onClose}><Icon name="list" size={17} />房间列表</button>
    </Topbar>
    <main className="workspace">
      <div className="workspace-heading">
        <div>
          <p className="section-kicker">羽毛球双打 · {roles[role]}</p>
          <h1>{snapshot.match.name}</h1>
        </div>
        {role === "host" && <div className="actions">
          <button className="with-icon" aria-expanded={modal === "invite"} onClick={() => setModal(modal === "invite" ? "" : "invite")}>
            <Icon name="people" size={18} />邀请队友
          </button>
          {!media && <button className="with-icon primary" aria-expanded={modal === "upload"} onClick={() => setModal(modal === "upload" ? "" : "upload")}>
            <Icon name="upload" size={18} />导入录像
          </button>}
        </div>}
      </div>
      {!online && <p className="banner" role="status">协作连接中断，系统正在重连。草稿需要在恢复后手动提交。</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {toast && <p className={toast.error ? "error" : "banner"} role={toast.error ? "alert" : "status"}>{toast.text}</p>}
      {media && vision.readiness?.enabled && !snapshot.provenance?.example_id &&
        <nav className="actions" aria-label="原片分析">
          <span className="muted">{snapshot.provenance?.clean_analysis ? "纯原片 · 无预置" : "本机分析"} · 离线计算，按帧回放</span>
          <a href="#line-tools">场线补齐</a><a href="#tracking-tools">人物跟踪</a>
          {vision.readiness.ball && <a href="#shuttle-tools">本地球检测</a>}
        </nav>}
      {modal === "upload" && <Upload submit={async (body) => { const result = await transactFromMatch(credentials, body, refresh, setToast); if (result) setModal(""); }} />}
      {modal === "invite" && <Invite submit={async (body) => { const result = await transact<Invitation>("/invites", body); return result.ok ? result.result : undefined; }} roomId={credentials.room_id} />}
      <div className="mobile-view segments" role="group" aria-label="工作区视图">
        <button aria-pressed={mobile === "video"} onClick={() => setMobile("video")}>录像</button>
        <button aria-pressed={mobile === "court"} onClick={() => setMobile("court")}>球场</button>
      </div>
      <div className={`workspace-grid show-${mobile}`} id="replay">
        <section className="panel video-panel" aria-labelledby="video-title">
          <div className="panel-heading"><h2 id="video-title"><Icon name="video" />比赛录像</h2><span className="panel-meta">{media ? media.license_state === "synthetic" ? "模拟视频" : `${media.width_px} × ${media.height_px}` : "等待素材"}</span></div>
          <div className="video-stage">
            {streamUrl ? <div className={`video-picture ${pinning || geometry.current?.isCapturing ? "is-interactive" : ""}`} style={videoStyle} onPointerDown={(event) => {
              if (event.button !== 0) return;
              const point = normalizedPoint(event);
              if (geometry.current?.capture(point)) return;
              if (pinning && activeFrame && !video.current?.seeking) {
                setAnnoPin({point, t_ms:activeFrame.t_ms, frame_id:activeFrame.frame_id});
                setPinning(false);
              }
            }}>
              <video src={streamUrl} playsInline preload="metadata" ref={video}
                onLoadedMetadata={() => { setMetadataReady(true); readVideo(); followTarget(); }}
                onLoadedData={e=>setPictureReady(!e.currentTarget.seeking)}
                onCanPlay={e=>setPictureReady(!e.currentTarget.seeking)}
                onEmptied={()=>setPictureReady(false)} onSeeking={()=>setPictureReady(false)}
                onSeeked={e=>{readVideo();setPictureReady(e.currentTarget.readyState>=2);}}
                onTimeUpdate={() => {if (!video.current?.requestVideoFrameCallback) readVideo();}}
                onRateChange={readVideo} onPlay={readVideo} onPause={readVideo}
                onEnded={() => { readVideo(); void commitPlayback({ position_ms: media?.duration_ms, playing: false }); }}
                onError={() => { setPictureReady(false); setMediaError("浏览器无法读取这段录像。请核对格式和访问权限。"); }} />
              {media && <TrackingOverlay trails={tails} vision={vision} frame={activeFrame} media={media} players={snapshot.match.players}/>}
              <div className="shot-overlay-mount" ref={setShotOverlay}/>
              {visibleNotes.map(({ id, pixel_norm }) => <span className="marker draw" key={id} style={coords(pixel_norm!)} aria-hidden="true" />)}
              {annoPin && annoPin.frame_id === activeFrame?.frame_id && <span className="marker draw" style={coords(annoPin.point)} aria-hidden="true" />}
              {media && !vision.positions.has(activeFrame?.frame_id ?? "") && visibleObservations.map(({ id, player_id, foot_px, source }) => {
                const slot = snapshot.match.players.findIndex((item) => item.id === player_id);
                const player = snapshot.match.players[slot];
                const published = publishedTrail.some((sample) => sample.observation_ids?.includes(id));
                return <span className="marker player draw" data-team={player?.team} data-state={published ? "observed" : "candidate"} style={{...coords([foot_px![0] / media.width_px, foot_px![1] / media.height_px]), background: trackingColors[slot]}} key={id}>{player?.name} · {sourceLabel(source, published)}</span>;
              })}
              {geometry.current?.videoMarkers.map((point, index) => <span className="marker draw" key={`geometry-${index}`} style={coords(point)} aria-hidden="true" />)}
              {media && activeFrame && reviewCandidates && !geometry.current?.isCapturing && (vision.byFrame.get(activeFrame.frame_id) ?? []).map((candidate, i) => {
                const box = candidate.bbox;
                if (!box) return null;
                return <button className="candidate-box review-box" key={candidate.id} aria-label={`选择画面候选 ${i+1}`} aria-pressed={candidate.id === candidateOnFrame?.id}
                  style={{ ...coords([box[0] / media.width_px, box[1] / media.height_px]), width: `${(box[2]-box[0])/media.width_px*100}%`, height: `${(box[3]-box[1])/media.height_px*100}%` }}
                  onPointerDown={e => e.stopPropagation()} onClick={() => selectCandidate({...candidate,jobId:vision.scan?.job.id})}><span>#{i+1}</span></button>;
              })}
            </div> : <div className="empty-state">
              <Icon name="video" size={48} />
              <h3>{media ? "正在准备播放" : "暂无可播放录像"}</h3>
              {!media && <p>{role === "host" ? "点击「导入录像」，选择已获授权的全场录像。" : "录像由主控导入，播放权限由邀请决定。"}</p>}
            </div>}
          </div>
          {mediaError && <p className="error" role="alert">{mediaError}</p>}
          <div className="timeline">
            <div className="timeline-head">
              <div className="transport" role="group" aria-label="播放控制">
                <button className="icon-button" aria-label="上一帧" title="上一帧（←）" disabled={!metadataReady || !frames.length || locked} onClick={() => step(-1)}><Icon name="previous" /></button>
                <button className="icon-button play" aria-label={replay.playing ? "暂停" : "播放"} title={replay.playing ? "暂停（空格）" : "播放（空格）"} disabled={!streamUrl || locked} onClick={() => void togglePlay()}><Icon name={replay.playing ? "pause" : "play"} size={22} /></button>
                <button className="icon-button" aria-label="下一帧" title="下一帧（→）" disabled={!metadataReady || !frames.length || locked} onClick={() => step(1)}><Icon name="next" /></button>
              </div>
              <select aria-label="播放速度" value={rates.includes(replay.rate) ? replay.rate : sharedPlayback?.rate ?? 1} disabled={!streamUrl || locked} onChange={(event) => {
                const player = video.current;
                if (!player) return;
                const rate = Number(event.target.value) as Rate;
                player.playbackRate = rate;
                void commitPlayback({ position_ms: replay.ms, rate, playing: !player.paused });
              }}>{rates.map((rate) => <option value={rate} key={rate}>{rate}×</option>)}</select>
              {role !== "host" && <button aria-pressed={follow} onClick={() => { setFollow((current) => !current); if (!follow) void refresh(); }}>{follow ? "跟随主控" : "自由回放"}</button>}
              {follow && followPending && <button onClick={() => { void video.current?.play().then(() => setFollowPending(false), () => setFollowPending(true)); }}>启用同步播放</button>}
              {media && <a href="#shot-review">逐拍复盘</a>}
              <span className="timecode" data-testid="timecode">{timecode(now)} / {timecode(media?.duration_ms ?? 0)}</span>
            </div>
            <input className="timeline-track" type="range" aria-label="视频时间轴" min="0" max={Math.max(1, media?.duration_ms ?? 0)} value={now} disabled={!metadataReady || !frames.length || locked} onChange={(event) => seek(Number(event.target.value), undefined, false)} onPointerUp={() => { if (role === "host") void commitPlayback({ position_ms: now, rate: replay.rate, playing: replay.playing }); }} onKeyUp={() => { if (role === "host") void commitPlayback({ position_ms: now, rate: replay.rate, playing: replay.playing }); }} />
            {media && (displayedRallies.length > 0 || notes.length > 0) && <div className="track-layer" aria-label="时间轴标记">{displayedRallies.map((item) => <button key={item.id} style={{ left: `${item.start_ms / media.duration_ms * 100}%` }} title={`回合 ${timecode(item.start_ms)}`} aria-label={`定位回合 ${timecode(item.start_ms)}`} disabled={locked} onClick={() => {setRallyId(item.id); seek(item.start_ms);}} />)}{notes.map((item) => <button className="note-marker" key={item.id} style={{ left: `${item.t_ms / media.duration_ms * 100}%` }} title={item.text} aria-label={`定位批注 ${item.text}`} disabled={locked} onClick={() => seekNote(item)} />)}</div>}
            {media && keyframes.length > 0 && <div className="track-layer keyframe-layer" aria-label="关键帧标记">{keyframes.map((item) => <button key={item.frame_id} style={{ left: `${item.t_ms / media.duration_ms * 100}%` }} title={`关键帧 ${timecode(item.t_ms)} · ${sourceLabel(item.source)}`} aria-label={`定位关键帧 ${timecode(item.t_ms)}`} disabled={locked} onClick={() => { const index = frames.findIndex((frame) => frame.frame_id === item.frame_id); seek(item.t_ms, index >= 0 ? index : undefined); }} />)}</div>}
            {activeFrame && <span className="muted">帧 {activeFrame.frame_index + 1} / {snapshot.frames_count || frames.length} · PTS {activeFrame.pts} × {activeFrame.time_base_num}/{activeFrame.time_base_den}</span>}
            {activeFrame && role !== "viewer" && <div className="actions quick-review" role="group" aria-label="快速标记">
              {role === "host" && <>
                <button disabled={!online} aria-keyshortcuts="I" onClick={() => quick("i")}>起点 I</button>
                <button disabled={!online} aria-keyshortcuts="O" onClick={() => quick("o")}>终点 O</button>
                {boundary && <a href="#rally-tools">{boundary.edge === "start" ? "起" : "止"} {timecode(boundary.ms)} · 核对回合</a>}
              </>}
              <button disabled={!online || locked} aria-keyshortcuts="M" onClick={() => quick("m")}>标拍 M</button>
            </div>}
            {media && shotPins.length>0 && <div className="track-layer shot-pins" aria-label="击球帧标记">
              {shotPins.map(pin=><button key={pin.id} title={"击球 "+timecode(pin.t_ms)} aria-label={"定位击球 "+timecode(pin.t_ms)}
                disabled={locked} style={{left:pin.t_ms/media.duration_ms*100+"%"}} onClick={()=>{
                  video.current?.pause();const index=frames.findIndex(f=>f.frame_id===pin.shot?.frame_id);
                  setRallyId(pin.shot!.rally_id); seek(pin.t_ms,index<0?undefined:index);setShotPin({id:pin.id});
                }}/>)}</div>}
          </div>
        </section>
        {media && <FlightReplay key={media.id} snapshot={snapshot} frame={activeFrame}
          roomId={credentials.room_id} token={token} locked={locked} playing={replay.playing}
          planMount={flightMount} showCourt={() => setMobile("court")}
          showPlayers={snapshot.provenance?.example_id === "rally-19" && tactics.current?.heat
            ? layer => { setCourtLayer(layer); setMobile("court"); } : undefined}
          courtActive={mobile==="court"} showVideo={() => setMobile("video")} overlay={pictureReady && !player?.seeking ? shotOverlay : null}
          jump={(f, id, preserveView) => { if (!preserveView) setMobile("video"); setRallyId(id ?? ""); video.current?.pause(); seek(f.t_ms, f.frame_index); }} />}
        <section className="panel court-panel" aria-labelledby="court-title">
          <div className="panel-heading">
            <h2 id="court-title"><Icon name="court" />球场俯视图</h2>
            <div className="segments" role="group" aria-label="球场图层">
              <button aria-pressed={courtLayer === "observations"} onClick={() => setCourtLayer("observations")}>观测</button>
              <button aria-pressed={courtLayer === "tactics"} onClick={() => setCourtLayer("tactics")}>战术</button>
              {tactics.current?.heat && <button aria-pressed={courtLayer === "heat"} onClick={() => setCourtLayer("heat")}>热图</button>}
            </div>
          </div>
          <div className="court-stage"><CourtTemplate onClick={activeCourtLayer ? (event) => {
            if (event.target !== event.currentTarget) return;
            const rect = event.currentTarget.getBoundingClientRect();
            activeCourtLayer.place([(event.clientX - rect.left) / rect.width * 6.1, (1 - (event.clientY - rect.top) / rect.height) * 13.4]);
          } : undefined}>{activeCourtLayer ? activeCourtLayer.markers : courtLayer === "heat" ? tactics.current?.heat : <><div ref={setLineMount} style={{position:"absolute", inset:0, pointerEvents:"none"}}/><CourtTrail samples={trail} players={snapshot.match.players} currentOnly={projected !== null} />{courtLayer === "observations" && <div className="court-flight" ref={setFlightMount} />}{points.map((sample) => {
            const slot = snapshot.match.players.findIndex(p => p.id === sample.player_id);
            const player = snapshot.match.players[slot];
            const origin = "reviewLabel" in sample ? String(sample.reviewLabel) : sourceLabel(sample.source, true);
            const label = `${slot + 1} ${player?.name} · ${origin}`;
            return <span className="marker player court-player" data-testid="court-player" data-player-id={sample.player_id}
              data-frame-id={activeFrame?.frame_id} data-x={sample.xy_m![0]} data-y={sample.xy_m![1]} data-source={sample.source}
              data-team={player?.team} data-state={sample.state} key={sample.player_id} title={label} aria-label={label}
              style={{...coords([sample.xy_m![0] / 6.1, 1 - sample.xy_m![1] / 13.4]), background:trackingColors[slot]}}>{slot+1}</span>;
          })}</>}</CourtTemplate>
            {courtLayer === "heat" && tactics.current?.heatPicker}
          </div>
          <p className="court-note">{courtLayer === "tactics" ? "假设站位保存到独立战术分支。" : courtLayer === "heat" ? tactics.current?.heatLabel ?? "当前回合没有可用的热图" : calibration ? projected ? "近端在下 · 编号同录像 · 最近 2 秒连续轨迹" : points.length ? "已发布轨迹 · 虚线标记为插值估计" : "当前帧无可用球员站位" : "米制未验证 · 完成下方人工标定后，这里会随录像显示球员站位。"}</p>
          {snapshot.provenance?.example_id === "rally-19" && <div ref={setMotionMount} />}
        </section>
      </div>
      {media && <Shots snapshot={snapshot} frame={activeFrame} roomPath={roomPath} token={token} playing={replay.playing}
        selectedRallyId={rally?.id ?? ""} onSelectRally={setRallyId} markRequest={markRequest} markHint={markHint}
        trackingRevision={[vision.scan?.job.id,vision.scan?.job.status,vision.scan?.tracking?.review_rev].join("/")}
        stream={streamUrl} offset={offset} locked={locked} pin={shotPin}
        overlay={pictureReady && !player?.seeking ? shotOverlay : null} frames={frames}
        pause={()=>{if(video.current && !video.current.paused){video.current.pause();void commitPlayback({position_ms:now,playing:false});}}}
        jump={s=>{setMobile("video");video.current?.pause();seek(s.t_ms,s.frame_index);}}
        jumpFreely={s=>{setFollow(false);setMobile("video");video.current?.pause();seek(s.t_ms,s.frame_index,false);}}
        saveBranch={async b=>(await command("branch.upsert",b.id,b.rev,b)).ok}/>}
      <div className="detail-grid" data-tools-epoch={toolsEpoch}>
        {media && <CourtLines snapshot={snapshot} roomPath={roomPath} token={token} frame={activeFrame} locked={locked}
          playing={replay.playing} jump={locate} showVideo={()=>setMobile("video")} planMount={lineMount} overlay={pictureReady && !player?.seeking ? shotOverlay : null}/>}
        {media && <ShuttleDetection snapshot={snapshot} roomPath={roomPath} token={token} frame={activeFrame} locked={locked}
          playing={replay.playing} jump={locate} tracking={[vision.scan?.job.id,vision.scan?.job.status].join("/")} onMark={(f,hitter) => {
            locate(f);
            setMarkHint({index:f.frame_index,hitter});
            setMarkRequest(n=>n+1);
          }}/>}
        {media && <VisionReview vision={vision} showVideo={()=>setMobile("video")} clean={!!snapshot.provenance?.clean_analysis} lines={snapshot.line_revision ?? 0}
          overlay={pictureReady && !player?.seeking && !replay.playing ? shotOverlay : null} media={media} frame={activeFrame} host={role === "host"} players={snapshot.match.players} seek={(frame) => {
          if (!locked) {video.current?.pause(); seek(frame.t_ms, frame.frame_index);}
        }} onSelect={selectCandidate} onCorrect={() => {
          video.current?.pause();
          if (activeFrame) seek(activeFrame.t_ms, activeFrame.frame_index);
          document.getElementById("frame-corrections")?.focus();
        }} onReview={open => {
          setReviewCandidates(open);
          if (open && activeFrame) {video.current?.pause(); seek(activeFrame.t_ms, activeFrame.frame_index);}
        }} />}
        <RallyTool media={media ?? null} currentMs={now} rallies={displayedRallies} selected={rally} choose={r => setRallyId(r?.id ?? "")}
          boundary={boundary} seek={(ms) => { if (!locked) { video.current?.pause(); seek(ms); } }} edit={role === "host"}
          save={async body => {const result = await transact("/rallies", body); if (result.ok) setBoundary(undefined); return result.ok;}}
          remove={async (id) => (await transact(`/rallies/${encodeURIComponent(id)}`, undefined, "DELETE")).ok} />
        <Annotations notes={notes} currentMs={now} frameId={activeFrame?.frame_id} mediaId={mediaId} credentials={credentials} role={role}
          pinning={pinning} pin={annoPin} setPinning={value => {
            setPinning(value);
            if(value) {
              setMobile("video");
              requestAnimationFrame(()=>video.current?.scrollIntoView({block:"center"}));
            }
          }} clearPin={() => setAnnoPin(null)} seek={seekNote}
          save={async (annotation) => (await command("annotation.upsert", annotation.id, annotation.rev, annotation)).ok} />
        <GeometryTools refHandle={geometry} onVisualUpdate={() => redrawTools((current) => current + 1)} snapshot={snapshot} frame={activeFrame} candidate={candidateOnFrame} transact={transact} editOnVideo={() => {
          setMobile("video");
          if (video.current && !video.current.paused && !locked) {
            video.current.pause();
            if (activeFrame) seek(activeFrame.t_ms, activeFrame.frame_index);
          }
          requestAnimationFrame(() => video.current?.scrollIntoView({block:"center"}));
        }} />
        <Tactics motionMount={motionMount} seekGap={locked ? undefined : (ms) => { video.current?.pause(); seek(ms); }} refHandle={tactics} onVisualUpdate={() => redrawTools((current) => current + 1)} snapshot={snapshot} tMs={now} frameId={activeFrame?.frame_id} rally={rally} token={token} useTactics={() => { setCourtLayer("tactics"); setMobile("court"); }} showHeat={() => { setCourtLayer("heat"); setMobile("court"); }} command={command}
          onReportShot={(shot, destination) => {
            if (locked) setFollow(false);
            setMobile("video");
            video.current?.pause();
            seek(shot.t_ms, shot.frame_index, !locked);
            setShotPin({id:shot.id});
            setRallyId(shot.rally_id);
            requestAnimationFrame(() => document.getElementById(destination === "video" ? "video-title" : "shot-review")?.scrollIntoView({block:"start"}));
          }} />

      </div>
    </main>
  </>;
}

function CourtTrail({ samples, players, currentOnly }: { samples: Sample[]; players: Snapshot["match"]["players"]; currentOnly: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [colors] = useState(courtTrailColors);
  useEffect(() => {
    const layer = canvas.current;
    const ctx = layer?.getContext("2d");
    if (!layer || !ctx) return;
    ctx.clearRect(0, 0, layer.width, layer.height);
    ctx.lineWidth = 3;
    for (const [slot, player] of players.entries()) {
      const track = samples.filter((sample) => sample.player_id === player.id).sort((a, b) => a.t_ms - b.t_ms);
      ctx.strokeStyle = colors[slot];
      for (let index = track.length - 1; index >= 1; index--) {
        const before = track[index - 1];
        const after = track[index];
        const dt = after.t_ms - before.t_ms;
        if (!before.xy_m || !after.xy_m || before.calibration_id !== after.calibration_id || dt <= 0 || dt > 500 ||
            Math.hypot(after.xy_m[0] - before.xy_m[0], after.xy_m[1] - before.xy_m[1]) > 8 * dt / 1000) {
          if (currentOnly) break;
          continue;
        }
        ctx.setLineDash(before.state === "interpolated" || after.state === "interpolated" ? [6, 5] : []);
        ctx.beginPath();
        ctx.moveTo(before.xy_m[0] / 6.1 * layer.width, (1 - before.xy_m[1] / 13.4) * layer.height);
        ctx.lineTo(after.xy_m[0] / 6.1 * layer.width, (1 - after.xy_m[1] / 13.4) * layer.height);
        ctx.stroke();
      }
    }
  }, [players, samples, currentOnly, colors]);
  return <canvas className="court-trail" ref={canvas} width={244} height={536} aria-hidden="true" />;
}

async function transactFromMatch(credentials: Credentials, body: FormData, refresh: () => Promise<void>, toast: (toast: Toast | null) => void) {
  try { await request(`/matches/${encodeURIComponent(credentials.match_id)}/media`, { method: "POST", body, token: credentials.token }); await refresh(); toast(null); return true; }
  catch (error) { toast({ text: error instanceof Error ? error.message : "无法导入录像", error: true }); return false; }
}

function Upload({ submit }: { submit: (body: FormData) => Promise<void> }) {
  const [pending, setPending] = useState(false);
  return <section className="panel detail popup"><h2>导入比赛录像</h2><form className="form-stack" onSubmit={async (event) => {
    event.preventDefault(); const body = new FormData(event.currentTarget); setPending(true);
    try { await submit(body); } finally { setPending(false); }
  }}>
    <label>录像文件<input name="file" type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" required /></label>
    <label>素材来源<input name="source" placeholder="例如 队伍训练自录" required /></label>
    <label>授权范围<input name="rights" placeholder="例如 已获同意，在本房间内复盘" required /></label>
    <label className="inline-check"><input type="checkbox" name="confirm" value="true" required />我已获准在 CourtVision 导入和使用此录像</label>
    <label className="inline-check"><input type="checkbox" name="synthetic" value="true" />此文件是生成的模拟视频</label>
    <div><button className="primary" disabled={pending}>{pending ? "正在上传和读取时间戳…" : "确认导入"}</button></div>
  </form></section>;
}

type Invitation = {token:string; qr?:string};
function Invite({ submit, roomId }: { submit: (body: { role: string; media_access: boolean }) => Promise<Invitation | undefined>; roomId: string }) {
  const [link, setLink] = useState("");
  const [qr, setQr] = useState<string>();
  const local = /^(localhost\.?|127\..*|0\.0\.0\.0|\[::1\])$/i.test(location.hostname);
  const [pending, setPending] = useState(false);
  return <section className="panel detail popup"><h2>邀请队友</h2><form className="form-stack" onSubmit={async (event) => {
    event.preventDefault(); const body = new FormData(event.currentTarget); setPending(true); setLink("");
    try {
      const invitation = await submit({ role: String(body.get("role")), media_access: body.has("media_access") });
      if (invitation) {
        setLink(`${location.origin}${location.pathname}#${new URLSearchParams({ room: roomId, invite: invitation.token })}`);
        setQr(location.pathname === "/" ? invitation.qr : undefined);
      }
    } finally { setPending(false); }
  }}>
    <label>权限<select name="role"><option value="editor">编辑者</option><option value="viewer">观察者</option></select></label>
    <label className="inline-check"><input type="checkbox" name="media_access" />允许受邀者观看原片</label>
    {local ? <div className="muted">
      <strong>仅本机可用</strong> · 此地址只能在这台电脑上打开。
      <details><summary>如何邀请同一局域网的队友</summary>
        <p>仅在受控局域网使用。用 PowerShell 设置 <code>$env:HOST='0.0.0.0'</code> 后运行 <code>npm run dev</code>。
        房主从电脑的局域网地址进入房间，再生成邀请。手机需连接同一网络。请勿公开链接或二维码。</p>
      </details>
    </div> : <p className="muted">仅向受邀队友分享。两台设备需能访问当前地址，原片权限由上方选项单独控制。</p>}
    <div><button disabled={pending}>{pending ? "正在创建邀请…" : "生成邀请"}</button></div>
    {link && <label>邀请链接<input readOnly value={link} onFocus={(event) => event.currentTarget.select()} /></label>}
    {link && qr && !local && <details><summary>显示局域网邀请二维码</summary>
      <img width="220" style={{maxWidth:"100%"}} src={qr} alt="本机生成的房间邀请二维码" />
    </details>}
  </form></section>;
}

function RallyTool({ media, currentMs, rallies, selected, choose, seek, edit, save, remove, boundary }: {
  boundary?: Boundary;
  media: Snapshot["media"]; currentMs: number; rallies: Rally[]; selected: Rally | null;
  choose: (item: Rally | null) => void; seek: (ms: number) => void; edit: boolean;
  save: (body: { id?: string; start_ms: number; end_ms: number }) => Promise<boolean>;
  remove: (id: string) => Promise<boolean>;
}) {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [editing, setEditing] = useState<string>();
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (boundary) (boundary.edge === "start" ? setFrom : setTo)(String(boundary.ms));
  }, [boundary]);
  const overlap = Boolean(from && to && rallies.some((item) => item.id !== editing && Number(from) <= item.end_ms && Number(to) >= item.start_ms));
  return <section id="rally-tools" className="panel detail" aria-label="回合"><h2><Icon name="list" />回合</h2><div className="detail-body">
    {!!rallies.length && <ul className="item-list">{rallies.map((item) => <li className="item-row" key={item.id}><button aria-pressed={selected?.id === item.id} onClick={() => { choose(item); seek(item.start_ms); }}>{timecode(item.start_ms)} – {timecode(item.end_ms)}</button>{edit && <><button onClick={() => { setEditing(item.id); setFrom(String(item.start_ms)); setTo(String(item.end_ms)); }}>编辑</button><button onClick={async () => { if (await remove(item.id) && selected?.id === item.id) choose(null); }}>删除</button></>}</li>)}</ul>}
    {!rallies.length && <p className="muted">尚未标记回合。</p>}
    {selected && <button onClick={() => choose(null)}>取消选择，查看全段</button>}
    {edit && media && <form className="form-stack" onSubmit={async (event) => {
      event.preventDefault(); setPending(true);
      try { if (await save({ id: editing, start_ms: Number(from), end_ms: Number(to) })) { setFrom(""); setTo(""); setEditing(undefined); } }
      finally { setPending(false); }
    }}><div className="field-pair"><label>开始 (ms)<input type="number" min="0" max={media.duration_ms} value={from} required onChange={(event) => setFrom(event.target.value)} /></label><label>结束 (ms)<input type="number" min="0" max={media.duration_ms} value={to} required onChange={(event) => setTo(event.target.value)} /></label></div>
      <div className="actions"><button type="button" onClick={() => setFrom(String(currentMs))}>取当前帧为开始</button><button type="button" onClick={() => setTo(String(currentMs))}>取当前帧为结束</button><button className="primary" disabled={pending || !from || !to || Number(to) <= Number(from)}>{editing ? "更新回合" : "保存回合"}</button>{editing && <button type="button" onClick={() => { setEditing(undefined); setFrom(""); setTo(""); }}>取消编辑</button>}</div>
      {overlap && <p className="muted">这个时间范围与已有回合重叠。</p>}
    </form>}
  </div></section>;
}

function Annotations({ notes, currentMs, frameId, mediaId, credentials, role, pinning, pin, setPinning, clearPin, seek, save }: {
  notes: Annotation[]; currentMs: number; mediaId: string | undefined; credentials: Credentials; role: string;
  pinning: boolean; pin: Pin | null; frameId?: string; setPinning: (pinning: boolean) => void; clearPin: () => void;
  seek: (note: Pick<Annotation,"t_ms"|"frame_id">) => void; save: (body: Annotation) => Promise<boolean>;
}) {
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<Annotation>();
  const [removed, setRemoved] = useState(false);
  const anchor = pin ?? editing ?? {t_ms:currentMs, frame_id:frameId};
  const point = pin?.point ?? (removed ? null : editing?.pixel_norm ?? null);
  function reset(note?: Annotation) {
    setEditing(note); setText(note?.text ?? ""); setRemoved(false); clearPin(); setPinning(false);
  }
  const [pending, setPending] = useState(false);
  const write = role !== "viewer" && Boolean(mediaId);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mediaId || !text.trim()) return;
    setPending(true);
    try {
      if (await save({ id: editing?.id ?? newId(), t_ms: anchor.t_ms, frame_id:anchor.frame_id, media_id: mediaId,
        actor_id: editing?.actor_id ?? credentials.actor_id, text: text.trim(), pixel_norm: point, rev: editing?.rev ?? 0 })) {
        reset();
      }
    } finally { setPending(false); }
  }
  return <section id="notes" className="panel detail" aria-label="批注"><h2><Icon name="pin" />时间点批注</h2><div className="detail-body">
    {notes.length ? <ul className="item-list">{notes.map((item) => <li className="item-row" key={item.id}><button onClick={() => seek(item)}>{timecode(item.t_ms)} · {item.text}</button>{write && (role === "host" || item.actor_id === credentials.actor_id) && <button onClick={() => { reset(item); seek(item); }}>编辑</button>}</li>)}</ul> : <p className="muted">尚无批注。</p>}
    {write && <form className="form-stack" onSubmit={submit}><label>{editing ? `编辑 ${timecode(editing.t_ms)} 的批注` : `当前帧 ${timecode(currentMs)}`}<textarea maxLength={1600} value={text} onChange={(event) => setText(event.target.value)} placeholder="记录站位、轮转或沟通问题" required /></label>
      {point && <p className="muted">保存到标记帧 {timecode(anchor.t_ms)} · 重新选点会更新标记时间</p>}
      <div className="actions">
        <button type="button" aria-pressed={pinning} disabled={!frameId} onClick={() => {
          setPinning(!pinning);
        }}>{pinning ? "请在录像上点选" : point ? "更改画面标记" : "添加画面标记"}</button>
        {point && <><button type="button" onClick={() => seek(anchor)}>回到标记帧</button>
          <button type="button" onClick={() => {clearPin(); setRemoved(true); setPinning(false);}}>清除标记</button></>}
        <button className="primary" disabled={pending || pinning || !text.trim()}>保存批注</button>
        {editing && <button type="button" onClick={() => reset()}>取消编辑</button>}
      </div>
    </form>}
  </div></section>;
}
