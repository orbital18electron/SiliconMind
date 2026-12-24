"use client";
import Physical from "./physical";
import { useEffect, useRef, useState } from "react";
import {
  Cpu,
  CircuitBoard,
  FlaskConical,
  History,
  ChartColumn,
  SlidersHorizontal,
  RotateCcw,
  Upload,
  Play,
  Download,
  Layers,
  Grid2X2,
  Network,
  HelpCircle,
  X,
  LoaderCircle,
  ArrowLeftRight,
  ChevronRight,
  FileJson,
  Box,
  TriangleAlert,
} from "lucide-react";
import {
  Panel,
  Chart,
  HeatKey,
  IconButton,
  Select,
  score,
  number,
  tones,
} from "./views";

const defaults = {
  source: "hierarchical",
  cells: 64,
  design_seed: 42,
  seed: 42,
  methods: ["gasa-064", "adaptive-sa"],
  mode: "steps",
  amount: 60,
};
const generated = {
  hierarchical: "Hierarchical",
  clustered: "Clustered",
  random: "Random",
};
const pages = [
  ["Workbench", FlaskConical],
  ["History", History],
  ["Benchmarks", ChartColumn],
  ["OpenROAD", CircuitBoard],
];
const layers = [
  ["placement", "Placement", Grid2X2],
  ["demand", "Congestion", Network],
  ["fill", "Density", Layers],
];
const labels = {
  "width-2": "Two candidates",
  "width-3": "Three candidates",
  "width-4": "Four candidates",
  always: "Always guided",
  "single-group": "One group per call",
};
const date = (v) =>
  new Date(v).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
async function request(url, options) {
  const r = await fetch("/api/" + url, options);
  if (!r.ok) {
    const msg = (await r.json()).detail;
    throw Error(
      typeof msg === "string" ? msg : msg?.[0]?.msg || "Request failed",
    );
  }
  return r;
}
const post = (data) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});
function save(name, content, type = "application/json") {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 500);
}
function Switch({ on, onChange, children }) {
  return (
    <button
      className="switch"
      role="switch"
      aria-checked={on}
      onClick={() => onChange(!on)}
    >
      <i />
      {children}
    </button>
  );
}
function Modal({ title, close, children }) {
  const ref = useRef();
  useEffect(() => {
    ref.current.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <section>
        <div className="row">
          <h2>{title}</h2>
          <IconButton title="Close" onClick={close}>
            <X />
          </IconButton>
        </div>
        {children}
      </section>
    </dialog>
  );
}
function Import({ onLoad }) {
  const [yosys, set] = useState(false),
    [error, fail] = useState("");
  async function submit(e) {
    e.preventDefault();
    const data = new FormData(e.target),
      file = data.get("json");
    try {
      const res = await request(
        "upload",
        post({
          name: file.name,
          source: await file.text(),
          lef: yosys ? await data.get("lef").text() : "",
          top: data.get("top") || "",
        }),
      );
      onLoad(await res.json());
    } catch (e) {
      fail(e.message);
    }
  }
  return (
    <form onSubmit={submit}>
      <p>
        Files stay on this computer. Import a circuit with up to 512 cells. Each
        solver starts from a new placement using the chosen seed.
      </p>
      <label>
        Format
        <Select
          value={yosys ? "yosys" : "native"}
          onChange={(e) => set(e.target.value === "yosys")}
        >
          <option value="native">SiliconMind circuit JSON</option>
          <option value="yosys">Mapped Yosys JSON + LEF</option>
        </Select>
      </label>
      <label>
        Netlist
        <input name="json" type="file" accept=".json" required />
      </label>
      {yosys && (
        <>
          <label>
            Cell library
            <input name="lef" type="file" accept=".lef" required />
          </label>
          <label>
            Top module
            <input name="top" required />
          </label>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      <button className="primary">
        <Upload />
        Import circuit
      </button>
    </form>
  );
}
function Inspect({ run, cell, slot, methods, enabled }) {
  const [rows, set] = useState(null),
    [err, fail] = useState("");
  const m = run.circuit.macros[cell];
  useEffect(() => {
    if (enabled)
      request("history/" + run.id + "/moves?slot=" + slot + "&cell=" + cell)
        .then((r) => r.json())
        .then(set)
        .catch((e) => fail(e.message));
  }, []);
  return (
    <>
      <p>
        {m.width} × {m.height} units ·{" "}
        {
          run.circuit.nets.filter((n) => n.pins.some((p) => p.macro === m.name))
            .length
        }{" "}
        incident nets
      </p>
      {run.results.map((r, i) => (
        <div key={i} className="row inspect">
          <span style={{ color: tones[i] }}>{methods[r.method]}</span>
          <code>({r.positions[cell].join(", ")})</code>
        </div>
      ))}
      <h3>GraphSAGE move predictions</h3>
      <p>
        Fresh candidates for the final {methods[run.results[slot].method]}{" "}
        layout. Negative changes improve the score. These samples are separate
        from the run history.
      </p>
      {!enabled ? (
        <p>Train a v0.6.3 quality model to enable predictions.</p>
      ) : err ? (
        <p role="alert">{err}</p>
      ) : !rows ? (
        <p>Scoring moves…</p>
      ) : !rows.length ? (
        <p>No legal destinations in this sample.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Destination</th>
              <th>Predicted Δ</th>
              <th>Actual Δ</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.position}>
                <td>({r.position.join(", ")})</td>
                {[r.predicted, r.actual].map((n, i) => (
                  <td key={i} style={{ color: n < 0 ? tones[0] : "#ffb68c" }}>
                    {n.toFixed(5)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
function Controls({ cfg, update, info, reset, upload, disabled }) {
  const custom = !generated[cfg.source];
  function numeric(key, title, min, max) {
    return (
      <label>
        {title}
        <input
          type="number"
          required
          min={min}
          max={max}
          value={cfg[key]}
          onChange={(e) =>
            update({
              [key]: e.target.value === "" ? "" : Number(e.target.value),
            })
          }
        />
      </label>
    );
  }
  return (
    <aside className="card">
      <fieldset disabled={disabled}>
        <div className="sideTitle">
          <SlidersHorizontal size={17} />
          <strong>Experiment setup</strong>
          <IconButton title="Reset parameters" onClick={reset}>
            <RotateCcw />
          </IconButton>
        </div>
        <div className="group">
          <div className="cap">Circuit</div>
          <label>
            Design
            <Select
              value={cfg.source}
              onChange={(e) => update({ source: e.target.value })}
            >
              <optgroup label="Synthetic">
                {Object.entries(generated).map(([k, n]) => (
                  <option key={k} value={k}>
                    {n}
                  </option>
                ))}
              </optgroup>
              {Object.keys(info.designs).length > 0 && (
                <optgroup label="Netlists">
                  {Object.entries(info.designs).map(([k, n]) => (
                    <option key={k} value={k}>
                      {n}
                    </option>
                  ))}
                </optgroup>
              )}
            </Select>
          </label>
          {!custom && (
            <div className="pair">
              {numeric("cells", "Cells", 2, 512)}
              {numeric("design_seed", "Design seed", 0, 2147483647)}
            </div>
          )}
          <button type="button" className="upload" onClick={upload}>
            <Upload />
            Import netlist
          </button>
        </div>
        <div className="group">
          <div className="cap">
            Algorithms
            <IconButton
              title="Swap algorithms"
              onClick={() => update({ methods: [...cfg.methods].reverse() })}
            >
              <ArrowLeftRight />
            </IconButton>
          </div>
          {cfg.methods.map((method, i) => (
            <label key={i}>
              <span className="dot" style={{ background: tones[i] }} />
              Algorithm {i ? "B" : "A"}
              <Select
                value={method}
                onChange={(e) =>
                  update({
                    methods: cfg.methods.map((m, j) =>
                      i === j ? e.target.value : m,
                    ),
                  })
                }
              >
                {Object.entries(info.methods).map(([k, n]) => (
                  <option
                    key={k}
                    value={k}
                    disabled={
                      !info.enabled.includes(k) || cfg.methods[1 - i] === k
                    }
                  >
                    {n}
                    {!info.enabled.includes(k) ? " · unavailable" : ""}
                  </option>
                ))}
              </Select>
            </label>
          ))}
        </div>
        <div className="group">
          <div className="cap">Search budget</div>
          <div className="segmented">
            {["steps", "time"].map((mode) => (
              <button
                type="button"
                key={mode}
                aria-pressed={cfg.mode === mode}
                onClick={() =>
                  update({ mode, amount: mode === "steps" ? 60 : 3 })
                }
              >
                {mode === "steps" ? "Equal steps" : "Equal time"}
              </button>
            ))}
          </div>
          <div className="pair">
            {numeric(
              "amount",
              cfg.mode === "steps" ? "Steps / cell" : "ms / cell",
              1,
              cfg.mode === "steps" ? 300 : 20,
            )}
            {numeric("seed", "Place seed", 0, 2147483647)}
          </div>
        </div>
      </fieldset>
    </aside>
  );
}
function Collection({ page, history, info, load }) {
  const [group, setGroup] = useState("synthetic");
  const bench = info.benchmark?.[group];
  if (page === 1)
    return (
      <section className="card collection">
        <h2>Saved experiments</h2>
        <p>
          Reopen a comparison with its original placements, metrics and
          settings.
        </p>
        {history.length === 0 && <p>Run an experiment to save a comparison.</p>}
        {history.map((h) => (
          <button className="saved" key={h.id} onClick={() => load(h.id)}>
            <span>
              <b>
                {h.name} · {h.count} cells
              </b>
              <small>
                {date(h.created)} · seed {h.setup.seed}
              </small>
            </span>
            {h.setup.methods.map((k, i) => (
              <span key={k}>
                {info.methods[k]}
                <small style={{ color: tones[i] }}>{score(h.scores[i])}</small>
              </span>
            ))}
            <span>
              {h.setup.amount} {h.setup.mode === "steps" ? "steps" : "ms"} /
              cell
            </span>
            <ChevronRight />
          </button>
        ))}
      </section>
    );
  return (
    <section className="card collection">
      <div className="row">
        <h2>v0.6.4 · Equal runtime</h2>
        {info.benchmark?.external && (
          <div className="segmented">
            {["synthetic", "external"].map((k) => (
              <button
                key={k}
                aria-pressed={group === k}
                onClick={() => setGroup(k)}
              >
                {k === "synthetic" ? "Synthetic" : "Mapped"}
              </button>
            ))}
          </div>
        )}
      </div>
      {!bench ? (
        <p>
          This view compares GASA with classical methods on repeated starts. To
          populate it, train the move quality model following docs/v064.md, then
          run{" "}
          <code>
            siliconmind benchmark-064 runs/v064 --quality
            runs/v063-graph/quality.json
          </code>{" "}
          to load the local benchmark.
        </p>
      ) : (
        <>
          <p>
            Saved study · {Object.values(bench.effects)[0].pairs} paired starts
            per algorithm · 3 ms per cell. Lower scores are better. Positive
            paired gains favor GASA v0.6.4.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Algorithm</th>
                  <th>Mean score</th>
                  <th>Steps</th>
                  <th>GASA gain</th>
                  <th>GASA wins</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(bench.means)
                  .sort((a, b) => a[1].score - b[1].score)
                  .map(([k, r]) => {
                    const e = bench.effects[k];
                    return (
                      <tr key={k}>
                        <td>{info.methods[k] || labels[k] || k}</td>
                        <td>{score(r.score)}</td>
                        <td>{number(Math.round(r.attempts))}</td>
                        <td>{e ? e.improvement_pct.toFixed(2) + "%" : "—"}</td>
                        <td>{e ? e.wins + " / " + e.pairs : "—"}</td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
          <button
            className="secondary"
            onClick={() => save("benchmark.json", info.benchmark)}
          >
            <Download />
            Export study
          </button>
        </>
      )}
    </section>
  );
}

export default function Page() {
  const [info, setInfo] = useState(null),
    [cfg, setCfg] = useState(defaults),
    [run, setRun] = useState(null),
    [busy, setBusy] = useState(false),
    [err, fail] = useState(""),
    [page, go] = useState(0),
    [history, setHistory] = useState([]);
  const [layer, setLayer] = useState("placement"),
    [links, setLinks] = useState(true),
    [labels, setLabels] = useState(true),
    [hover, setHover] = useState(null),
    [large, expand] = useState(null),
    [modal, open] = useState(""),
    [selected, pick] = useState(null);
  const initialized = useRef(false);
  function update(o) {
    setCfg((c) => ({ ...c, ...o }));
  }
  function initial(i) {
    return {
      ...defaults,
      methods: [
        i.enabled.includes("gasa-064") ? "gasa-064" : "indexed-sa",
        "adaptive-sa",
      ],
    };
  }
  function view(l) {
    setLayer(l);
    setLinks(l === "placement");
    setLabels(l === "placement");
    setHover(null);
  }
  async function refresh() {
    const h = await (await request("history")).json();
    setHistory(h);
    return h;
  }
  async function load(id) {
    try {
      const r = await (await request("history/" + id)).json();
      setRun(r);
      setCfg(r.setup);
      view("placement");
      go(0);
      fail("");
    } catch (e) {
      fail(e.message);
    }
  }
  async function start(config) {
    setBusy(true);
    fail("");
    view("placement");
    let done = false;
    try {
      const response = await request("run", post(config));
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let text = "";
      for (;;) {
        const item = await reader.read();
        if (item.done) break;
        text += item.value;
        const lines = text.split("\n");
        text = lines.pop();
        for (const line of lines) {
          const e = JSON.parse(line);
          if (e.error) throw Error(e.error);
          if (e.start)
            setRun({
              ...e.start,
              results: config.methods.map((method) => ({
                ...e.initial,
                method,
                trace: [{ progress: 0, step: 0, score: e.initial.score }],
              })),
            });
          if (e.point || e.result)
            setRun((r) => ({
              ...r,
              results: r.results.map((v, i) =>
                i !== e.slot
                  ? v
                  : e.result || {
                      ...v,
                      positions: e.positions,
                      trace: [...v.trace, e.point],
                    },
              ),
            }));
          if (e.done) done = true;
        }
      }
      if (!done) throw Error("Run interrupted. Please retry.");
      await refresh();
    } catch (e) {
      fail(e.message);
      setRun(run);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    async function init() {
      const i = await (await request("info")).json();
      setInfo(i);
      if (location.hash === "#openroad") {
        const list = await refresh();
        setCfg(initial(i));
        if (list.length) await load(list[0].id);
        go(3);
        return;
      }
      const h = await refresh();
      if (h.length) await load(h[0].id);
      else {
        const d = initial(i);
        setCfg(d);
        await start(d);
      }
    }
    init().catch((e) => fail(e.message));
  }, []);
  useEffect(() => {
    function esc(e) {
      if (e.key === "Escape" && !modal) expand(null);
    }
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [modal]);
  const c = run?.circuit;
  const dirty =
    run &&
    Object.keys(cfg).some(
      (k) => JSON.stringify(cfg[k]) !== JSON.stringify(run.setup[k]),
    );
  const max =
    layer !== "placement" && run
      ? Math.max(...run.results.flatMap((r) => r[layer]))
      : 0;
  const select = (slot, cell) => {
    if (!busy) {
      pick([slot, cell]);
      open("inspect");
    }
  };
  const progress =
    busy && run
      ? Math.round(
          50 *
            run.results.reduce(
              (s, r) => s + (r.trace.at(-1)?.progress || 0),
              0,
            ),
        )
      : 0;
  const close = () => {
    open("");
    setHover(null);
  };
  return (
    <>
      <header>
        <div className="shell bar">
          <div className="brand">
            <svg
              viewBox="0 0 36 36"
              width="34"
              height="34"
              fill="none"
              stroke="currentColor"
              strokeWidth="3"
              strokeLinejoin="round"
            >
              <path
                d="M18 2 32 10 18 18 4 10Z"
                fill="currentColor"
                stroke="none"
              />
              <path d="m4 17 14 8 14-8M4 24l14 8 14-8" />
            </svg>
            SiliconMind
          </div>
          <nav>
            {pages.map(([title, Icon], i) => (
              <button
                key={title}
                disabled={busy || !info}
                aria-current={page === i ? "page" : undefined}
                onClick={() => {
                  window.history.replaceState(
                    null,
                    "",
                    i === 3 ? "#openroad" : location.pathname,
                  );
                  go(i);
                }}
              >
                <Icon />
                {title}
              </button>
            ))}
          </nav>
          <div className="status">
            <span className="dot" />
            {info ? "Local CPU" : "Connecting"}
          </div>
          {info && <div className="version">v{info.version}</div>}
          <IconButton title="Workbench guide" onClick={() => open("help")}>
            <HelpCircle />
          </IconButton>
        </div>
      </header>
      <main className="shell">
        <div className="heading">
          <div>
            <h1>
              {
                [
                  "Experiment workbench",
                  "History",
                  "Benchmarks",
                  "Routing & timing",
                ][page]
              }
            </h1>
            {page === 0 && (
              <div className="meta">
                {c ? (
                  <>
                    <Cpu />
                    {run.name}
                    <em />
                    {c.macros.length} cells
                    <em />
                    {c.nets.length} nets
                    <em />
                    {c.width} × {c.height} die
                  </>
                ) : (
                  "Preparing local experiment…"
                )}
              </div>
            )}
          </div>
          {page === 0 ? (
            <div className="actions">
              <button
                className="secondary"
                disabled={!run || busy}
                onClick={() => open("export")}
              >
                <Download />
                Export
              </button>
              <button
                className="primary"
                disabled={busy || !info}
                type="submit"
                form="config"
              >
                {busy ? (
                  <>
                    <LoaderCircle className="spin" />
                    Running {progress}%
                  </>
                ) : (
                  <>
                    <Play fill="currentColor" />
                    Run experiment
                  </>
                )}
              </button>
            </div>
          ) : (
            <button
              className="secondary"
              onClick={() => {
                window.history.replaceState(null, "", location.pathname);
                go(0);
              }}
            >
              Back to workbench
            </button>
          )}
        </div>
        {err && (
          <div className="error" role="alert">
            <TriangleAlert />
            {err}
            <IconButton title="Dismiss" onClick={() => fail("")}>
              <X />
            </IconButton>
          </div>
        )}
        {page === 3 ? (
          <Physical methods={info.methods} />
        ) : page !== 0 ? (
          <Collection {...{ page, history, info, load }} />
        ) : (
          info && (
            <div className="workspace">
              <form
                id="config"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!busy) start(cfg);
                }}
              >
                <Controls
                  {...{ cfg, info, update }}
                  reset={() => setCfg(initial(info))}
                  disabled={busy}
                  upload={() => open("import")}
                />
              </form>
              {run ? (
                <div className="visual">
                  <div className="tools">
                    <div className="segmented">
                      {layers.map(([id, n, Icon]) => (
                        <button
                          key={id}
                          aria-pressed={layer === id}
                          disabled={busy && id !== "placement"}
                          onClick={() => view(id)}
                        >
                          <Icon />
                          {n}
                        </button>
                      ))}
                    </div>
                    <div className="switches">
                      <Switch on={links} onChange={setLinks}>
                        Nets
                      </Switch>
                      <Switch on={labels} onChange={setLabels}>
                        Labels
                      </Switch>
                    </div>
                  </div>
                  {dirty && !busy && (
                    <div className="note">
                      Settings changed. Run the experiment to update these
                      results.
                    </div>
                  )}
                  {layer !== "placement" && <HeatKey {...{ layer, max }} />}
                  <div className="panels">
                    {run.results.map((r, i) => (
                      <Panel
                        key={run.id + i}
                        slot={i}
                        name={info.methods[r.method]}
                        {...{
                          run,
                          layer,
                          links,
                          labels,
                          max,
                          hover,
                          setHover,
                          select,
                        }}
                        working={busy}
                        large={large === i}
                        expand={() => {
                          expand(large === i ? null : i);
                          setHover(null);
                        }}
                      />
                    ))}
                  </div>
                  <Chart run={run} methods={info.methods} />
                  <section className="card detail">
                    <h2>Placement metrics</h2>
                    <div className="scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>Algorithm</th>
                            <th>HPWL</th>
                            <th>Congestion</th>
                            <th>Density RMS</th>
                            <th>Steps</th>
                            <th>Guided moves</th>
                          </tr>
                        </thead>
                        <tbody>
                          {run.results.map((r, i) => (
                            <tr key={i}>
                              <td style={{ color: tones[i] }}>
                                {info.methods[r.method]}
                              </td>
                              <td>{number(r.hpwl)}</td>
                              <td>{r.congestion.toPrecision(4)}</td>
                              <td>{number(100 * r.density)}%</td>
                              <td>{number(r.trace.at(-1).step)}</td>
                              <td>{r.history?.at(-1)?.guided ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p>
                      50% wirelength · 30% congestion · 20% density. Select a
                      cell to inspect its connections and candidate moves.
                    </p>
                  </section>
                </div>
              ) : (
                <section className="card loading">
                  {busy ? (
                    <>
                      <LoaderCircle className="spin" />
                      Placing cells…
                    </>
                  ) : (
                    "Choose settings and run an experiment."
                  )}
                </section>
              )}
            </div>
          )
        )}
      </main>
      {modal === "help" && (
        <Modal title="Workbench guide" close={close}>
          <h3>Compare placements</h3>
          <p>
            Choose a circuit and two algorithms. Design seed fixes the netlist.
            Place seed fixes the initial layout for both searches. Bottom-left
            packs directly and random is a one-shot baseline.
          </p>
          <p>
            Equal steps matches search length. Equal time includes solver setup,
            inference and streamed updates, with a soft deadline. A single run
            can vary. Open Benchmarks to see repeated trials.
          </p>
          <h3>Check timing</h3>
          <p>
            The OpenROAD tab shows completed local studies. Use Solver selection
            to compare timing gains and Extracted to inspect routed wires.
            Higher setup and hold slack is better. Negative slack indicates a
            timing violation.
          </p>
          <h3>Read the die</h3>
          <p>
            Hover over a cell to highlight connected cells in both layouts.
            Click it for move predictions. Net lines connect pins through their
            average position and do not represent routed wires. Zoom with the
            controls and drag to pan.
          </p>
          <h3>Read the score</h3>
          <p>
            Lower is better. Scores combine wirelength, hotspot demand and
            uneven density relative to the random start. HPWL-only algorithms
            optimize wirelength and their weighted curves appear after
            completion.
          </p>
          <p>
            Unavailable GASA versions need PyTorch and local checkpoints.
            History and imported circuits stay under runs/workbench.
          </p>
        </Modal>
      )}
      {modal === "import" && (
        <Modal title="Import netlist" close={close}>
          <Import
            onLoad={(v) => {
              setInfo({
                ...info,
                designs: { ...info.designs, [v.key]: v.name },
              });
              update({ source: v.key });
              close();
            }}
          />
        </Modal>
      )}
      {modal === "inspect" && (
        <Modal title={c.macros[selected[1]].name} close={close}>
          <Inspect
            run={run}
            methods={info.methods}
            slot={selected[0]}
            cell={selected[1]}
            enabled={info.enabled.includes("gasa-064")}
          />
        </Modal>
      )}
      {modal === "export" && (
        <Modal title="Export results" close={close}>
          <p>
            Download the displayed experiment, including the original settings
            and final metrics.
          </p>
          <button className="saved" onClick={() => save(run.id + ".json", run)}>
            <FileJson />
            Full experiment · JSON
            <Download />
          </button>
          {run.results.map((r, i) => (
            <button
              className="saved"
              key={i}
              onClick={() =>
                save(r.method + ".json", {
                  ...c,
                  macros: c.macros.map((m, k) => ({
                    ...m,
                    x: r.positions[k][0],
                    y: r.positions[k][1],
                  })),
                })
              }
            >
              <Box />
              {info.methods[r.method]} · Placed JSON
              <Download />
            </button>
          ))}
          <button
            className="saved"
            onClick={() =>
              save(
                run.id + ".csv",
                [
                  "algorithm,score,hpwl,congestion,density,ms,steps",
                  ...run.results.map((r) =>
                    [
                      r.method,
                      r.score,
                      r.hpwl,
                      r.congestion,
                      r.density,
                      r.ms,
                      r.trace.at(-1).step,
                    ].join(","),
                  ),
                ].join("\n"),
                "text/csv",
              )
            }
          >
            <ChartColumn />
            Metrics · CSV
            <Download />
          </button>
        </Modal>
      )}
    </>
  );
}
