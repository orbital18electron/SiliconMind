import { useState } from "react";
import { Download, ExternalLink } from "lucide-react";
import { Select, number } from "./views";

const titles = {
  shift64: "64-bit shifter",
  mac16: "16-bit MAC",
  bank64: "64-word register bank",
};
function delta(v) {
  return (v > 0 ? "+" : "") + v.toFixed(1);
}
export default function Directed({ data, picker }) {
  const { settings: s, rows } = data;
  const [ref, reference] = useState("timing-sa"),
    [design, choose] = useState(Object.keys(s.designs)[0]),
    [seed, pick] = useState("mean");
  const group = rows
    .map((r, i) => ({ ...r, i }))
    .filter(
      (r) =>
        r.design === design && (seed === "mean" || String(r.seed) === seed),
    );
  const pairs = s.analysis.pairs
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
          <div className="routeMeta">
            <span>{rows.length} placements</span>
            <span>{s.seconds} s each</span>
            <span>1 ns clock · Nangate45</span>
          </div>
        </div>
        <a
          className="download"
          href="/api/physical?study=v091"
          download="timing-directed.json"
        >
          <Download size={15} /> Study JSON
        </a>
      </div>
      <section className="card detail effects">
        <div className="row routeHeader">
          <h2>Setup slack gain · all designs</h2>
          <div className="actions">
            Compare with{" "}
            <Select
              aria-label="Reference method"
              value={ref}
              onChange={(e) => reference(e.target.value)}
            >
              {["timing-sa", "indexed-sa", "symmetric"].map((k) => (
                <option key={k} value={k}>
                  {s.labels[k]}
                </option>
              ))}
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
          Dots show mean paired differences after repair. Lines span 95%
          bootstrap intervals across seeds within each design. An interval
          crossing zero leaves the direction of the effect uncertain.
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
                  "Setup (ps)",
                  "Hold (ps)",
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
                  <td>{delta(slack)}</td>
                  <td>{delta(1000 * avg("hold_ns"))}</td>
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
                              ".rpt?study=v091"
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
          path reports. Switch to v0.9 for detailed-route maps.
        </p>
      </section>
    </div>
  );
}
