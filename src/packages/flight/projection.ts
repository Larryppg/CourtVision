/** Normalized estimate: x across, y from near to far baseline, z in court widths. */
export type Point3 = [number, number, number];
export type View = "oblique" | "net" | "top" | "reverse";
export type FlightScene = {
  past: Point3[];
  future: Point3[];
  ball: Point3 | null;
  contacts: Point3[];
  color: string;
};

type Pixel = [number, number];
const lengthRatio = 13.4 / 6.1;
const poses: Record<View, [number, number]> = {
  // Azimuth about the net center, elevation above the court.
  oblique: [-21, 36], net: [0, 9], top: [0, 90], reverse: [201, 36],
};
const court: Point3[] = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]];
const apron: Point3[] = [[-.09, -.04, 0], [1.09, -.04, 0], [1.09, 1.04, 0], [-.09, 1.04, 0]];
const ground = ([x, y]: Point3): Point3 => [x, y, 0];

function camera(view: View, width: number, height: number, scene: FlightScene) {
  const [azimuth, elevation] = poses[view].map(angle => angle * Math.PI / 180);
  const sa = Math.sin(azimuth), ca = Math.cos(azimuth);
  const se = Math.sin(elevation), ce = Math.cos(elevation);
  function project([x, y, z]: Point3): Pixel {
    const lateral = x - .5, longitudinal = (y - .5) * lengthRatio;
    if (view === "top") return [longitudinal, lateral]; // orthographic plan
    const depth = -ca * lateral + sa * longitudinal;
    const perspective = 1 / (1 + (ce * depth - se * z) / 5);
    return [(sa * lateral + ca * longitudinal) * perspective, -(se * depth + ce * z) * perspective];
  }

  // Frame the whole stroke, independent of the playback cursor. Allow extra
  // headroom for a high clear, with a fixed strip reserved for caller labels.
  let left = 0, right = 0, top = 0, bottom = 0;
  function include(point: Point3) {
    const [x, y] = project(point);
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
  }
  apron.forEach(include);
  include([.5, .5, .7]);
  scene.contacts.forEach(point => include(ground(point)));
  scene.past.forEach(include);
  scene.future.forEach(include);
  if (scene.ball) include(scene.ball);
  const header = Math.min(20, .15 * height);
  const padding = Math.min(width, height) * .055;
  const scale = Math.min((width - 2 * padding) / (right - left), (height - header - 2 * padding) / (bottom - top));
  const cx = (width - scale * (left + right)) / 2;
  const cy = (height + header - scale * (top + bottom)) / 2;
  function screen(point: Point3): Pixel {
    const [x, y] = project(point);
    return [cx + scale * x, cy + scale * y];
  }
  return { screen, scale, elevation: se };
}

/** Draw in CSS pixels. The caller sets the backing-store size and DPR transform. */
export function drawFlight(ctx: CanvasRenderingContext2D, width: number, height: number, view: View, scene: FlightScene) {
  if (width <= 0 || height <= 0) return;
  const { screen, scale, elevation } = camera(view, width, height, scene);
  const unit = Math.max(.9, Math.min(2.2, scale / 115));
  function trace(points: Point3[]) {
    ctx.beginPath();
    ctx.moveTo(...screen(points[0]));
    for (let i = 1; i < points.length; i++) ctx.lineTo(...screen(points[i]));
  }
  function fill(points: Point3[], paint: string | CanvasGradient) {
    trace(points);
    ctx.closePath();
    ctx.fillStyle = paint;
    ctx.fill();
  }
  function stroke(paint: string, thickness: number) {
    ctx.strokeStyle = paint;
    ctx.lineWidth = thickness * unit;
    ctx.stroke();
  }
  function dot([x, y]: Pixel, radius: number, paint: string) {
    ctx.beginPath();
    ctx.arc(x, y, radius * unit, 0, 2 * Math.PI);
    ctx.fillStyle = paint;
    ctx.fill();
  }
  function gradient(a: string, b: string) {
    const paint = ctx.createLinearGradient(0, 0, 0, height);
    paint.addColorStop(0, a);
    paint.addColorStop(1, b);
    return paint;
  }

  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.setLineDash([]);
  ctx.fillStyle = gradient("#1b211f", "#101214");
  ctx.fillRect(0, 0, width, height);
  fill(apron, gradient("#1c392f", "#152d27"));
  stroke("#a3b9ad49", .8);
  fill(court, gradient("#20453b", "#29584a"));
  stroke("#dce5dd", 1.15);

  // Badminton doubles markings: the center lines stop at the short service lines.
  ctx.beginPath();
  function line(a: Point3, b: Point3) {
    ctx.moveTo(...screen(a));
    ctx.lineTo(...screen(b));
  }
  for (const side of [0, 1]) {
    const sign = side === 0 ? 1 : -1;
    const singles = side + sign * .46 / 6.1;
    const short = side + sign * 4.72 / 13.4;
    const long = side + sign * .76 / 13.4;
    line([singles, 0, 0], [singles, 1, 0]);
    line([0, short, 0], [1, short, 0]);
    line([0, long, 0], [1, long, 0]);
    line([.5, side, 0], [.5, short, 0]);
  }
  stroke("#a3b9ad", .8);

  if (view !== "top" && scene.past.length > 1) {
    trace(scene.past.map(ground));
    stroke("#031a2a75", 1.35);
  }
  for (const point of scene.contacts) {
    dot(screen(ground(point)), 1.85, "#f3fcff");
    stroke("#082832a8", .6);
  }

  // Badminton mesh hangs above the ground. End-on the net becomes a single post.
  const feet: Point3[] = [[0, .5, 0], [1, .5, 0]];
  const tape: Point3[] = [[0, .5, .254], [.5, .5, .25], [1, .5, .254]];
  if (view === "oblique" || view === "reverse") {
    fill([[0, .5, .126], [1, .5, .126], tape[2], tape[1], tape[0]], "#031424ac");
    ctx.beginPath();
    for (let i = 1; i < 20; i++) line([i / 20, .5, .126], [i / 20, .5, .25]);
    for (let i = 4; i < 8; i++) line([0, .5, i / 32], [1, .5, i / 32]);
    stroke("#a0dcdd66", .55);
  }
  for (const side of [0, 1]) {
    trace([feet[side], tape[2 * side]]);
    stroke("#041a29", 3.2);
    stroke("#91c1cb", .9);
  }
  trace(tape);
  stroke("#072b3a", 3.2);
  stroke("#e6fcfa", 1.55);

  if (scene.ball && view !== "top") {
    const base = ground(scene.ball);
    const [x, y] = screen(base);
    ctx.beginPath();
    ctx.ellipse(x, y, 5.4 * unit, 5.4 * unit * Math.max(.32, elevation), 0, 0, 2 * Math.PI);
    ctx.fillStyle = "#04172299";
    ctx.fill();
    ctx.setLineDash([unit, 3 * unit]);
    trace([base, scene.ball]);
    stroke("#f4fcff77", .85);
    ctx.setLineDash([]);
  }
  if (scene.future.length > 1) {
    trace(scene.future);
    ctx.setLineDash([2.4 * unit, 3.8 * unit]);
    stroke("#051b2677", 2.6);
    stroke("#dce5ddcf", 1.3);
    ctx.setLineDash([]);
  }
  if (scene.past.length > 1) {
    trace(scene.past);
    stroke("#0316268f", 3.8);
    stroke(scene.color, 2.25);
  }
  if (scene.ball) {
    const center = screen(scene.ball);
    ctx.shadowColor = scene.color;
    ctx.shadowBlur = 3 * unit;
    dot(center, 6.1, "#ffffff3d");
    ctx.shadowBlur = 0;
    stroke("#e8fcffbf", .85);
    dot(center, 4.7, scene.color);
    stroke("#081c23", 1.15);
  }
  ctx.restore();
}
