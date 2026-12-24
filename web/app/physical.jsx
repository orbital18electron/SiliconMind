import Directed from "./directed";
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
const titles = {
  shift64: "64-bit shifter",
  crc16: "CRC-16",
  priority32: "Priority encoder",
  mac8: "MAC 8-bit",
  fifo16: "FIFO 16×8",
  accum: "Accumulator",
  fifo: "FIFO",
  gcd: "GCD",
};
function slack(ns) {
  return (
    <span style={{ color: ns < 0 ? "#ff9a8a" : "#6fe4c6" }}>
      {ns > 0 ? "+" : ""}
      {(ns * 1000).toFixed(1)} ps
    </span>
  );
}
function Route({ study, row, slot, layer, mode, options, change, methods }) {
  const [view, set] = useState(null),
    [error, fail] = useState("");
  const url = "/api/physical/" + row.index + "/";
  const query = "?study=" + study;
  useEffect(() => {
    const ctrl = new AbortController();
    set(null);
    fail("");
    fetch(url + "geometry" + query, { signal: ctrl.signal })
      .then((r) => {
        if (!r.ok) throw Error("Routed DEF unavailable");
        return r.json();
      })
      .then(set)
      .catch((e) => {
        if (!ctrl.signal.aborted) fail(e.message);
      });
    return () => ctrl.abort();
  }, [url, query]);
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
              {mode !== 1 && (
                <g opacity={mode > 1 ? 0.09 : 1}>{draw(view.signal, false)}</g>
              )}
              {mode <= 1
                ? draw(view.clock, true)
                : draw(mode === 2 ? view.setup : view.hold, false)}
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
            <a
              href={url + path + query}
              target="_blank"
              rel="noreferrer"
              key={path}
            >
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
  const [studies, setStudies] = useState(null),
    [study, change] = useState(""),
    [error, fail] = useState(false),
    [refresh, retry] = useState(0);
  useEffect(() => {
    setStudies(null);
    fail(false);
    fetch("/api/studies")
      .then((r) => {
        if (!r.ok) throw Error("Failed to load studies");
        return r.json();
      })
      .then((list) => {
        change(list[0]);
        setStudies(list);
      })
      .catch(() => {
        fail(true);
        setStudies([]);
      });
  }, [refresh]);
  if (!studies) return <p>Loading studies…</p>;
  if (!studies.length)
    return (
      <section className="card collection">
        <h2>
          {error
            ? "Could not load routing studies"
            : "No local OpenROAD studies yet"}
        </h2>
        {error ? (
          <p role="alert">
            Check that the local service is running and try again.
          </p>
        ) : (
          <>
            <p>
              Completed studies appear here with setup and hold timing, routing
              reports and comparison tables.
            </p>
            <p>
              Start with the platform and netlist instructions in{" "}
              <code>docs/v08.md</code>. After the study finishes, refresh this
              list. You can use the Workbench without OpenROAD.
            </p>
          </>
        )}
        <button className="secondary" onClick={() => retry(refresh + 1)}>
          Refresh studies
        </button>
      </section>
    );
  return (
    <Study
      key={study}
      study={study}
      studies={studies}
      change={change}
      methods={methods}
    />
  );
}
const studyNames = {
  v08: "Steps",
  v09: "Timed",
  v091: "Directed",
  v092: "Closure",
  v093: "Hybrid",
  v094: "Move ranking",
  v095: "Residual",
  v096: "Live learning",
  v097: "Runtime budgets",
  v098: "Solver selection",
};
function studyTitle(id) {
  const [key, detail] = id.split("-");
  return (
    "v" +
    key.slice(1).split("").join(".") +
    " · " +
    (detail ? "Extracted" : studyNames[key])
  );
}
function Study({ methods, study, studies, change }) {
  const isGlobal = study in studyNames && !["v08", "v09"].includes(study);
  const [means, showMeans] = useState(false);
  const [data, load] = useState(null),
    [error, fail] = useState(""),
    [design, choose] = useState(""),
    [seed, select] = useState(0),
    [pair, pick] = useState([]),
    [layer, filter] = useState("all"),
    [mode, toggle] = useState(0);
  useEffect(() => {
    fetch("/api/physical?study=" + study)
      .then(async (r) => {
        if (!r.ok) throw Error("Could not read the selected routing study.");
        return r.json();
      })
      .then((d) => {
        if (isGlobal) {
          load(d);
          return;
        }
        const { methods: m, designs, seeds } = d.settings;
        choose(Object.keys(designs)[0]);
        select(
          d.rows.find((r) => r.design === Object.keys(designs)[0])?.seed ??
            seeds[0],
        );
        const a =
          [
            "live-sage",
            "residual-sage",
            "rank-sage",
            "repair-hybrid",
            "electrical",
            "timing-gasa",
            "gasa-064",
          ].find((k) => m.includes(k)) ?? m[0];
        const b = m.includes("timing-sa")
          ? "timing-sa"
          : a !== "indexed-sa" && m.includes("indexed-sa")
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
  const picker = (
    <Select
      aria-label="Study"
      value={study}
      onChange={(e) => change(e.target.value)}
    >
      {studies.map((s) => (
        <option key={s} value={s}>
          {studyTitle(s)}
        </option>
      ))}
    </Select>
  );
  if (isGlobal)
    return <Directed key={study} picker={picker} data={data} study={study} />;
  methods = settings.labels || methods;
  const availableSeeds = (key) =>
    [...new Set(rows.filter((r) => r.design === key).map((r) => r.seed))].sort(
      (a, b) => a - b,
    );
  const seeds = availableSeeds(design);
  const subset = rows
    .map((r, index) => ({ ...r, index }))
    .filter((r) => r.design === design && r.seed === seed)
    .sort((a, b) => a.wire_um - b.wire_um);
  const average = (method) => {
    const group = rows.filter(
      (r) => r.design === design && r.method === method,
    );
    const result = { method };
    for (const key of Object.keys(group[0]))
      if (typeof group[0][key] === "number")
        result[key] = group.reduce((sum, r) => sum + r[key], 0) / group.length;
    return result;
  };
  const table = (means ? settings.methods.map(average) : subset).sort((a, b) =>
    settings.seconds ? b.setup_ns - a.setup_ns : a.wire_um - b.wire_um,
  );
  return (
    <div className="visual">
      <div className="tools routeTools">
        <div className="actions">
          {picker}
          <Select
            value={design}
            aria-label="Mapped design"
            onChange={(e) => {
              choose(e.target.value);
              if (availableSeeds(e.target.value).length === 1) showMeans(false);
              if (!availableSeeds(e.target.value).includes(seed))
                select(availableSeeds(e.target.value)[0]);
            }}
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
            {seeds.map((s) => (
              <option key={s} value={s}>
                Seed {s}
              </option>
            ))}
          </Select>
        </div>
        <div className="actions">
          <div className="segmented">
            {["All nets", "Clock only", "Setup nets", "Hold nets"].map(
              (name, i) => (
                <button
                  key={name}
                  aria-pressed={mode === i}
                  onClick={() => toggle(i)}
                >
                  {name}
                </button>
              ),
            )}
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
        {settings.seconds && (
          <span>
            {settings.seconds} s per placement · {seeds.length}{" "}
            {seeds.length === 1 ? "seed" : "seeds"}
          </span>
        )}
      </div>
      {mode > 1 && (
        <div className="routeMeta">
          Highlighted wires include all branches of nets on the worst{" "}
          {mode === 2 ? "setup" : "hold"} data path. Open the report below each
          map for individual delays.
        </div>
      )}
      <div className="panels">
        {pair.map((m, i) => (
          <Route
            key={i}
            study={study}
            row={subset.find((r) => r.method === m)}
            slot={i}
            layer={layer}
            mode={mode}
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
        <div className="row routeHeader">
          <h2>Post-route measurements</h2>
          {seeds.length > 1 && (
            <div className="segmented">
              <button aria-pressed={!means} onClick={() => showMeans(false)}>
                Seed {seed}
              </button>
              <button aria-pressed={means} onClick={() => showMeans(true)}>
                Mean of {seeds.length}
              </button>
            </div>
          )}
          <a
            className="download"
            href={"/api/physical?study=" + study}
            download="openroad.json"
          >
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
                  ...(settings.seconds ? ["Moves tried", "Time (ms)"] : []),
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
              {table.map((r) => (
                <tr key={r.method}>
                  <td>{methods[r.method]}</td>
                  {settings.seconds && (
                    <>
                      <td>{number(Math.round(r.attempts))}</td>
                      <td>{number(r.elapsed_s * 1000)}</td>
                    </>
                  )}
                  <td>{number(r.hpwl_um)}</td>
                  <td>{number(r.wire_um)}</td>
                  <td>{number(r.vias)}</td>
                  <td>{number(r.drc)}</td>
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
          {study.endsWith("-detail")
            ? "Extracted SPEF after detailed routing. The maps show the selected seed."
            : settings.seconds
              ? "Sorted by setup slack. Search time includes inference. Repair reuses the same placement after clock synthesis."
              : "Saved results at " +
                settings.steps_per_cell +
                " steps per cell for iterative methods."}{" "}
          HPWL is measured before legalization. The views show routed wire
          centerlines from DEF. Negative slack means a timing violation. TNS
          sums negative endpoint slack. Router DRC counts exclude foundry
          sign-off checks.
        </p>
      </section>
    </div>
  );
}
