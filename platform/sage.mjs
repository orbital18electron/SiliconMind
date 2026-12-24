// Pure browser inference for the v0.6.3 move-quality network used by GASA v0.6.4.
export function decode(bytes) {
  const view = new DataView(bytes);
  let offset = 0;
  function take(n) {
    const result = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      result[i] = view.getFloat32(offset, true);
      if (!Number.isFinite(result[i])) throw Error("Invalid GraphSAGE weight");
      offset += 4;
    }
    return result;
  }
  function linear(inputs, outputs, relu = true) {
    const weights = take(inputs * outputs),
      bias = take(outputs);
    return (x) => {
      const y = new Float32Array(outputs);
      for (let j = 0; j < outputs; j++) {
        let value = bias[j];
        for (let k = 0; k < inputs; k++)
          value += x[k] * weights[j * inputs + k];
        y[j] = relu ? Math.max(0, value) : value;
      }
      return y;
    };
  }
  const first = linear(14, 32),
    second = linear(64, 32),
    a = linear(46, 48),
    b = linear(48, 24),
    out = linear(24, 1, false);
  if (offset !== bytes.byteLength)
    throw Error("Unexpected GraphSAGE weight count");
  return { first, second, head: (x) => out(b(a(x)))[0] };
}

export function encoder(c, model) {
  const { cells, nets, width: W, height: H } = c,
    n = cells.length;
  // Preserve distinct hyperedges. Each net has a node of its own.
  const adj = Array.from({ length: n + nets.length }, () => []);
  nets.forEach((net, j) => {
    for (const i of [...new Set(net)].sort((a, b) => a - b)) {
      adj[i].push(n + j);
      adj[n + j].push(i);
    }
  });
  function layer(nodes, i, linear) {
    const self = nodes[i],
      d = self.length,
      x = new Float32Array(2 * d);
    x.set(self);
    for (const j of adj[i]) for (let k = 0; k < d; k++) x[d + k] += nodes[j][k];
    if (adj[i].length) for (let k = d; k < 2 * d; k++) x[k] /= adj[i].length;
    return linear(x);
  }
  function embed(xy) {
    const features = adj.map((neighbors, i) => {
      const deg = Math.log1p(neighbors.length);
      if (i >= n) return Float32Array.of(0, 0, 0, 0, 0, deg, Math.LN2);
      const [w, h] = cells[i];
      return Float32Array.of(
        1,
        (xy[i][0] + w / 2) / W - 0.5,
        (xy[i][1] + h / 2) / H - 0.5,
        w / W,
        h / H,
        deg,
        0,
      );
    });
    const hidden = features.map((_, i) => layer(features, i, model.first));
    return cells.map((_, i) => layer(hidden, i, model.second));
  }
  function predict(i, embedding, xy, grid, destinations) {
    const [w, h] = cells[i],
      peak = Math.max(...grid.demand) || 1;
    const pins = [];
    for (const net of adj[i])
      for (const j of nets[net - n])
        if (i !== j)
          pins.push([
            (xy[j][0] + (cells[j][0] >> 1)) / W,
            (xy[j][1] + (cells[j][1] >> 1)) / H,
          ]);
    function point([left, bottom]) {
      const x = (left + w / 2) / W,
        y = (bottom + h / 2) / H;
      const dist =
        pins.reduce((s, [u, v]) => s + (Math.abs(x - u) + Math.abs(y - v)), 0) /
        Math.max(1, pins.length);
      return [x, y, Math.floor(y * 6) * 6 + Math.floor(x * 6), dist];
    }
    const [x, y, k, d] = point(xy[i]);
    const input = new Float32Array(46);
    input.set(embedding[i]);
    return destinations.map((pos) => {
      const [u, v, j, e] = point(pos);
      input.set(
        [
          x,
          y,
          u,
          v,
          Math.abs(u - x),
          Math.abs(v - y),
          d,
          e,
          e - d,
          grid.fill[k],
          grid.fill[j],
          grid.demand[k] / peak,
          grid.demand[j] / peak,
          Number(j === k),
        ],
        32,
      );
      return model.head(input) / n;
    });
  }
  return { embed, predict };
}

export function guidance(c, model, rng, legal, origin) {
  if (!model) throw Error("GraphSAGE model required");
  const net = encoder(c, model),
    n = c.cells.length,
    queue = [];
  const stats = { guided: 0, accepted: 0, scored: 0, refreshes: 0 };
  let embedding;
  function refresh(xy) {
    embedding = net.embed(xy);
    queue.length = 0;
    stats.refreshes++;
  }
  function choose(i, xy, grid, step, fraction, stalled) {
    const [probability, width] = stalled
      ? [0.6, 4]
      : fraction < 0.35
        ? [0.65, 3]
        : [fraction < 0.7 ? 0.35 : 0.12, 2];
    if (rng.unit() >= probability) return;
    while (queue.length) {
      const group = queue[0],
        p = xy[group.cell];
      if (
        step - group.step <= 32 &&
        p[0] === group.source[0] &&
        p[1] === group.source[1]
      )
        break;
      queue.shift();
    }
    if (!queue.length)
      for (let k = 0; k < Math.min(n, 4); k++) {
        const cell = k ? rng.below(n) : i,
          source = xy[cell],
          moves = [],
          seen = new Set([String(source)]);
        for (
          let probe = 0;
          probe < 4 * width && moves.length < width;
          probe++
        ) {
          const dest = origin(cell, rng);
          if (seen.has(String(dest))) continue;
          seen.add(String(dest));
          if (legal(cell, dest)) moves.push(dest);
        }
        let ranked = moves;
        if (moves.length > 1) {
          const scores = net.predict(cell, embedding, xy, grid, moves);
          stats.scored += scores.length;
          ranked = moves
            .map((dest, j) => ({ dest, value: scores[j] }))
            .sort((a, b) => a.value - b.value)
            .map((m) => m.dest);
        }
        queue.push({ cell, source, step, moves: ranked });
      }
    const group = queue.shift();
    const dest = group.moves.find((pos) => legal(group.cell, pos));
    if (dest) {
      stats.guided++;
      return { cell: group.cell, dest };
    }
  }
  return { refresh, choose, stats };
}
