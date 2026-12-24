import { generate, search, score } from "./solver.mjs";
import { decode } from "./sage.mjs";
let session, model;
async function load() {
  if (model) return model;
  const response = await fetch("./quality.bin");
  if (!response.ok)
    throw Error(
      "Could not download GraphSAGE weights. Retry or choose a classical method.",
    );
  const bytes = await response.arrayBuffer();
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  if (
    Array.from(hash, (x) => x.toString(16).padStart(2, "0")).join("") !==
    "190b1c621ce90305fee97265ac7ade2c507a4c08a1114547a0e048595fdeef15"
  )
    throw Error("GraphSAGE weights failed verification.");
  model = decode(bytes);
  return model;
}
const methods = ["greedy", "anneal", "multi", "adaptive", "gasa-064"];
function compare(circuit, start, rotation, timed) {
  const rows = [];
  // Rotate the order across starts. Keep UI pacing out of the timer.
  for (let i = 0; i < methods.length; i++) {
    const method = methods[(i + rotation) % methods.length];
    const before = performance.now();
    const run = search(circuit, start, method, model);
    const budget = 3 * circuit.cells.length;
    const { result, guidance, step } = run.advance(
      60 * circuit.cells.length,
      timed ? () => (performance.now() - before) / budget : null,
    );
    const elapsed = performance.now() - before;
    const { metrics } = result;
    rows.push({
      method,
      metrics,
      elapsed,
      step,
      score: score(metrics, run.initial.metrics),
      guidance,
    });
  }
  return rows;
}
self.onmessage = async ({ data }) => {
  try {
    if (data.config) {
      const { count, mode, seed, start, method } = data.config;
      const circuit = generate(count, mode, seed);
      if (data.compare || method === "gasa-064") await load();
      if (data.compare) {
        postMessage({
          rows: compare(
            circuit,
            start,
            data.rotation ?? start % methods.length,
            data.timed,
          ),
        });
        return;
      }
      session = search(circuit, start, method, model);
      postMessage({ circuit, initial: session.initial, ...session.advance(0) });
    } else postMessage(session.advance(data.batch));
  } catch (error) {
    postMessage({ error: error.message });
  }
};
