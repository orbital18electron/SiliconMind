import { generate, search, measure } from "../platform/solver.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import { decode, encoder } from "../platform/sage.mjs";
const model = decode(
  fs.readFileSync(new URL("../platform/quality.bin", import.meta.url)).buffer,
);
const fixtures = JSON.parse(
  fs.readFileSync(new URL("../platform/examples.json", import.meta.url)),
);
for (const [m, s] of Object.entries(fixtures)) {
  const c = generate(s.cells.length, m, 7);
  assert.deepEqual(c.nets, s.nets);
  assert.deepEqual(c.cells, s.cells);
  for (const method of ["multi", "anneal", "greedy", "gasa-064"]) {
    const session = search(c, 42, method, model);
    let frame = session.advance(0);
    assert.deepEqual(frame.result.xy, s.results.random.xy);
    while (frame.step < frame.total) {
      const next = session.advance(43);
      assert.ok(next.best <= frame.best);
      frame = next;
    }
    assert.deepEqual(session.initial.xy, s.results.random.xy);
    assert.deepEqual(frame.result.xy, s.results[method].xy);
    for (const key of ["metrics", "demand", "fill"])
      frame.result[key].forEach((v, i) =>
        assert.ok(Math.abs(v - s.results[method][key][i]) < 1e-9),
      );
  }
}
console.log("12 solver comparisons match Python");
// A three-pin triangle on a 6x6 die. The first two cells share an edge.
// Its 1x1 bounding box carries all 2 units in one bin.
const triangle = {
  width: 6,
  height: 6,
  cells: [
    [1, 1],
    [1, 1],
    [1, 1],
  ],
  nets: [[0, 1, 2]],
};
const hand = measure(triangle, [
  [0, 0],
  [1, 0],
  [0, 1],
]);
assert.equal(hand.metrics[0], 2);
assert.equal(hand.metrics[1], 0.5);
assert.ok(Math.abs(hand.metrics[2] - Math.sqrt(11) / 12) < 1e-12);
assert.equal(hand.demand[0], 2);
const line = measure(triangle, [
  [0, 0],
  [1, 0],
  [2, 0],
]);
assert.deepEqual(line.demand.slice(0, 3), [1, 1, 0]);
for (const count of [4, 37, 128]) {
  const c = generate(count, "clustered", 123);
  const a = search(c, 51, "anneal"),
    b = search(c, 51, "anneal");
  a.advance(1);
  a.advance(141);
  const frame = a.advance(60 * count);
  assert.deepEqual(frame, b.advance(60 * count));
  const xy = frame.result.xy;
  xy.forEach(([x, y], i) => {
    const [w, h] = c.cells[i];
    assert.ok(x >= 0 && y >= 0 && x + w <= c.width && y + h <= c.height);
    for (let j = 0; j < i; j++) {
      const [u, v] = xy[j];
      assert.ok(
        x + w <= u ||
          y + h <= v ||
          u + c.cells[j][0] <= x ||
          v + c.cells[j][1] <= y,
      );
    }
  });
}
// Full-precision PyTorch reference for a generated circuit outside the saved examples.
const custom = generate(37, "clustered", 123);
const guided = search(custom, 51, "gasa-064", model);
const network = encoder(custom, model);
const embeddings = network.embed(guided.initial.xy);
assert.ok(Math.abs(embeddings[0][3] - 0.23296047747) < 1e-6);
const predictions = network.predict(
  0,
  embeddings,
  guided.initial.xy,
  guided.initial,
  [
    [76, 69],
    [92, 38],
    [1, 96],
    [82, 15],
  ],
);
const expected = [
  0.011868315749, 0.020862521604, 0.009649958462, -0.003525810782,
];
predictions.forEach((p, i) => assert.ok(Math.abs(p - expected[i]) < 1e-6));
assert.deepEqual(guided.advance(2220).guidance, {
  refreshes: 4,
  guided: 174,
  accepted: 35,
  scored: 502,
});
assert.throws(() => search(custom, 51, "gasa-064"), /model required/);
assert.throws(() => decode(new ArrayBuffer(4)));
for (const method of ["gasa-064", "adaptive"]) {
  let ticks = 0;
  const timed = search(custom, 51, method, model).advance(
    0,
    () => ticks++ / 500,
  );
  assert.equal(timed.step, 500);
  if (method === "gasa-064") assert.equal(timed.guidance.refreshes, 4);
}
