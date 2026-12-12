import type { FlightScene, Point3 } from "../../packages/flight/projection";

// Authored doubles exercise, independent of rooms, footage and model outputs.
// Use the renderer's normalized coordinates, with the blue team at the near end.
export const players = ["A1", "A2", "B1", "B2"];
type Position = [number, number];
type Pose = { time: number; stroke: string; ball: Point3; feet: Position[] };
const poses: Pose[] = [
  { time: 0,     stroke: "A1 发球",   ball: [.61,.34,.16], feet: [[.61,.30],[.34,.14],[.34,.69],[.64,.84]] },
  { time: .74,   stroke: "B1 挑球",   ball: [.31,.63,.24], feet: [[.53,.32],[.32,.15],[.35,.67],[.67,.84]] },
  { time: 2.16,  stroke: "A2 杀球",   ball: [.13,.08,.41], feet: [[.43,.36],[.20,.09],[.23,.74],[.72,.73]] },
  { time: 2.87,  stroke: "B1 挡网",   ball: [.12,.72,.16], feet: [[.38,.37],[.25,.14],[.21,.76],[.66,.74]] },
  { time: 3.62,  stroke: "A1 挑球",   ball: [.19,.43,.22], feet: [[.25,.40],[.37,.18],[.28,.70],[.63,.80]] },
  { time: 5.06,  stroke: "B2 吊球",   ball: [.85,.91,.42], feet: [[.68,.24],[.29,.23],[.54,.65],[.78,.90]] },
  { time: 6.04,  stroke: "A1 勾对角", ball: [.84,.42,.16], feet: [[.78,.37],[.39,.20],[.58,.63],[.68,.83]] },
  { time: 6.92,  stroke: "B1 挑球",   ball: [.27,.58,.17], feet: [[.58,.36],[.32,.17],[.32,.62],[.61,.79]] },
  { time: 8.38,  stroke: "A2 杀球",   ball: [.14,.07,.43], feet: [[.44,.35],[.20,.08],[.27,.75],[.68,.73]] },
  { time: 9.14,  stroke: "B2 挡网",   ball: [.81,.70,.18], feet: [[.54,.34],[.31,.13],[.32,.72],[.72,.74]] },
  { time: 10.06, stroke: "A1 扑球",   ball: [.71,.45,.34], feet: [[.65,.40],[.40,.22],[.33,.70],[.68,.67]] },
  { time: 10.56, stroke: "",          ball: [.53,.77,0],   feet: [[.60,.39],[.43,.24],[.39,.72],[.65,.69]] },
];
export const duration = poses.at(-1)!.time;
export const strokes = poses.slice(0, -1);

function interval(time: number) {
  const index = Math.max(0, strokes.findLastIndex(pose => pose.time <= time));
  const start = poses[index], end = poses[index + 1];
  const seconds = end.time - start.time;
  const progress = Math.max(0, Math.min(1, (time - start.time) / seconds));
  return { index, start, end, seconds, progress };
}

export function position(player: number, time: number): Position {
  const { start, end, progress } = interval(time);
  const [x, y] = start.feet[player], [toX, toY] = end.feet[player];
  const ease = progress * progress * (3 - 2 * progress);
  return [x + (toX - x) * ease, y + (toY - y) * ease];
}

export function sample(time: number) {
  const { index, start, end, seconds, progress } = interval(time);
  function point(t: number): Point3 {
    const [x, y, z] = start.ball, [toX, toY, toZ] = end.ball;
    const travel = t * (1.38 - .38 * t); // Decelerate along the court.
    const arc = .8 * seconds ** 2 * t * (1 - t);
    return [x + (toX - x) * travel, y + (toY - y) * travel, z + (toZ - z) * t + arc];
  }
  const ball = point(progress);
  const scene: FlightScene = {
    past: Array.from({ length: 25 }, (_, i) => point(progress * i / 24)),
    future: Array.from({ length: 25 }, (_, i) => point(progress + (1 - progress) * i / 24)),
    ball, contacts: [start.ball, end.ball], color: "#e3ff48",
  };
  return { index, scene, ball };
}
