import { type Point } from "./api";

export const depthLabels = { front: "前场", mid: "中场", back: "后场" };
const laneLabels = { left: "左", center: "中", right: "右" };
export const zones = Object.keys(depthLabels).flatMap(d => Object.keys(laneLabels).map(l => d + "-" + l));
export function zoneName(zone?: string | null) {
  if (!zone) return "未知";
  const [d,l] = zone.split("-");
  return (depthLabels[d as keyof typeof depthLabels] ?? d) + (laneLabels[l as keyof typeof laneLabels] ?? l);
}
export const outcomes: Record<string,string> = {won:"得分", lost:"丢分", saved:"成功救回"};
export interface ShotPosition {
  player_id: string; team: string; xy_m: Point | null; zone: string | null; source: string; state: string;
  foot_px:Point|null;zone_source:string|null;
}
export interface BallMark { frame_id:string;pixel:Point;t_ms?:number;frame_index?:number;source?:"manual" }
export interface ShotAction { id:string;shot_id:string;actor_id:string;text:string;rev:number }
export interface Shot {
  id:string; rev:number; actor_id:string; rally_id:string; frame_id:string; media_id:string; t_ms:number;
  frame_index:number; pts:number; time_base_num:number; time_base_den:number;
  hitter_id:string|null; hitting_team:string|null; hitter_confirmed:boolean; stroke:string|null;
  landing_zone:string|null; outcome:string|null; outcome_team?:string|null; note:string; adjustment:string;
  zones:Record<string,string>; near_team:string; positions:ShotPosition[];ball_marks?:BallMark[];actions?:ShotAction[];
}
export function outcomeText(s:Shot) {
  if(!s.outcome)return "结果待记";
  const team=s.outcome_team===undefined?s.hitting_team:s.outcome_team;
  return (team?team+" 队":"队伍未知")+" · "+(outcomes[s.outcome] ?? s.outcome);
}
export interface ShotBook {shots:Shot[]; sides:Record<string,{near_team:string;rev:number}>}
export interface Matches {
  source:Shot; matches:{shot:Shot;score:number;reasons:string[];values?:{team?:string;hitter_depth?:string;pair_zones?:string[]}}[];
  insufficient:{shot:Shot;missing:string[]}[]; source_missing:string[];
}
export function zonePoint(zone:string, near:boolean):Point | null {
  if (!zones.includes(zone)) return null;
  const [depth,lane] = zone.split("-");
  const x = (["left","center","right"].indexOf(lane)+.5)/3;
  const y = .5+(["front","mid","back"].indexOf(depth)+.5)/6;
  return near ? [x,y] : [1-x,1-y];
}
export function sourceName(source:string) {
  return ({manual_zone:"人工分区",manual:"人工",model:"模型观测",reviewed_model:"人工复核模型",interpolated:"插值",missing:"缺失",unknown:"未知",published:"已发布轨迹"} as Record<string,string>)[source] ?? source;
}
