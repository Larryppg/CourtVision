import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { drawFlight, type FlightScene, type View } from "../../packages/flight/projection";
import { duration, players, position, sample, strokes } from "./demo-scenario";
import { Icon } from "./icons";
import { trackingColors } from "./playerColors";
import "./workspace.css";
import "./demo-replay.css";

const views = { oblique: "斜上方", net: "网边", top: "正上方", reverse: "反向斜视" };

function Camera({ view, scene, expanded, toggle }: {
  view: View; scene: FlightScene; expanded: boolean; toggle: () => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize(entry.contentRect));
    observer.observe(canvas.current!);
    return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    const node = canvas.current!;
    const ctx = node.getContext("2d");
    if (!ctx || !size.width || !size.height) return;
    const scale = Math.min(2, window.devicePixelRatio);
    const width = Math.round(size.width * scale), height = Math.round(size.height * scale);
    if (node.width !== width) node.width = width;
    if (node.height !== height) node.height = height;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    drawFlight(ctx, size.width, size.height, view, scene);
  }, [view, scene, size]);
  return <button className="demo-camera" aria-label={expanded ? "恢复四视角" : "放大" + views[view]} onClick={toggle}>
    <canvas ref={canvas} data-view={view} aria-label={views[view] + "球路"} />
    <span>{views[view]}</span>
    <span>{expanded ? "恢复四视角" : <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M2 6V2h4m4 0h4v4m0 4v4h-4m-4 0H2v-4" fill="none" stroke="currentColor" strokeWidth="1.6" />
    </svg>}</span>
  </button>;
}

// Sample the entire exercise at equal time intervals. Smooth the dwell counts
// in court coordinates so the colors do not depend on playback rate or seeking.
function Heat({ player }: { player: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useLayoutEffect(() => {
    const ctx = canvas.current!.getContext("2d");
    if (!ctx) return;
    const density = new Float32Array(100 * 220);
    let peak = 0;
    for (let t = 0; t < duration; t += .05) {
      const [u, v] = position(player, t);
      const cx = u * 100, cy = (1 - v) * 220;
      for (let y = Math.max(0, Math.floor(cy - 24)); y < Math.min(220, cy + 24); y++) {
        for (let x = Math.max(0, Math.floor(cx - 24)); x < Math.min(100, cx + 24); x++) {
          const d2 = (x - cx) ** 2 + (y - cy) ** 2;
          const value = density[y * 100 + x] += Math.exp(-d2 / 128);
          peak = Math.max(peak, value);
        }
      }
    }
    const image = ctx.createImageData(100, 220);
    density.forEach((value, i) => {
      const f = value / peak;
      // Teal through yellow to orange. The scale is relative to this player.
      image.data[i * 4] = 510 * f;
      image.data[i * 4 + 1] = 220 - 250 * Math.max(0, f - .5);
      image.data[i * 4 + 2] = Math.max(36, 185 - 305 * f);
      image.data[i * 4 + 3] = Math.min(228, f * 680);
    });
    ctx.putImageData(image, 0, 0);
  }, [player]);
  return <canvas ref={canvas} width="100" height="220" aria-label={players[player] + " 全回合驻留热区"} />;
}

function courtPoint([x, y]: number[]) {
  return [100 * x, 220 * (1 - y)];
}

function Tracking({ time, scene }: { time: number; scene: FlightScene }) {
  const [selected, setSelected] = useState(0);
  const [bx, by] = courtPoint(scene.ball!);
  return <section className="panel demo-tracking">
    <div className="panel-heading"><h2><Icon name="people" />人物追踪</h2><span className="muted">最近 2 秒尾迹</span></div>
    <div className="demo-map">
      <div className="demo-floor">
        <Heat player={selected} />
        <svg viewBox="0 0 100 220" role="img" aria-label="四人走位与个人热区">
          <path d="M7.54 0v220M92.46 0v220M0 12.48h100M0 77.5h100M0 142.5h100M0 207.52h100M50 0v77.5M50 142.5V220"
            stroke="var(--court-edge)" strokeOpacity=".66" strokeWidth=".56" fill="none" />
          <path d="M-4 110h108" stroke="white" strokeWidth=".85" strokeDasharray="2 1.5" />
          <polyline fill="none" points={scene.future.map(courtPoint).join(" ")} stroke="white" strokeWidth=".9" strokeDasharray="2 1.8" />
          <polyline fill="none" points={scene.past.map(courtPoint).join(" ")} stroke={scene.color} strokeWidth="1.35" />
          {players.map((name, player) => {
            const [x, y] = courtPoint(position(player, time));
            const trail = Array.from({ length: 31 }, (_, i) => courtPoint(position(player, time - 2 + i / 15)));
            return <g key={name} fill={trackingColors[player]}>
              <polyline fill="none" points={trail.join(" ")} stroke={trackingColors[player]} strokeWidth="1.25" strokeLinecap="round" />
              {player === selected && <circle cx={x} cy={y} r="8.3" stroke="white" strokeWidth=".75" fill="none" />}
              <circle cx={x} cy={y} r="6.3" stroke="#102825" strokeWidth=".8" />
              <text x={x} y={y + 1.65} fill="#102020" textAnchor="middle" fontSize="5" fontWeight="750">{name}</text>
            </g>;
          })}
          <circle cx={bx} cy={by} r="2.2" fill={scene.color} stroke="#102825" strokeWidth=".7" />
        </svg>
      </div>
    </div>
    <div className="demo-heat">
      <h3>个人热区</h3><span>全回合驻留时长</span>
      <div className="segments" role="group" aria-label="热区球员">
        {players.map((name, i) => <button key={name} onClick={() => setSelected(i)} aria-pressed={selected === i}>
          <i style={{ backgroundColor: trackingColors[i] }} />{name}
        </button>)}
      </div>
      <div className="demo-legend">短<span />长</div>
    </div>
  </section>;
}

export function DemoReplay({ onClose }: { onClose?: () => void }) {
  const [time, setTime] = useState(1.6);
  const [playing, setPlaying] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [speed, setSpeed] = useState(.5);
  const [view, setView] = useState<View | null>(null);
  const { index, scene } = sample(time);
  useEffect(() => {
    if (!playing) return;
    let previous = performance.now(), id: number;
    function advance(now: number) {
      const elapsed = Math.min(100, Math.max(0, now - previous)) * speed / 1000;
      previous = now;
      setTime(t => (t + elapsed) % duration);
      id = requestAnimationFrame(advance);
    }
    id = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(id);
  }, [playing, speed]);

  function seek(next: number) {
    setPlaying(false);
    setTime(next);
  }
  function selectShot(next: number) {
    seek((strokes[next].time + (strokes[next + 1]?.time ?? duration)) / 2);
  }
  return <main className="demo-replay" aria-label="内置模拟示例">
    <header className="topbar">
      <span className="brand"><span className="brand-mark" aria-hidden="true" />CourtVision</span>
      <h1>双打回放</h1>
      <span className="demo-note">内置模拟示例 · 非自动识别结果</span>
      {onClose && <button className="with-icon" onClick={onClose}><Icon name="arrow" size={17} />返回首页</button>}
    </header>
    <div className="demo-layout">
      <section className="panel demo-flight">
        <div className="panel-heading">
          <h2><Icon name="court" />四视角球路</h2>
          <span>第 {index + 1} / {strokes.length} 拍 · {strokes[index].stroke}</span>
        </div>
        <div className="demo-angles">
          {(view ? [view] : Object.keys(views) as View[]).map(angle =>
            <Camera key={angle} view={angle} scene={scene} expanded={view !== null} toggle={() => setView(view ? null : angle)} />
          )}
        </div>
        <div className="demo-hint"><span>实线为已飞过的球路，虚线为后续球路</span><span>点击视角切换大小</span></div>
        <div className="demo-controls">
          <button className="icon-button" aria-label="上一拍" disabled={!index} onClick={() => selectShot(index - 1)}><Icon name="previous" /></button>
          <button className="icon-button primary" aria-label={playing ? "暂停" : "播放"} onClick={() => setPlaying(!playing)}>
            <Icon name={playing ? "pause" : "play"} />
          </button>
          <button className="icon-button" aria-label="下一拍" disabled={index === strokes.length - 1} onClick={() => selectShot(index + 1)}><Icon name="next" /></button>
          <input aria-label="回放进度" type="range" min={0} max={duration} step={.01} value={time} onChange={e => seek(e.currentTarget.valueAsNumber)} />
          <span>{time.toFixed(2)} / {duration} 秒</span>
          <select aria-label="回放速度" value={speed} onChange={e => setSpeed(Number(e.target.value))}>
            <option value={.25}>0.25×</option><option value={.5}>0.5×</option><option value={1}>1×</option>
          </select>
        </div>
      </section>
      <Tracking time={time} scene={scene} />
    </div>
  </main>;
}
