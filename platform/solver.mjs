import { guidance } from "./sage.mjs";
// Integer-seeded MT19937 with the draw conventions used by Python 3.11.
// Browser inputs fit in a single 32-bit seed word.
class Random {
  constructor(seed) {
    const a = (this.a = new Uint32Array(624));
    a[0] = 19650218;
    const mix = (i, m) => Math.imul(a[i - 1] ^ (a[i - 1] >>> 30), m);
    for (let i = 1; i < 624; i++) a[i] = mix(i, 1812433253) + i;
    let i = 1;
    for (let j = 0; j < 1247; j++) {
      const first = j < 624;
      a[i] =
        (a[i] ^ mix(i, first ? 1664525 : 1566083941)) + (first ? seed : -i);
      if (++i === 624) {
        a[0] = a[623];
        i = 1;
      }
    }
    a[0] = 0x80000000;
    this.index = 624;
  }
  word() {
    const a = this.a;
    if (this.index === 624) {
      for (let i = 0; i < 624; i++) {
        const y = (a[i] & 0x80000000) | (a[(i + 1) % 624] & 0x7fffffff);
        a[i] = a[(i + 397) % 624] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
      }
      this.index = 0;
    }
    let v = a[this.index++];
    v ^= v >>> 11;
    v ^= (v << 7) & 0x9d2c5680;
    v ^= (v << 15) & 0xefc60000;
    return (v ^ (v >>> 18)) >>> 0;
  }
  unit() {
    return (
      ((this.word() >>> 5) * 67108864 + (this.word() >>> 6)) / 9007199254740992
    );
  }
  below(n) {
    let v;
    do {
      v = this.word() >>> Math.clz32(n);
    } while (v >= n);
    return v;
  }
  sample(start, n, k) {
    const result = [];
    // Python chooses a shrinking pool for these small samples up to 21.
    if (n <= 21) {
      const pool = Array.from({ length: n }, (_, i) => start + i);
      for (let i = 0; i < k; i++) {
        const j = this.below(n - i);
        result.push(pool[j]);
        pool[j] = pool[n - i - 1];
      }
    } else
      while (result.length < k) {
        const id = start + this.below(n);
        if (!result.includes(id)) result.push(id);
      }
    return result;
  }
}
export function generate(count, mode, seed) {
  const rng = new Random(seed),
    width = Math.ceil(19 * Math.sqrt(count));
  const cells = Array.from({ length: count }, () => [
    6 + rng.below(7),
    6 + rng.below(7),
  ]);
  const nets = Array.from({ length: 2 * count }, () => {
    let size = count;
    if (mode === "clustered" && rng.below(5) < 4) size = 4;
    if (mode === "hierarchical") size = [4, 4, 16, count][rng.below(4)];
    let start = Math.floor(rng.below(count) / size) * size;
    let n = Math.min(size, count - start);
    if (n < 2) {
      start = 0;
      n = count;
    }
    return rng.sample(start, n, 2 + rng.below(Math.min(5, n) - 1));
  });
  return { width, height: width, cells, nets };
}
function fits(c, xy, i) {
  const [x, y] = xy[i],
    [w, h] = c.cells[i];
  if (x < 0 || y < 0 || x + w > c.width || y + h > c.height) return false;
  return !xy.some(
    ([u, v], j) =>
      i !== j &&
      x < u + c.cells[j][0] &&
      u < x + w &&
      y < v + c.cells[j][1] &&
      v < y + h,
  );
}
function origin(c, i, rng) {
  const [w, h] = c.cells[i];
  return [rng.below(c.width - w + 1), rng.below(c.height - h + 1)];
}
function place(c, seed) {
  const rng = new Random(seed),
    xy = [];
  const area = (i) => c.cells[i][0] * c.cells[i][1];
  for (const i of c.cells.map((_, i) => i).sort((a, b) => area(b) - area(a))) {
    for (let j = 0; j < 500; j++) {
      xy[i] = origin(c, i, rng);
      if (fits(c, xy, i)) break;
      if (j === 499)
        throw Error(
          "Could not pack this circuit. Try a different placement seed.",
        );
    }
  }
  return xy;
}
// Fractional coverage in six bins. A zero span belongs to a single bin.
function axis(lo, hi, extent) {
  if (lo === hi) return [[Math.min(5, Math.floor((lo * 6) / extent)), 1]];
  const parts = [],
    a = lo * 6,
    b = hi * 6;
  for (let i = Math.floor(a / extent); i * extent < b; i++)
    parts.push([
      i,
      (Math.min(b, (i + 1) * extent) - Math.max(a, i * extent)) / (b - a),
    ]);
  return parts;
}
export function measure(c, xy, full = true) {
  const area = (c.width * c.height) / 36,
    fill = Array(36).fill(0),
    demand = Array(36).fill(0);
  function spread(grid, x, y, u, v, amount) {
    const xs = axis(x, u, c.width),
      ys = axis(y, v, c.height);
    for (const [j, dy] of ys)
      for (const [i, dx] of xs) grid[j * 6 + i] += (amount * dx * dy) / area;
  }
  let length = 0,
    occupied = 0;
  if (full)
    c.cells.forEach(([w, h], i) => {
      const [x, y] = xy[i];
      occupied += w * h;
      spread(fill, x, y, x + w, y + h, w * h);
    });
  for (const net of c.nets) {
    let l = c.width,
      b = c.height,
      r = 0,
      t = 0;
    for (const i of net) {
      const x = xy[i][0] + (c.cells[i][0] >> 1),
        y = xy[i][1] + (c.cells[i][1] >> 1);
      l = Math.min(l, x);
      b = Math.min(b, y);
      r = Math.max(r, x);
      t = Math.max(t, y);
    }
    const span = r - l + t - b;
    length += span;
    if (full) spread(demand, l, b, r, t, span);
  }
  if (!full) return length;
  const density = Math.sqrt(
    fill.reduce(
      (sum, f) => sum + (f - occupied / (c.width * c.height)) ** 2,
      0,
    ) / 36,
  );
  const congestion =
    demand
      .slice()
      .sort((a, b) => a - b)
      .slice(-4)
      .reduce((a, b) => a + b, 0) / 4;
  return { xy, fill, demand, metrics: [length, congestion, density] };
}
export function score(metrics, reference) {
  return metrics.reduce(
    (sum, v, i) => sum + ([0.5, 0.3, 0.2][i] * v) / (reference[i] || 1),
    0,
  );
}
export function weighted(method) {
  return ["multi", "adaptive", "gasa-064"].includes(method);
}
export function search(c, seed, method, model) {
  const rng = new Random(seed + 1),
    n = c.cells.length,
    total = 60 * n;
  const xy = place(c, seed),
    initial = measure(c, xy.slice());
  const adaptive = method === "adaptive" || method === "gasa-064";
  const acceptance = new Random(seed + 2);
  const guide =
    method === "gasa-064"
      ? guidance(
          c,
          model,
          new Random(seed + 3),
          (i, pos) => {
            const old = xy[i];
            xy[i] = pos;
            const valid = fits(c, xy, i);
            xy[i] = old;
            return valid;
          },
          (i, stream) => origin(c, i, stream),
        )
      : null;
  let grid = initial,
    current = weighted(method)
      ? score(initial.metrics, initial.metrics)
      : initial.metrics[0];
  let best = current,
    snapshot = xy.slice(),
    step = 0,
    accepted = 0,
    lastGain = 0;
  let scale = 1,
    uphill = 0,
    passed = 0;
  const temp = adaptive ? 0.15 / n : Math.max((current / n) * 0.15, 1e-12);
  function accept(delta, fraction) {
    if (delta <= 1e-12) return true;
    if (!adaptive && method !== "anneal") return false;
    const ok =
      (adaptive ? acceptance : rng).unit() <
      Math.exp(-delta / (temp * 0.001 ** fraction * scale));
    if (adaptive) {
      uphill++;
      if (ok) passed++;
    }
    return ok;
  }
  let nextRefresh = 0;
  function propose(fraction) {
    if (guide && fraction >= nextRefresh) {
      guide.refresh(xy);
      nextRefresh = (Math.floor(fraction * 4) + 1) / 4;
    }
    if (adaptive && step % (3 * n) === 0 && uphill) {
      scale = Math.min(
        4,
        Math.max(
          0.25,
          scale * Math.exp(1.5 * (0.25 * (1 - fraction) - passed / uphill)),
        ),
      );
      uphill = passed = 0;
    }
    let i = rng.below(n),
      j = -1,
      a = xy[i],
      guided = false;
    const kind = rng.unit(),
      [w, h] = c.cells[i];
    if (kind < 0.3) {
      j = rng.below(n);
      if (i === j) return;
      xy[i] = xy[j];
      xy[j] = a;
    } else if (kind < 0.5) {
      // Consume the ordinary proposal before consulting the independent guide.
      const fallback = origin(c, i, rng);
      const suggestion = guide?.choose(
        i,
        xy,
        grid,
        step,
        fraction,
        step - lastGain >= 2 * n,
      );
      if (suggestion) {
        guided = true;
        i = suggestion.cell;
        a = xy[i];
        xy[i] = suggestion.dest;
      } else xy[i] = fallback;
    } else
      xy[i] = [
        a[0] + rng.below(2 * w + 1) - w,
        a[1] + rng.below(2 * h + 1) - h,
      ];
    if (fits(c, xy, i) && (j < 0 || fits(c, xy, j))) {
      const candidate = weighted(method) ? measure(c, xy) : null;
      const value = candidate
        ? score(candidate.metrics, initial.metrics)
        : measure(c, xy, false);
      if (accept(value - current, fraction)) {
        accepted++;
        if (guided) guide.stats.accepted++;
        grid = candidate;
        current = value;
        if (value < best) {
          best = value;
          snapshot = xy.slice();
          lastGain = step;
        }
        return;
      }
    }
    if (j >= 0) xy[j] = xy[i];
    xy[i] = a;
  }
  return {
    initial,
    advance(batch, clock = null) {
      if (clock) {
        // A soft deadline permits an in-flight proposal to finish.
        for (let f = clock(); f < 1; f = clock()) {
          propose(f);
          step++;
        }
      } else {
        const end = Math.min(total, step + batch);
        for (; step < end; step++) propose(step / total);
      }
      return {
        step,
        total,
        accepted,
        best,
        result: measure(c, snapshot),
        guidance: guide ? { ...guide.stats } : null,
      };
    },
  };
}
