import { useState } from "react";
import { Download, ExternalLink } from "lucide-react";
import { Select, number } from "./views";

const titles = {
  satadd: "Saturating adder",
  crc16: "CRC-16",
  priority32: "Priority encoder",
  shift64: "64-bit shifter",
  mac16: "16-bit MAC",
  bank64: "64-word register bank",
};
function delta(v) {
  return (v > 0 ? "+" : "") + v.toFixed(1);
}
function Selection({ decision, labels }) {
  const names = {
    hold: "hold passes",
    closure: "closure",
    overflow: "overflow",
    interval: "interval",
    majority: "design wins",
    drc: "DRC",
    extracted_gain: "extracted gain",
  };
  return (
    <section className="card detail">
      <h2>Recommended default · {labels[decision.default]}</h2>
      <p>
        Each finalist must beat Timing SA on most designs with a positive 95%
        interval at every budget. It must also improve mean extracted setup
        slack and preserve hold and closure counts without more routing
        violations.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Challenger</th>
              <th>Check</th>
              <th>Gain (ps)</th>
              <th>Designs won</th>
              <th>Failed criteria</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(decision.candidates).flatMap(([method, records]) =>
              records.map((r) => {
                const gains = Object.values(r.by_design_ps);
                const failures = Object.keys(r.tests)
                  .filter((k) => !r.tests[k])
                  .map((k) => names[k]);
                return (
                  <tr key={method + r.stage + r.seconds}>
                    <td>{labels[method]}</td>
                    <td>
                      {r.stage === "drc" ? "Extracted" : r.seconds + " s"}
                    </td>
                    <td>{delta(r.gain_ps)}</td>
                    <td>
                      {gains.filter((n) => n > 0).length} / {gains.length}
                    </td>
                    <td>{failures.join(", ") || "Passed"}</td>
                  </tr>
                );
              }),
            )}
          </tbody>
        </table>
      </div>
      <p>
        Gains compare mean worst setup slack against Timing SA. Choose v0.9.8 ·
        Extracted for routed paths at {decision.detail_seconds} s with seed{" "}
        {decision.detail_seed}.
      </p>
    </section>
  );
}

export default function Directed({ data, picker, study }) {
  const [budget, setBudget] = useState(0);
  const s = data.budgets?.[budget] ?? data.settings;
  const rows = data.rows
    .map((r, i) => ({ ...r, i }))
    .filter((r) => !data.budgets || r.budget_s === s.seconds);
  const repair = s.analysis.repair;
  const live = s.live;
  const audit = data.override_audit?.comparison;
  const rank = s.ranking;
  const residual = rank?.residual;
  const closure = s.stage === "post_global_repair";
  const count = (stage, kind) =>
    rows.filter((r) => r[stage + kind + "_ns"] >= 0).length;
  const passes = (stage) =>
    rows.filter(
      (r) =>
        r[stage + "setup_ns"] >= 0 &&
        r[stage + "hold_ns"] >= 0 &&
        !r[stage ? "original_overflow" : "overflow"],
    ).length;
  const [ref, reference] = useState("timing-sa"),
    [design, choose] = useState(Object.keys(s.designs)[0]),
    [seed, pick] = useState("mean");
  const group = rows.filter(
    (r) => r.design === design && (seed === "mean" || String(r.seed) === seed),
  );
  const [before, setBefore] = useState(false);
  const pairs = (before ? s.analysis.before_pairs : s.analysis.pairs)
    .filter((p) => p.reference === ref)
    .sort((a, b) => b.mean_ps - a.mean_ps);
  const bound =
    Math.max(1, ...pairs.flatMap((p) => p.interval_ps.map(Math.abs))) * 1.08;
  const left = (v) => 50 + (50 * v) / bound + "%";
  const means = Object.keys(s.labels)
    .map((m) => {
      const part = group.filter((r) => r.method === m);
      const avg = (k) => part.reduce((n, r) => n + r[k], 0) / part.length;
      return { m, part, avg, slack: avg("setup_ns") * 1000 };
    })
    .sort((a, b) => b.slack - a.slack);
  return (
    <div className="visual">
      <div className="tools routeTools">
        <div className="actions">
          {picker}
          {data.budgets && (
            <Select
              aria-label="Placement budget"
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value))}
            >
              {data.seconds.map((t, i) => (
                <option key={t} value={i}>
                  {t} s search
                </option>
              ))}
            </Select>
          )}
          <div className="routeMeta">
            <span>{rows.length} placements</span>
            <span>{s.seconds} s each</span>
            <span>1 ns clock · Nangate45</span>
          </div>
        </div>
        <a
          className="download"
          href={"/api/physical?study=" + study}
          download="timing-directed.json"
        >
          <Download size={15} /> Study JSON
        </a>
      </div>
      {data.selection && (
        <Selection decision={data.selection} labels={s.labels} />
      )}
      {data.budgets && (
        <section className="card detail">
          <h2>Mean worst setup slack after repair · ps</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Search time</th>
                  {Object.values(s.labels).map((label) => (
                    <th key={label}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.seconds.map((t) => {
                  const scores = Object.keys(s.labels).map(
                    (m) =>
                      data.comparison.find(
                        (r) => r.budget_s === t && r.method === m,
                      ).setup_ps,
                  );
                  return (
                    <tr key={t}>
                      <td>
                        {t === s.seconds ? <strong>{t} s</strong> : t + " s"}
                      </td>
                      {scores.map((score, i) => (
                        <td key={i}>
                          {score === Math.max(...scores) ? (
                            <strong>{delta(score)}</strong>
                          ) : (
                            delta(score)
                          )}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p>
            Higher is better. Bold scores mark the highest mean across{" "}
            {Object.keys(s.designs).length} designs and {s.seeds.length} seeds.
            Select a budget above to inspect paired differences and path
            reports.
          </p>
        </section>
      )}
      {closure && (
        <div className="repairSummary">
          {["Setup pass", "Hold pass", "Both pass"].map((k, i) => {
            const total = (prefix) =>
              i === 2
                ? passes(prefix)
                : count(prefix, i === 0 ? "setup" : "hold");
            return (
              <div className="card" key={k}>
                <span>{k}</span>
                <strong>
                  {total("before_")} → <b>{total("")}</b> / {rows.length}
                </strong>
                <small>Before → after global-route repair</small>
              </div>
            );
          })}
        </div>
      )}
      <section className="card detail effects">
        <div className="row routeHeader">
          <h2>Setup slack gain · all designs</h2>
          <div className="actions">
            {closure && s.analysis.before_pairs && (
              <div className="segmented">
                <button aria-pressed={before} onClick={() => setBefore(true)}>
                  Before repair
                </button>
                <button aria-pressed={!before} onClick={() => setBefore(false)}>
                  After repair
                </button>
              </div>
            )}
            Compare with{" "}
            <Select
              aria-label="Reference method"
              value={ref}
              onChange={(e) => reference(e.target.value)}
            >
              {[...new Set(s.analysis.pairs.map((p) => p.reference))].map(
                (k) => (
                  <option key={k} value={k}>
                    {s.labels[k]}
                  </option>
                ),
              )}
            </Select>
          </div>
        </div>
        <div className="scroll">
          <div className="effectGrid">
            <span>Placement</span>
            <span className="axis">
              <span>Worse</span>
              <span>0 ps</span>
              <span>Better</span>
            </span>
            <span>Mean</span>
            <span>95% interval (ps)</span>
            <span>Wins</span>
            {pairs.map((p) => {
              const [lo, hi] = p.interval_ps;
              return (
                <div key={p.method} className="effectRow">
                  <strong>{s.labels[p.method]}</strong>
                  <div
                    className="scale"
                    style={{ "--ink": p.mean_ps >= 0 ? "#62e4c8" : "#ff9a8a" }}
                  >
                    <i
                      style={{
                        left: left(lo),
                        width: (50 * (hi - lo)) / bound + "%",
                      }}
                    />
                    <b style={{ left: left(p.mean_ps) }} />
                  </div>
                  <strong>{delta(p.mean_ps)} ps</strong>
                  <span>
                    {delta(lo)} to {delta(hi)}
                  </span>
                  <span>
                    {p.wins} / {p.n}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
        <p>
          Dots show mean paired differences {before ? "before" : "after"}{" "}
          repair. Lines span 95% bootstrap intervals across seeds within each
          design. An interval crossing zero leaves the direction of the effect
          uncertain.
        </p>
      </section>
      <section className="card detail">
        <div className="row routeHeader">
          <h2>Global routing · {group[0].cells.toLocaleString()} cells</h2>
          <div className="actions">
            <Select
              aria-label="Mapped design"
              value={design}
              onChange={(e) => choose(e.target.value)}
            >
              {Object.keys(s.designs).map((k) => (
                <option key={k} value={k}>
                  {titles[k] || k}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Placement seed"
              value={seed}
              onChange={(e) => pick(e.target.value)}
            >
              <option value="mean">Mean of {s.seeds.length}</option>
              {s.seeds.map((n) => (
                <option key={n} value={n}>
                  Seed {n}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  "Placement",
                  ...(closure ? ["Prior setup (ps)", "Prior hold (ps)"] : []),
                  "Setup (ps)",
                  "Hold (ps)",
                  ...(rank ? ["Ranked sets"] : []),
                  ...(residual ? ["Overrides"] : []),
                  ...(repair ? ["Guided moves", "Guarded"] : []),
                  "Wire (µm)",
                  "Overflow",
                  "Attempts",
                  "Time (ms)",
                  seed === "mean" ? "Both pass" : "Reports",
                ].map((v) => (
                  <th key={v}>{v}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {means.map(({ m, part, avg, slack }) => (
                <tr key={m}>
                  <td>{s.labels[m]}</td>
                  {closure && (
                    <>
                      <td>{delta(1000 * avg("before_setup_ns"))}</td>
                      <td>{delta(1000 * avg("before_hold_ns"))}</td>
                    </>
                  )}
                  <td>{delta(slack)}</td>
                  <td>{delta(1000 * avg("hold_ns"))}</td>
                  {rank && <td>{number(Math.round(avg("ranked")))}</td>}
                  {residual && (
                    <td>
                      {m === "residual-sage" || m === "live-sage"
                        ? number(Math.round(avg("overrides")))
                        : "—"}
                    </td>
                  )}
                  {repair && (
                    <>
                      <td>{number(Math.round(avg("guided")))}</td>
                      <td>
                        {
                          part.filter(
                            (r) =>
                              !r.overflow &&
                              r.setup_ns >= s.setup_margin_ns &&
                              r.hold_ns >= s.hold_guard_ns,
                          ).length
                        }{" "}
                        / {part.length}
                      </td>
                    </>
                  )}
                  <td>{number(avg("wire_um"))}</td>
                  <td>{number(avg("overflow"))}</td>
                  <td>{number(Math.round(avg("attempts")))}</td>
                  <td>{number(1000 * avg("elapsed_s"))}</td>
                  <td>
                    {seed === "mean"
                      ? part.filter(
                          (r) =>
                            !r.overflow && r.setup_ns >= 0 && r.hold_ns >= 0,
                        ).length +
                        " / " +
                        part.length
                      : ["setup", "hold"].map((k) => (
                          <a
                            key={k}
                            className="timingLink"
                            target="_blank"
                            rel="noreferrer"
                            href={
                              "/api/physical/" +
                              part[0].i +
                              "/" +
                              k +
                              ".rpt?study=" +
                              study
                            }
                          >
                            {k} <ExternalLink size={10} />
                          </a>
                        ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Timing uses global-route RC estimates after setup and hold repair.
          Both checks must pass with zero overflow to count. Select a seed for
          path reports.{" "}
          {data.budgets
            ? "Search time includes inference. OpenROAD routing and repair run separately."
            : live
              ? "Overrides count changes to the timing-weighted wirelength choice before annealing acceptance. Guarded placements retain 70 ps setup and 5 ps hold. Choose v0.9.6 · Extracted for detailed routing."
              : residual
                ? "Overrides count ranked sets where the correction changed the timing-weighted wirelength choice, before annealing acceptance. Guarded placements retain 70 ps setup and 5 ps hold. Choose v0.9.5 · Extracted for detailed routing."
                : rank
                  ? "Ranked sets count guided proposals with multiple legal destinations scored by GraphSAGE. Guarded placements retain 70 ps setup and 5 ps hold. Choose v0.9.4 · Extracted for detailed routing."
                  : repair
                    ? "Guarded placements also retain 70 ps setup and 5 ps hold. Guided moves count proposed relocations. Choose v0.9.3 · Extracted for detailed routing."
                    : closure
                      ? "Choose v0.9.2 · Extracted for the detailed validation subset."
                      : "Switch to v0.9 for detailed-route maps."}
        </p>
      </section>
      {live && (
        <section className="card detail">
          <h2>Live decisions · held-out designs</h2>
          <p>
            GraphSAGE trained on {live.groups.fit} decisions. We set the cutoff
            using {live.groups.calibration} decisions from{" "}
            {live.calibration.join(" and ")}. These {live.groups.test} test
            choices come from {live.test.join(" and ")}. Each compares three
            destinations after OpenROAD repair.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Selection rule</th>
                  <th>Overrides</th>
                  <th>Improved</th>
                  <th>Worsened</th>
                  <th>Best of three</th>
                  <th>Mean gap to best</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ["hpwl", "Timing-weighted HPWL"],
                  ["ungated", "Model above 50%"],
                  [
                    "gated",
                    "Live SAGE above " +
                      (100 * live.threshold).toFixed(1) +
                      "%",
                  ],
                ].map(([key, title]) => (
                  <tr key={key}>
                    <td>{title}</td>
                    <td>{live[key].overrides}</td>
                    <td>{live[key].improved}</td>
                    <td>{live[key].worsened}</td>
                    <td>
                      {live[key].top} / {live.groups.test}
                    </td>
                    <td>{live[key].setup_gap_ps.toFixed(2)} ps</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            The cutoff uses model scores. It does not guarantee a win rate.
            Smaller setup gaps are better. Tied outcomes count as neither
            improved nor worsened.
          </p>
          {audit && (
            <>
              <h2>First approved override · fresh searches</h2>
              <p>
                We ran both destinations through repair at the first approved
                override of each fresh search. Among {audit.overrides} paired
                checks, {audit.improved} improved, {audit.worsened} worsened and{" "}
                {audit.overrides - audit.improved - audit.worsened} tied. Mean
                setup change was {delta(audit.gain_ps)} ps. Searches without
                overrides were excluded ({data.override_audit.skipped.length}).
              </p>
            </>
          )}
        </section>
      )}
      {rank && !live && (
        <section className="card detail">
          <h2>Move ranking · held-out designs</h2>
          <p>
            Each choice moves one cell to three possible locations. OpenROAD
            measured timing after repair. Training used {rank.train_groups}{" "}
            starts. These {rank.validation_groups} checks use{" "}
            {rank.validation_designs.join(" and ")}.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Selection rule</th>
                  <th>Pair accuracy</th>
                  <th>Best destination</th>
                  <th>Mean setup gap to best</th>
                </tr>
              </thead>
              <tbody>
                {(residual
                  ? ["hpwl", "sage", "residual"]
                  : ["hpwl", "sage"]
                ).map((k) => (
                  <tr key={k}>
                    <td>
                      {k === "residual"
                        ? "Residual SAGE"
                        : k === "sage"
                          ? "MoveRank SAGE"
                          : "Shortest wirelength"}
                    </td>
                    <td>{(100 * rank[k].accuracy).toFixed(1)}%</td>
                    <td>
                      {rank[k].top} / {rank.validation_groups}
                    </td>
                    <td>{rank[k].setup_gap_ps.toFixed(2)} ps</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p>
            {residual && (
              <>
                Residual SAGE changed {residual.overrides} wirelength choices.
                It improved {residual.improved} and worsened {residual.worsened}
                .{" "}
              </>
            )}
            Pair accuracy counts {rank.sage.pairs} comparisons with distinct
            outcomes. Tied predictions earn half credit. A smaller setup gap is
            better.
          </p>
        </section>
      )}
      {repair && (
        <section className="card detail">
          <h2>Repair prediction · all placements</h2>
          <p>
            Mean absolute error in the change in worst slack. Smaller values
            indicate more accurate predictions. Compare with a constant
            prediction from the training set and with no change.
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Check</th>
                  <th>GraphSAGE</th>
                  <th>Training median</th>
                  <th>No change</th>
                </tr>
              </thead>
              <tbody>
                {["setup", "hold"].map((k) => (
                  <tr key={k}>
                    <td>{k === "setup" ? "Setup" : "Hold"}</td>
                    <td>{repair[k + "_mae_ps"].toFixed(1)} ps</td>
                    <td>{repair[k + "_median_mae_ps"].toFixed(1)} ps</td>
                    <td>{repair[k + "_zero_mae_ps"].toFixed(1)} ps</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
