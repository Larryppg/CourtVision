// Synthetic geometry only. No images, model results or measured heights.
import test from "node:test";
import assert from "node:assert/strict";
import { drawFlight } from "../../packages/flight/projection.ts";

const views = ["oblique", "net", "top", "reverse"];
const color = "#fc5145";
const start = [0.5, 0.05, 0.17];
const apex = [0.5, 0.5, 0.57];
const end = [0.5, 0.95, 0.15];
const points = [start, apex, end];

// Record only the public drawing operations. The caller owns its DPR transform.
function render(view, ball, path = points, width = 280, height = 160) {
  const marks = [], strokes = [], stack = [];
  let vertices = [], circle, dash = [];
  const ctx = {
    save() { stack.push(dash); },
    restore() { dash = stack.pop(); },
    beginPath() { vertices = []; circle = undefined; },
    moveTo(x, y) { vertices.push([x, y]); },
    lineTo(x, y) { vertices.push([x, y]); },
    arc(x, y, radius) { circle = { x, y, radius }; },
    setLineDash(d) { dash = d; },
    stroke() { strokes.push({ color: this.strokeStyle, dash, vertices }); },
    fill() { if (circle && this.fillStyle === color) marks.push(circle); },
    createLinearGradient() { return { addColorStop() {} }; },
    closePath() {}, fillRect() {}, ellipse() {},
  };
  const split = path.indexOf(ball);
  const scene = { past: path.slice(0, split + 1), future: path.slice(split), ball, contacts: [start, end], color };
  const original = structuredClone(scene);
  drawFlight(ctx, width, height, view, scene);
  assert.deepEqual(scene, original);
  assert.equal(stack.length, 0);
  assert.equal(marks.length, ball ? 1 : 0);
  return { marker: marks[0], strokes };
}

test("all cameras join the colored travel and dashed remainder at the same instant", () => {
  for (const view of views) {
    const { marker, strokes } = render(view, apex);
    const elapsed = strokes.find(s => s.color === color);
    assert.deepEqual(elapsed.dash, []);
    assert.deepEqual(elapsed.vertices.at(-1), [marker.x, marker.y]);
    assert.ok(strokes.some(s => s.dash.length && s.vertices.length === 2 &&
      s.vertices[0][0] === marker.x && s.vertices[0][1] === marker.y && s.vertices[1][0] !== marker.x));
    render(view, null, []);
  }
});

test("the reverse view swaps ends, the overhead view preserves lateral position and ignores height", () => {
  for (const view of views) {
    const first = render(view, start).marker;
    const last = render(view, end).marker;
    assert.equal(last.x > first.x, view !== "reverse");
  }
  const ground = [0.5, 0.5, 0];
  const side = [0.9, 0.5, 0];
  const project = (view, p) => render(view, p, [ground, apex, side]).marker;
  assert.deepEqual(project("top", ground), project("top", apex));
  assert.ok(project("top", side).y > project("top", ground).y);
  assert.ok(project("net", ground).y - project("net", apex).y > 40);
});

test("entire lob fits in compact and enlarged views without occluding the label area", () => {
  const high = [0.2, 0.4, 1.5];
  for (const view of views) {
    for (const [w, h] of [[280, 160], [850, 450]]) {
      for (const p of [start, high, end]) {
        const { x, y, radius } = render(view, p, [start, high, end], w, h).marker;
        assert.ok(x >= radius && x <= w - radius);
        assert.ok(y >= radius + 20 && y <= h - radius);
      }
    }
  }
});
