export type Role = "host" | "editor" | "viewer";
export type Point = [number, number];
export type Rate = 0.25 | 0.5 | 1 | 1.5 | 2;

export interface Credentials {
  room_id: string;
  match_id: string;
  actor_id: string;
  token: string;
  role: Role;
}

export interface Player { id: string; name: string; team: "A" | "B" }
export interface Frame {
  frame_id: string; frame_index: number; t_ms: number;
  pts: number; time_base_num: number; time_base_den: number;
}
export interface Media {
  id: string; duration_ms: number; width_px: number; height_px: number;
  license_state: "authorized" | "synthetic";
}
export interface Rally { id: string; start_ms: number; end_ms: number; media_id: string }
export interface Annotation {
  frame_id?: string;
  id: string; media_id: string; actor_id: string; t_ms: number;
  text: string; pixel_norm: Point | null; rev: number;
  shot?: {frame_id:string;rally_id:string};
  shot_ref?:string;
}
export interface Position {
  player_id: string; xy_m: Point; source: "hypothesis" | "actual_reference";
}
export interface Branch {
  frame_id?: string;
  shot_ref?: string; shot_frame_id?: string; rally_id?: string;
  id: string; match_id: string; reference_revision: string | null;
  t_ms: number; positions: Position[]; speed_m_s: number; window_s: number;
  half: "near" | "far"; rev: number; state: "SAVED" | "DRAFT" | "ARCHIVED";
}
export interface Playback { position_ms: number; rate: Rate; playing: boolean; rev: number }
export interface Calibration { H: number[][] | null; id: string; state: string; start_ms: number; end_ms: number; p95_m: number | null }
export interface Sample {
  t_ms: number; player_id: string; xy_m: Point | null; state: string; source: string;
  calibration_id: string | null; observation_ids: string[];
}
export interface Revision { id: string; samples: Sample[]; rev: number }
export interface Observation {
  id: string; frame_id: string; player_id: string | null; foot_px: Point | null;
  t_ms: number; state: string; source: string;
}
export interface Snapshot {
  ball_track_revision?: number;
  contact_revision?: number;
  line_revision?: number;
  rally_sides?:Record<string,{near_team:string;rev:number}>;
  provenance?: { example_id?: string; clean_analysis?: boolean } | null;
  match: { id: string; name: string; players: Player[] };
  role: Role; actor_id: string;
  room: { seq: number; playback: Playback; revision: Revision | null; branches: Branch[]; annotations: Annotation[] };
  media: Media | null; rallies: Rally[]; frames_count: number; server_epoch_ms: number;
  calibration: Calibration | null; calibrations?: Calibration[]; observations: Observation[];
}

export function activeCalibration(snapshot: Snapshot, tMs: number, calibrationId?: string | null) {
  const entries = snapshot.calibrations ?? (snapshot.calibration ? [snapshot.calibration] : []);
  return entries.findLast((entry) => entry.state === "ACCEPTED" && entry.start_ms <= tMs && tMs <= entry.end_ms
    && (calibrationId === undefined || calibrationId === entry.id));
}

export function sourceLabel(source: string, confirmed = false) {
  switch (source) {
    case "manual": return confirmed ? "人工确认" : "人工候选";
    case "model": return confirmed ? "模型 · 已确认" : "模型候选";
    case "import": return confirmed ? "导入 · 已确认" : "导入候选";
    case "interpolated": return "插值估计";
    case "simulated": return "模拟";
    default: return "来源未标明";
  }
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

export async function request<T>(path: string, options: { method?: string; body?: unknown; token?: string; signal?: AbortSignal } = {}) {
  const headers = new Headers();
  let body: BodyInit | undefined;
  if (options.token) headers.set("Authorization", `Bearer ${options.token}`);
  if (options.body instanceof FormData) body = options.body;
  else if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }
  const response = await fetch(`/api/v1${path}`, { method: options.method, body, headers, signal: options.signal, cache: "no-store" });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(data?.message ?? `服务请求失败 (${response.status})`, response.status);
  return data as T;
}

export function newId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function timecode(ms: number) {
  const total = Math.round(Math.max(0, ms));
  const m = Math.floor(total / 60000);
  const s = Math.floor(total / 1000) % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(total % 1000).padStart(3, "0")}`;
}

export function frameTime(frame: Frame, first: Frame) {
  return (frame.pts - first.pts) * frame.time_base_num / frame.time_base_den;
}

export function nearestFrame(frames: Frame[], seconds: number) {
  if (!frames.length) return 0;
  let low = 0;
  let high = frames.length - 1;
  while (low < high) {
    const mid = (low + high) >>> 1;
    if (frameTime(frames[mid], frames[0]) < seconds) low = mid + 1;
    else high = mid;
  }
  if (low > 0 && seconds - frameTime(frames[low - 1], frames[0]) <= frameTime(frames[low], frames[0]) - seconds) return low - 1;
  return low;
}

export const roles: Record<Role, string> = { host: "主控", editor: "编辑者", viewer: "观察者" };
