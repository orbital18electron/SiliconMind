import { useState, useEffect } from "react";
import { Download, ExternalLink, Layers, Clock3 } from "lucide-react";
import { Select, number, tones } from "./views";

const colors = [
  "#8797af",
  "#46cfba",
  "#a183ff",
  "#ffbf63",
  "#59acff",
  "#ff8898",
  "#b2da77",
  "#8ac5ef",
  "#d5a7af",
  "#db90b9",
];
const titles = { accum: "Accumulator", fifo: "FIFO", gcd: "GCD" };
function slack(ns) {
  return (
    <span style={{ color: ns < 0 ? "#ff9a8a" : "#6fe4c6" }}>
      {ns > 0 ? "+" : ""}
      {(ns * 1000).toFixed(1)} ps
    </span>
  );
}
function Route({ row, slot, layer, clock, options, change, methods }) {
  const [view, set] = useState(null),
    [error, fail] = useState("");
  const url = "/api/physical/" + row.index + "/";
  useEffect(() => {
    const ctrl = new AbortController();
    set(null);
    fail("");
    fetch(url + "geometry", { signal: ctrl.signal })
      .then((r) => {
        if (!r.ok) throw Error("Routed DEF unavailable");
        return r.json();
      })
      .then(set)
      .catch((e) => {
        if (!ctrl.signal.aborted) fail(e.message);
      });
    return () => ctrl.abort();
  }, [url]);
  const draw = (group, isClock) =>
    Object.entries(group)
      .filter(([k]) => layer === "all" || layer === k)
      .map(([k, segments]) => (
        <path
          key={k}
          d={segments
            .map(([x, y, a, b]) => "M" + x + " " + y + "L" + a + " " + b)
            .join(" ")}
          fill="none"
          stroke={isClock ? "#ffed97" : colors[k - 1]}
          strokeWidth={view.width * (isClock ? 0.003 : 0.0016)}
          strokeLinecap="round"
          opacity={isClock ? 1 : 0.85}
        />
      ));
  return (
    <article className="panel card physical" style={{ "--tone": tones[slot] }}>
      <div className="panelTitle">
        <span className="tag">{slot ? "B" : "A"}</span>
        <Select
          aria-label={"Route " + (slot ? "B" : "A")}
          value={row.method}
          onChange={(e) => change(e.target.value)}
        >
          {options.map((m) => (
            <option value={m} key={m}>
              {methods[m]}
            </option>
          ))}
        </Select>
        <span className={row.drc ? "issue" : "clean"}>{row.drc} DRC</span>
      </div>
      <div className="routeBoard">
        {view ? (
          <svg
            viewBox={[-400, -400, view.width + 800, view.height + 800].join(
              " ",
            )}
            role="img"
            aria-label={methods[row.method] + " routed wires"}
          >
            <g transform={"translate(0 " + view.height + ") scale(1 -1)"}>
              {!clock && draw(view.signal, false)}
              {draw(view.clock, true)}
            </g>
          </svg>
        ) : (
          error || "Reading DEF…"
        )}
      </div>
      <div className="metrics">
        <div>
          <span>Routed length</span>
          <b>
            {number(row.wire_um)}
            <small> µm</small>
          </b>
        </div>
        <div>
          <span>Setup slack</span>
          <b>{slack(row.setup_ns)}</b>
        </div>
        <div>
          <span>Hold slack</span>
          <b>{slack(row.hold_ns)}</b>
        </div>
      </div>
      <div className="files">
        {["setup.rpt", "hold.rpt", "routed.def", "routed.spef", "drc.rpt"].map(
          (path, i) => (
            <a href={url + path} target="_blank" rel="noreferrer" key={path}>
              {["Setup", "Hold", "DEF", "SPEF", "DRC"][i]}
              <ExternalLink size={12} />
            </a>
          ),
        )}
      </div>
    </article>
  );
}

export default function Physical({ methods }) {
  const [data, load] = useState(null),
    [error, fail] = useState(""),
    [design, choose] = useState(""),
    [seed, select] = useState(0),
    [pair, pick] = useState([]),
    [layer, filter] = useState("all"),
    [clock, toggle] = useState(false);
  useEffect(() => {
    fetch("/api/physical")
      .then(async (r) => {
        if (!r.ok)
          throw Error(
            "No completed local study. Run siliconmind openroad runs/v08 with mapped Yosys designs, then reopen this tab.",
          );
        return r.json();
      })
      .then((d) => {
        const { methods: m, designs, seeds } = d.settings;
        choose(Object.keys(designs)[0]);
        select(seeds[0]);
        const a = m.includes("gasa-064") ? "gasa-064" : m[0];
        const b = a !== "indexed-sa" && m.includes("indexed-sa")
          ? "indexed-sa"
          : m.find((k) => k !== a);
        pick([...new Set([a, b].filter(Boolean))]);
        load(d);
      })
      .catch((e) => fail(e.message));
  }, []);
  if (!data)
    return (
      <section className="card collection">
        {error || "Loading routed placements…"}
      </section>
    );
  const { settings, rows } = data;
  const subset = rows
    .map((r, index) => ({ ...r, index }))
    .filter((r) => r.design === design && r.seed === seed)
    .sort((a, b) => a.wire_um - b.wire_um);
  return (
    <div className="visual">
      <div className="tools routeTools">
        <div className="actions">
          <Select
            value={design}
            aria-label="Mapped design"
            onChange={(e) => choose(e.target.value)}
          >
            {Object.keys(settings.designs).map((d) => (
              <option value={d} key={d}>
                {titles[d] || d}
              </option>
            ))}
          </Select>
          <Select
            value={seed}
            aria-label="Placement seed"
            onChange={(e) => select(Number(e.target.value))}
          >
            {settings.seeds.map((s) => (
              <option key={s} value={s}>
                Seed {s}
              </option>
            ))}
          </Select>
        </div>
        <div className="actions">
          <div className="segmented">
            {["All nets", "Clock only"].map((name, i) => (
              <button
                key={name}
                aria-pressed={clock === !!i}
                onClick={() => toggle(!!i)}
              >
                {name}
              </button>
            ))}
          </div>
          <Select
            value={layer}
            aria-label="Metal layer"
            onChange={(e) => filter(e.target.value)}
          >
            <option value="all">All layers</option>
            {colors.map((c, i) => (
              <option key={c} value={i + 1}>
                Metal {i + 1}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <div className="routeMeta">
        <span>
          <Layers size={15} />
          Nangate45 · {subset[0].cells} cells
        </span>
        <span>
          <Clock3 size={15} />
          {settings.period_ns} ns clock · typical corner
        </span>
        <span>OpenROAD {settings.version}</span>
      </div>
      <div className="panels">
        {pair.map((m, i) => (
          <Route
            key={i}
            row={subset.find((r) => r.method === m)}
            slot={i}
            layer={layer}
            clock={clock}
            methods={methods}
            options={settings.methods.filter((k) => k !== pair[1 - i])}
            change={(v) => pick(pair.map((k, j) => (j === i ? v : k)))}
          />
        ))}
      </div>
      <div className="legend routeLegend">
        {colors.slice(0, 6).map((c, i) => (
          <span key={c}>
            <i style={{ background: c }} />
            Metal {i + 1}
          </span>
        ))}
        <span>
          <i style={{ background: "#ffed97" }} />
          Clock
        </span>
      </div>
      <section className="card detail">
        <div className="row">
          <h2>Post-route measurements</h2>
          <a className="download" href="/api/physical" download="openroad.json">
            <Download size={15} />
            Study JSON
          </a>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Placement",
                  "HPWL (µm)",
                  "Routed (µm)",
                  "Vias",
                  "DRC",
                  "Setup slack",
                  "Hold slack",
                  "Setup TNS",
                  "Hold TNS",
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {subset.map((r) => (
                <tr key={r.method}>
                  <td>{methods[r.method]}</td>
                  <td>{number(r.hpwl_um)}</td>
                  <td>{number(r.wire_um)}</td>
                  <td>{number(r.vias)}</td>
                  <td>{r.drc}</td>
                  <td>{slack(r.setup_ns)}</td>
                  <td>{slack(r.hold_ns)}</td>
                  <td>{slack(r.setup_tns_ns)}</td>
                  <td>{slack(r.hold_tns_ns)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Saved results at {settings.steps_per_cell} steps per cell for
          iterative methods. HPWL is measured before legalization. The views
          show routed wire centerlines from DEF. Negative slack means a timing
          violation. TNS sums negative endpoint slack. Router DRC counts exclude
          foundry sign-off checks.
        </p>
      </section>
    </div>
  );
}
