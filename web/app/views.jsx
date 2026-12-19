import { useState, useRef, useId } from "react";
import {
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  Scan,
  Activity,
  ArrowDownRight,
  ChevronDown,
} from "lucide-react";

export const number = (n) =>
  Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 });
export const score = (n) => n?.toFixed(4) ?? "—";
export const tones = ["#43e3be", "#b299ff"];
export function IconButton({ title, children, ...attrs }) {
  return (
    <button
      type="button"
      className="icon"
      aria-label={title}
      title={title}
      {...attrs}
    >
      {children}
    </button>
  );
}
export function Select({ children, ...attrs }) {
  return (
    <div className="select">
      <select {...attrs}>{children}</select>
      <ChevronDown size={15} />
    </div>
  );
}
const ramps = [
  "#142e45",
  "#1c5372",
  "#208f9b",
  "#55c692",
  "#dfbe52",
  "#f38349",
  "#df4e66",
];
export function HeatKey({ max, layer }) {
  return (
    <div className="heatkey">
      {layer === "fill" ? "Cell area" : "Routing demand"} <span>0</span>
      <i
        style={{ background: "linear-gradient(90deg," + ramps.join(",") + ")" }}
      />
      <span>
        {layer === "fill" ? number(max * 100) + "%" : max.toPrecision(3)}
      </span>
    </div>
  );
}
function Die({
  c,
  result,
  layer,
  links,
  labels,
  max,
  hover,
  setHover,
  select,
  slot,
  large,
}) {
  const id = useId().replaceAll(":", ""),
    [view, set] = useState([0, 0, 1]),
    drag = useRef(null);
  const [left, top, z] = view;
  const side = Math.max(c.width, c.height),
    scale = 400 / side;
  const w = c.width * scale,
    h = c.height * scale,
    x0 = (440 - w) / 2,
    y0 = (440 - h) / 2;
  const x = (v) => x0 + v * scale,
    y = (v) => y0 + h - v * scale;
  const clamp = (v, s) => Math.max(0, Math.min(440 - 440 / s, v));
  const zoom = (delta) => {
    const next = Math.max(1, Math.min(z * delta, 6));
    set([
      clamp(left + 220 / z - 220 / next, next),
      clamp(top + 220 / z - 220 / next, next),
      next,
    ]);
  };
  const positions = result.positions,
    indices = new Map(c.macros.map((m, i) => [m.name, i]));
  const active = c.macros[hover]?.name,
    near = new Set([active]);
  const wires = [];
  if (links || active)
    c.nets.forEach((net, i) => {
      if (active && !net.pins.some((p) => p.macro === active)) return;
      let pts = net.pins.map((p) => {
        const [a, b] = positions[indices.get(p.macro)];
        if (active) near.add(p.macro);
        return [x(a + p.dx), y(b + p.dy)];
      });
      const mx = pts.reduce((s, p) => s + p[0], 0) / pts.length,
        my = pts.reduce((s, p) => s + p[1], 0) / pts.length;
      wires.push(
        <path
          key={i}
          d={pts
            .map(([u, v]) => "M" + u + " " + v + "L" + mx + " " + my)
            .join(" ")}
          fill="none"
          stroke="currentColor"
          strokeOpacity={active ? 0.94 : Math.min(0.45, 37 / c.nets.length)}
          strokeWidth={active ? 1.45 : 0.82}
        />,
      );
    });
  return (
    <div className={"board " + (large ? "big" : "")}>
      <svg
        className="die"
        viewBox={[left, top, 440 / z, 440 / z].join(" ")}
        style={{
          cursor: z > 1 ? "grab" : undefined,
          touchAction: z > 1 ? "none" : "pan-y",
        }}
        role="group"
        aria-label={"Floorplan " + (slot ? "B" : "A")}
        onPointerDown={(e) => {
          if (z > 1) {
            drag.current = [e.clientX, e.clientY, left, top];
            if (e.target.tagName !== "rect")
              e.currentTarget.setPointerCapture(e.pointerId);
          }
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
        onPointerMove={(e) => {
          if (drag.current && e.buttons) {
            let [u, v, l, t] = drag.current;
            let f = 440 / e.currentTarget.getBoundingClientRect().width / z;
            set([
              clamp(l + (u - e.clientX) * f, z),
              clamp(t + (v - e.clientY) * f, z),
            ]);
          }
        }}
        onMouseLeave={() => setHover(null)}
      >
        <defs>
          <pattern
            id={"p" + id}
            width="10"
            height="10"
            patternUnits="userSpaceOnUse"
          >
            <path
              d="M0 10V0H10"
              fill="none"
              stroke="#23303b"
              strokeWidth=".65"
            />
          </pattern>
          <pattern
            id={"g" + id}
            width="50"
            height="50"
            patternUnits="userSpaceOnUse"
            x={x0}
            y={y0}
          >
            <path d="M0 50V0H50" fill="none" stroke="#314150" strokeWidth="1" />
          </pattern>
          <linearGradient id={"b" + id} x1="0" y1="0" x2="1" y2="1">
            <stop stopColor="currentColor" stopOpacity=".85" />
            <stop offset="1" stopColor="currentColor" stopOpacity=".43" />
          </linearGradient>
        </defs>
        <rect x={x0} y={y0} width={w} height={h} fill={"url(#p" + id + ")"} />
        <rect
          x={x0}
          y={y0}
          width={w}
          height={h}
          fill={"url(#g" + id + ")"}
          stroke="#465563"
          strokeWidth=".9"
        />
        {layer !== "placement" &&
          result[layer].map((v, i) => (
            <rect
              key={i}
              x={x0 + ((i % 6) * w) / 6}
              y={y0 + ((5 - Math.floor(i / 6)) * h) / 6}
              width={w / 6}
              height={h / 6}
              fill={ramps[Math.min(6, Math.floor((7 * v) / (max || 1)))]}
              fillOpacity=".92"
              stroke="#08131d"
              strokeWidth=".55"
            >
              <title>
                {layer === "fill"
                  ? number(100 * v) + "% fill"
                  : v.toPrecision(4) + " demand"}
              </title>
            </rect>
          ))}
        {[
          [x0, y0, 1, 1],
          [x0 + w, y0, -1, 1],
          [x0, y0 + h, 1, -1],
          [x0 + w, y0 + h, -1, -1],
        ].map(([a, b, u, v], i) => (
          <path
            key={i}
            d={"M" + (a + u * 9) + " " + b + "H" + a + "V" + (b + v * 9)}
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
          />
        ))}
        <g pointerEvents="none">{wires}</g>
        {c.macros.map((m, i) => {
          const [a, b] = positions[i],
            mw = m.width * scale,
            mh = m.height * scale,
            dim = active && !near.has(m.name),
            hot = i === hover;
          return (
            <g
              key={m.name}
              opacity={dim ? 0.36 : 1}
              transform={"translate(" + x(a) + " " + y(b + m.height) + ")"}
              className="cell"
              onMouseEnter={() => setHover(i)}
              onClick={() => select(slot, i)}
              role="button"
              aria-label={"Inspect " + m.name + " in " + (slot ? "B" : "A")}
              tabIndex={0}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              onKeyDown={(e) => {
                if (e.key === "Enter") select(slot, i);
              }}
            >
              <title>
                {m.name +
                  " · (" +
                  a +
                  ", " +
                  b +
                  ") · " +
                  m.width +
                  " × " +
                  m.height}
              </title>
              <rect
                width={mw}
                height={mh}
                rx={Math.min(1.7, mh / 6)}
                fill={layer === "placement" ? "#0d1c24" : "#061221"}
                fillOpacity={layer === "placement" ? 1 : 0.22}
              />
              <rect
                width={mw}
                height={mh}
                rx={Math.min(1.7, mh / 6)}
                fill={
                  hot
                    ? "white"
                    : layer === "placement"
                      ? "url(#b" + id + ")"
                      : "transparent"
                }
                stroke={
                  hot
                    ? "white"
                    : layer === "placement"
                      ? "currentColor"
                      : "#ffffffa0"
                }
                strokeWidth={hot ? 2 : 0.9}
              />
              {labels && mw > 11 && mh > 7 && m.name.length < 10 ? (
                <text
                  x={mw / 2}
                  y={mh / 2}
                  textAnchor="middle"
                  dy=".35em"
                  fontFamily="monospace"
                  fontWeight="700"
                  fontSize={Math.min((mw * 1.4) / m.name.length, mh * 0.54, 10)}
                  fill={layer === "placement" || hot ? "#07131c" : "white"}
                  pointerEvents="none"
                >
                  {m.name}
                </text>
              ) : (
                layer === "placement" && (
                  <circle
                    cx={mw / 2}
                    cy={mh / 2}
                    r="1.5"
                    fill="#ffffffbf"
                    pointerEvents="none"
                  />
                )
              )}
            </g>
          );
        })}
      </svg>
      <div className="zoom">
        <IconButton
          title="Zoom out"
          disabled={z === 1}
          onClick={() => zoom(1 / 1.45)}
        >
          <Minus />
        </IconButton>
        <IconButton title="Fit die" onClick={() => set([0, 0, 1])}>
          <Scan />
        </IconButton>
        <IconButton
          title="Zoom in"
          disabled={z === 6}
          onClick={() => zoom(1.45)}
        >
          <Plus />
        </IconButton>
      </div>
    </div>
  );
}

export function Panel({ name, slot, run, large, expand, working, ...props }) {
  const result = run.results[slot],
    other = run.results[1 - slot],
    win = !working && result.score < other.score - 1e-10;
  return (
    <article
      className={"card panel " + (large ? "expanded" : "")}
      style={{ "--tone": tones[slot] }}
    >
      <div className="panelTitle">
        <span className="tag">{slot ? "B" : "A"}</span>
        <strong>{name}</strong>
        {win && (
          <span className="win" title="Lower weighted score in this run">
            <ArrowDownRight size={14} />
            {((1 - result.score / other.score) * 100).toFixed(1)}% lower
          </span>
        )}
        <IconButton
          title={large ? "Close expanded view" : "Expand " + name}
          onClick={expand}
        >
          {large ? <Minimize2 /> : <Maximize2 />}
        </IconButton>
      </div>
      <Die
        {...props}
        c={run.circuit}
        result={result}
        large={large}
        slot={slot}
      />
      <div className="metrics">
        {[
          [
            "Score",
            score(result.score),
            "50% HPWL, 30% congestion, 20% density. Lower is better.",
          ],
          ["HPWL", number(result.hpwl), "Weighted half-perimeter wirelength"],
          [
            "Runtime",
            number(result.ms),
            "Measured solver time in milliseconds",
          ],
        ].map(([k, v, t], i) => (
          <div key={k} title={t}>
            <span>{k}</span>
            <b>
              {result.ms == null ? "—" : v}
              {i === 2 && result.ms != null && <small> ms</small>}
            </b>
          </div>
        ))}
      </div>
    </article>
  );
}

export function Chart({ run, methods }) {
  const [at, setAt] = useState(null);
  const traces = run.results.map((r) =>
    r.trace.filter((p) => p.score !== null),
  );
  const all = traces.flat().map((p) => p.score);
  const lo = Math.max(0, Math.floor((Math.min(...all, 1) - 0.02) * 10) / 10),
    hi = Math.ceil(Math.max(...all, 1) * 10) / 10;
  const y = (v) => 134 - (122 * (v - lo)) / (hi - lo);
  const total = run.setup.amount * run.circuit.macros.length,
    timed = run.setup.mode === "time";
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  return (
    <section className="card chart">
      <div className="chartTitle">
        <Activity size={18} />
        <strong>Score convergence</strong>
        <div className="legend">
          {run.results.map((r, i) => (
            <span key={i}>
              <i style={{ background: tones[i] }} />
              {methods[r.method]}
            </span>
          ))}
        </div>
      </div>
      <div
        className="plot"
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          setAt(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)));
        }}
        onPointerLeave={() => setAt(null)}
      >
        <svg
          viewBox="0 0 800 140"
          preserveAspectRatio="none"
          width="100%"
          height="140"
          aria-label="Weighted placement score over search budget"
        >
          {ticks.map((t) => (
            <line
              key={t}
              x1="0"
              x2="800"
              y1={y(lo + (hi - lo) * t)}
              y2={y(lo + (hi - lo) * t)}
              stroke="#303844"
              strokeDasharray="4 4"
            />
          ))}
          {traces.map((points, i) => (
            <g key={i} stroke={tones[i]} fill="none">
              <polyline
                points={points
                  .map((p) => [800 * p.progress, y(p.score)].join(","))
                  .join(" ")}
                vectorEffect="non-scaling-stroke"
                strokeWidth="2.2"
                strokeLinejoin="round"
              />
              {points.length > 0 && (
                <circle
                  cx={points.at(-1).progress * 800}
                  cy={y(points.at(-1).score)}
                  r="3"
                  fill={tones[i]}
                />
              )}
            </g>
          ))}
        </svg>
        {ticks.map((t) => (
          <div key={t}>
            <span className="yt" style={{ top: y(lo + (hi - lo) * t) }}>
              {(lo + (hi - lo) * t).toFixed(2)}
            </span>
            <span className="xt" style={{ left: t * 100 + "%" }}>
              {number(Math.round(total * t))}
              {timed ? " ms" : ""}
            </span>
          </div>
        ))}
        {at !== null && (
          <div className="cursor" style={{ left: at * 100 + "%" }}>
            <div style={at > 0.65 ? { right: 6 } : { left: 6 }}>
              {number(Math.round(total * at))} {timed ? "ms" : "steps"}
              {traces.map((pts, i) => (
                <div key={i} style={{ color: tones[i] }}>
                  {i ? "B" : "A"} ·{" "}
                  {score(pts.findLast((p) => p.progress <= at)?.score)}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
      <footer>
        {timed ? "Time budget (ms)" : "Optimization steps"} · Lower score is
        better
      </footer>
    </section>
  );
}
