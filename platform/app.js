import { weighted } from "./solver.mjs";
const $ = (s) => document.querySelector(s);
const all = (s) => [...document.querySelectorAll(s)];
const methods = {
  random: "Random",
  greedy: "Greedy",
  anneal: "Simulated annealing",
  multi: "Multi-objective",
  "gasa-064": "GASA · GraphSAGE",
};
const liveMethods = { ...methods, adaptive: "Adaptive SA" };
let comparing = false;
let data,
  layer = "nets",
  pick = null,
  budget = 1;
function tabs(id, action) {
  all(id + " button").forEach(
    (b) =>
      (b.onclick = () => {
        all(id + " button").forEach((t) =>
          t.setAttribute("aria-pressed", String(t === b)),
        );
        action(b.value);
      }),
  );
}
let depth = false,
  bin = null;
// Painter's order follows diagonals from the rear corner to the viewer.
function terrain(values, max) {
  const order = values
    .map((_, i) => i)
    .sort(
      (a, b) => (a % 6) - Math.floor(a / 6) - ((b % 6) - Math.floor(b / 6)),
    );
  return order
    .map((i) => {
      const x = i % 6,
        y = 5 - Math.floor(i / 6),
        ratio = values[i] / max,
        h = ratio * 53 + 1;
      const label =
        "Bin " + (x + 1) + ", " + (6 - y) + " · " + values[i].toFixed(3);
      return `<g class="column" data-bin="${i}" tabindex="0" role="button" aria-label="${label}" aria-pressed="${i === bin}" transform="translate(${100 + 15 * (x - y)} ${74 + 8 * (x + y)})">
 <title>${label}</title><g class="rise" style="animation-delay:${25 * (x + y)}ms">
 <path d="M-14 0L0 7.5v-${h}L-14 -${h}Z" fill="hsl(18 80% ${12 + ratio * 34}%)"/>
 <path d="M14 0L0 7.5v-${h}L14 -${h}Z" fill="hsl(17 76% ${9 + ratio * 23}%)"/>
 <path d="M-14 -${h}l14 -7.5 14 7.5 -14 7.5Z" fill="hsl(20 98% ${19 + ratio * 52}%)" stroke="#ffffff66" stroke-width=".4"/></g></g>`;
    })
    .join("");
}
function inspectBin(i) {
  bin = i;
  const c = selected();
  all(".column").forEach((g) =>
    g.setAttribute("aria-pressed", String(+g.dataset.bin === i)),
  );
  const scores = layoutsFor(c).map((r) => r[layer][i].toFixed(3));
  $("#inspection").textContent =
    "Bin (" +
    ((i % 6) + 1) +
    ", " +
    (Math.floor(i / 6) + 1) +
    ") · " +
    scores.join(" vs ");
}
function show() {
  if (!selected() || !$(".panel")) return;
  const raised = depth && layer !== "nets";
  $("#depth").hidden = layer === "nets";
  $("#depth").setAttribute("aria-pressed", String(raised));
  $("#depth").textContent = raised ? "2D view" : "3D view";

  const c = selected(),
    W = c.width,
    H = c.height;
  const layouts = layoutsFor(c);
  const related = c.nets.filter((n) => pick === null || n.includes(pick));
  const near = new Set(related.flat());
  const max =
    layer === "nets" ? 1 : Math.max(...layouts.flatMap((r) => r[layer]));
  layouts.forEach(({ xy, metrics, demand, fill }, index) => {
    const panel = all(".panel")[index];
    const centers = xy.map(([x, y], i) => [
      x + Math.floor(c.cells[i][0] / 2),
      H - y - Math.floor(c.cells[i][1] / 2),
    ]);
    let shapes = "";
    if (layer !== "nets") {
      (layer === "fill" ? fill : demand).forEach((v, i) => {
        shapes +=
          '<rect x="' +
          ((i % 6) * W) / 6 +
          '" y="' +
          ((5 - Math.floor(i / 6)) * H) / 6 +
          '" width="' +
          W / 6 +
          '" height="' +
          H / 6 +
          '" fill="#ff6522" opacity="' +
          v / max +
          '"><title>' +
          v.toFixed(3) +
          "</title></rect>";
      });
    }
    for (let i = 0; i <= 6; i++)
      shapes +=
        '<path d="M0 ' +
        (i * H) / 6 +
        "h" +
        W +
        " M" +
        (i * W) / 6 +
        " 0v" +
        H +
        '" stroke="#fff3" stroke-width=".2"/>';
    if (layer === "nets" || pick !== null)
      related.forEach((n) => {
        const [u, v] = [0, 1].map(
          (a) => n.reduce((s, i) => s + centers[i][a], 0) / n.length,
        );
        shapes +=
          '<path d="' +
          n
            .map((i) => "M" + centers[i].join(" ") + "L" + u + " " + v)
            .join(" ") +
          '" stroke="' +
          (pick === null ? "#bbc5cc85" : "#fff") +
          '" stroke-width="' +
          (pick === null ? 0.24 : 0.52) +
          '"/>';
      });
    xy.forEach(([x, y], i) => {
      const [w, h] = c.cells[i],
        selected = pick === i;
      const color = selected
        ? "#ffe4ac"
        : pick !== null && !near.has(i)
          ? "#515559"
          : layer === "nets"
            ? "#ff7139"
            : "#161b2055";
      shapes +=
        '<rect tabindex="0" role="button" aria-pressed="' +
        selected +
        '" aria-label="Cell M' +
        i +
        '" class="cell" data-i="' +
        i +
        '" x="' +
        x +
        '" y="' +
        (H - y - h) +
        '" width="' +
        w +
        '" height="' +
        h +
        '" rx=".32" fill="' +
        color +
        '" stroke="' +
        (layer === "nets" ? "#191c20" : "#fff") +
        '" stroke-width=".3"><title>M' +
        i +
        " · " +
        w +
        " × " +
        h +
        " at (" +
        x +
        ", " +
        y +
        ")</title></rect>";
    });
    panel.querySelector("svg").innerHTML = raised
      ? terrain(layer === "fill" ? fill : demand, max)
      : shapes;
    panel
      .querySelector("svg")
      .setAttribute(
        "viewBox",
        raised ? "0 0 200 200" : [-4, -4, W + 8, H + 8].join(" "),
      );
    panel.querySelector(".metrics").innerHTML = [
      "HPWL",
      "Hotspot",
      "Density RMS",
    ]
      .map(
        (s, i) =>
          "<div>" +
          s +
          "<strong>" +
          [
            metrics[0].toLocaleString("en-US"),
            metrics[1].toFixed(3),
            (metrics[2] * 100).toFixed(2) + "%",
          ][i] +
          "</strong></div>",
      )
      .join("");
  });
  $("#inspection").textContent =
    pick === null
      ? c.cells.length +
        " cells · " +
        c.nets.length +
        " nets · Both layouts legal"
      : "M" +
        pick +
        " · " +
        related.length +
        " incident nets · " +
        Math.max(0, near.size - 1) +
        " neighbors · Origins " +
        layouts.map((r) => "(" + r.xy[pick].join(", ") + ")").join(" and ");
  $("#legend").textContent =
    layer === "nets"
      ? "Orange cells · Gray connections · Select the same cell again to clear."
      : "Brighter orange indicates higher " +
        (layer === "demand" ? "routing demand" : "cell density") +
        " on a shared scale from 0 to " +
        max.toFixed(3) +
        ".";
  if (raised) {
    $("#legend").textContent +=
      " Height uses the same scale. Bin indices start at the lower left of the 2D layout.";
    if (bin === null)
      $("#inspection").textContent =
        "Select a column to compare its value across layouts.";
    else inspectBin(bin);
  }
}
let live = true,
  circuit,
  worker,
  config,
  last,
  running = false,
  pending = false,
  timer,
  historyPoints = [];
const settings = $("#settings");
function selected() {
  return live ? circuit : data?.[$("#circuit").value];
}
function layoutsFor(c) {
  return live
    ? [c.results.random, c.results.best]
    : all(".panel select").map((s) => c.results[s.value]);
}
function stop() {
  clearTimeout(timer);
  running = false;
  $("#panels").classList.remove("playing");
}
function state(message) {
  const done = last && last.step === last.total;
  $("#status").textContent =
    message ||
    (done
      ? "Complete"
      : running
        ? "Optimizing"
        : last?.step
          ? "Paused"
          : "Ready");
  $("#run").textContent = done
    ? "Run again"
    : running
      ? "Pause"
      : last?.step
        ? "Resume"
        : "Run placement";
  $("#run").disabled = comparing || (!last && !message?.startsWith("Settings"));
  $("#limit").disabled = comparing;
  $("#compare").disabled = comparing || running || pending || !last;
  $("#step").disabled = comparing || !last || done || running || pending;
  $("#export").disabled = !last;
  $("#panels").classList.toggle("playing", running);
}
function drawTrace() {
  const { best, step, total, accepted } = last;
  const stats = last.guidance;
  $("#inference").hidden = !stats;
  if (stats)
    $("#inference").textContent =
      "GraphSAGE · " +
      stats.refreshes +
      "/4 graph passes · " +
      stats.scored +
      " candidates scored · " +
      stats.accepted +
      " of " +
      stats.guided +
      " guided proposals accepted";
  const initial = historyPoints[0][1];
  const reduction = (100 * (initial - best)) / (initial || 1);
  $("#progress").value = step / total;
  $("#counts").textContent =
    step.toLocaleString("en-US") +
    " / " +
    total.toLocaleString("en-US") +
    " proposals · " +
    accepted +
    " accepted";
  $("#objective").textContent = weighted(config.method)
    ? "Best weighted score"
    : "Best HPWL";
  $("#cost").textContent =
    best.toFixed(weighted(config.method) ? 4 : 0) +
    " · " +
    reduction.toFixed(1) +
    "% lower";
  const points = historyPoints.map(([n, v]) => [
    (n / total) * 500,
    4 + 46 * (1 - v / (initial || 1)),
  ]);
  const [x, y] = points.at(-1);
  $("#trace").innerHTML =
    `<path d="M0 4H500M0 27H500M0 50H500" stroke="#ffffff22"/><polyline points="${points.join(" ")}" stroke="#ff7842" stroke-width="2" vector-effect="non-scaling-stroke" fill="none"/><circle cx="${x}" cy="${y}" r="3" fill="#fff"/>`;
}
function advance(single = false) {
  if (!worker || pending || !last || last.step === last.total) return;
  pending = true;
  worker.postMessage({
    batch: single
      ? 1
      : Math.max(1, Math.round((last.total * Number($("#speed").value)) / 120)),
  });
  state();
}
function discard(message) {
  comparing = false;
  $("#inference").hidden = true;
  $("#comparison").hidden = true;
  stop();
  worker?.terminate();
  worker = null;
  pending = false;
  last = null;
  circuit = null;
  $("#panels").replaceChildren();
  for (const id of [
    "trace",
    "cost",
    "objective",
    "counts",
    "inspection",
    "legend",
  ])
    $("#" + id).replaceChildren();
  $("#progress").value = 0;
  state(message);
}
function launch(auto) {
  if (!settings.reportValidity()) return;
  discard("Generating…");
  pick = null;
  bin = null;
  config = Object.fromEntries(new FormData(settings));
  for (const key of ["seed", "start", "count"])
    config[key] = Number(config[key]);
  running = auto;
  const engine = new Worker("./worker.js", { type: "module" });
  worker = engine;
  engine.onerror = () => {
    if (engine === worker) discard("Worker unavailable. Try Saved examples.");
  };
  engine.onmessage = ({ data: frame }) => {
    if (engine !== worker) return;
    if (comparing) {
      comparing = false;
      state();
      if (frame.error) {
        $("#comparisonTitle").textContent = frame.error;
        return;
      }
      renderComparison(frame.rows);
      return;
    }
    if (frame.error) {
      discard(frame.error);
      return;
    }
    pending = false;
    if (frame.circuit) {
      circuit = { ...frame.circuit, results: { random: frame.initial } };
      historyPoints = [];
      $("#panels").innerHTML = [
        "Random start",
        liveMethods[config.method] + " · Best",
      ]
        .map(
          (name) =>
            `<div class="panel"><strong>${name}</strong><svg aria-label="${name}"></svg><div class="metrics"></div></div>`,
        )
        .join("");
    }
    circuit.results.best = frame.result;
    last = frame;
    historyPoints.push([frame.step, frame.best]);
    if (frame.step === frame.total) stop();
    drawTrace();
    state();
    show();
    if (running) timer = setTimeout(() => advance(), 48);
  };
  engine.postMessage({ config });
}
function renderComparison(rows) {
  const ordered = rows.slice().sort((a, b) => a.score - b.score);
  const gasa = ordered.find((row) => row.method === "gasa-064");
  const control = ordered.find((row) => row.method === "adaptive");
  const gain = 100 * (1 - gasa.score / control.score);
  $("#comparisonTitle").textContent =
    Math.abs(gain) < 0.005
      ? "GASA and adaptive SA scored within 0.005%"
      : "GASA scored " +
        Math.abs(gain).toFixed(2) +
        "% " +
        (gain > 0 ? "lower" : "higher") +
        " than adaptive SA";
  const report = ordered
    .map((row) => {
      const [h, c, d] = row.metrics;
      return `<tr class="${row === gasa ? "neural" : ""}"><th scope="row">${liveMethods[row.method]}</th><td data-name="Score">${row.score.toFixed(4)}</td><td data-name="HPWL">${h.toLocaleString("en-US")}</td><td data-name="Time (ms)">${row.elapsed.toFixed(1)}</td><td data-name="Proposals">${row.step.toLocaleString("en-US")}</td><td data-name="Hotspot">${c.toFixed(3)}</td><td data-name="Density RMS">${(d * 100).toFixed(2)}%</td></tr>`;
    })
    .join("");
  $("#comparisonBody").innerHTML =
    `<p class="note">${config.count} cells · ${config.mode} · seeds ${config.seed} / ${config.start} · ${$("#limit").value === "time" ? config.count * 3 + " ms per solver (soft limit)" : config.count * 60 + " proposals per solver"}</p>
 <div class="tableScroll" tabindex="0"><table><thead><tr><th>Algorithm</th><th>Score ↓</th><th>HPWL</th><th>Time (ms)</th><th>Proposals</th><th>Hotspot</th><th>Density RMS</th></tr></thead><tbody>${report}</tbody></table></div>
 <p class="note">Lower scores are better. Greedy and simulated annealing optimize wirelength alone. The other three optimize the weighted score. Times include inference and exclude downloading the model. One run per method on this device.</p>`;
}
function bindLive() {
  $("#limit").onchange = () => ($("#comparison").hidden = true);
  $("#compare").onclick = () => {
    comparing = true;
    state();
    $("#comparison").hidden = false;
    $("#comparisonTitle").textContent = "Running five matched searches…";
    $("#comparisonBody").replaceChildren();
    worker.postMessage({
      compare: true,
      config,
      timed: $("#limit").value === "time",
    });
    $("#comparison").scrollIntoView({ block: "nearest" });
  };

  settings.oninput = () => discard("Settings changed");
  settings.onsubmit = (e) => {
    e.preventDefault();
    launch(false);
  };
  $("#run").onclick = () => {
    if (!running && settings.checkValidity())
      $(".transport").scrollIntoView({ block: "start", behavior: "instant" });

    if (!last || last.step === last.total) {
      launch(true);
      return;
    }
    if (running) stop();
    else {
      running = true;
      advance();
    }
    state();
  };
  $("#step").onclick = () => advance(true);
  $("#export").onclick = () => {
    const { width, height, cells, nets } = circuit;
    const macros = cells.map(([width, height], i) => {
      const [x, y] = last.result.xy[i];
      return { name: "M" + i, width, height, x, y };
    });
    const output = {
      width,
      height,
      macros,
      nets: nets.map((net) => ({
        weight: 1,
        pins: net.map((i) => ({
          macro: "M" + i,
          dx: cells[i][0] >> 1,
          dy: cells[i][1] >> 1,
        })),
      })),
    };
    const link = document.createElement("a");
    link.download = `siliconmind-${config.mode}-${config.count}-${config.seed}-${config.start}-${config.method}-${last.step}.json`;
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(output, null, 2)], { type: "application/json" }),
    );
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
}

async function savedPanels() {
  if (!data) data = await fetch("examples.json").then((r) => r.json());
  if (live) return;

  $("#panels").innerHTML = ["random", "gasa-064"]
    .map(
      (id, i) =>
        '<div class="panel"><select aria-label="Algorithm ' +
        (i + 1) +
        '">' +
        Object.entries(methods)
          .map(
            ([k, v]) =>
              '<option value="' +
              k +
              '" ' +
              (id === k ? "selected" : "") +
              ">" +
              v +
              "</option>",
          )
          .join("") +
        '</select><svg aria-label="Layout ' +
        (i + 1) +
        '"></svg><div class="metrics"></div></div>',
    )
    .join("");
  all(".panel select").forEach((s) => (s.onchange = show));
  $("#circuit").onchange = () => {
    pick = null;
    show();
  };
  show();
}
function init() {
  bindLive();
  tabs("#mode", (v) => {
    if ((v === "live") === live) return;
    discard("");
    live = v === "live";
    $("#live").hidden = !live;
    $("#saved").hidden = live;
    pick = null;
    bin = null;
    depth = false;
    $("#layers button").click();
    if (live) launch(false);
    else
      savedPanels().catch(() => {
        if (!live) $("#panels").textContent = "Saved examples unavailable.";
      });
  });
  tabs("#layers", (v) => {
    layer = v;
    show();
  });
  $("#depth").onclick = () => {
    depth = !depth;
    show();
  };
  $("#reset").onclick = () => {
    depth = false;
    bin = null;
    pick = null;
    if (live) {
      settings.reset();
      $("#layers button").click();
      launch(false);
      return;
    }
    $("#circuit").selectedIndex = 0;
    all(".panel select").forEach(
      (s, i) => (s.value = i ? "gasa-064" : "random"),
    );
    $("#layers button").click();
  };
  function choose(e) {
    if (running) {
      stop();
      state();
    }
    const g = e.target.closest(".column");
    if (g) {
      inspectBin(+g.dataset.bin);
      return;
    }
    if (!e.target.classList.contains("cell")) return;
    const svg = e.target.closest("svg"),
      i = Number(e.target.dataset.i);
    pick = pick === i ? null : i;
    show();
    svg.querySelectorAll(".cell")[i].focus({ preventScroll: true });
  }
  $("#panels").onclick = choose;
  $("#panels").onkeydown = (e) => {
    if (["Enter", " "].includes(e.key) && e.target.matches(".cell,.column")) {
      e.preventDefault();
      choose(e);
    }
  };
  launch(false);
}
init();
// Paired differences and confidence limits from docs/v097.md and docs/v098.md.
const studies = [
  [
    [
      [138, -7.1, 254],
      [-202.7, -308.4, -99],
      [-34.4, -136.3, 65.4],
      [-15, -175.5, 141.1],
    ],
    [
      [24.4, -120.6, 169.5],
      [105.1, 19.8, 210.2],
      [110.2, 34.7, 209],
      [100.3, -11.7, 212.4],
    ],
  ],
  [
    [
      [7.69, -3.3, 20.33],
      [6.97, -1.76, 15.39],
      [-1.86, -11.57, 9.07],
    ],
    [
      [7.01, -0.73, 14.45],
      [-0.29, -13.73, 13.22],
      [1.23, -10.12, 13.44],
    ],
  ],
];
function plot() {
  const s = Number($("#study").value),
    limit = s ? 25 : 350;
  const fmt = (n) => (n > 0 ? "+" : "") + n.toFixed(s + 1);
  const pos = (n) => 50 + (50 * n) / limit;
  $("#plot").innerHTML = studies[s][budget]
    .map(
      ([m, l, h], i) =>
        '<div class="row"><strong>' +
        ["Repair", "MoveRank", "Residual", "Live SAGE"][i] +
        '</strong><div class="rail" style="color:' +
        (m > 0 ? "#09736b" : "#cb450d") +
        '"><div class="range" style="left:' +
        pos(l) +
        "%;width:" +
        (pos(h) - pos(l)) +
        '%"></div><div class="dot" style="left:' +
        pos(m) +
        '%"></div></div><code>' +
        fmt(m) +
        " [" +
        fmt(l) +
        ", " +
        fmt(h) +
        "]</code></div>",
    )
    .join("");
  $("#finding").textContent = s
    ? "Every interval includes zero. All four finalists closed 10 of 20 starts at this budget."
    : (budget
        ? "Residual SAGE led by 110.2 ps on average. Removing s38584 reduced that gain to 2.82 ps."
        : "Repair led by 138 ps on average, but its interval includes zero.") +
      " All 90 exploratory placements missed setup.";
  $("#protocol").textContent =
    "Center line = Timing SA (0 ps) · Scale ±" +
    limit +
    " ps · " +
    (s
      ? "s5378, s9234, s13207, s15850 · seeds 75–79"
      : "s35932, s38417, s38584 · seeds 72–74");
}
tabs("#budget", (v) => {
  budget = Number(v);
  plot();
});
$("#study").onchange = plot;
plot();
$("#read").onclick = () => {
  const reader = $("#reader");
  reader.hidden = !reader.hidden;
  $("#read").setAttribute("aria-expanded", String(!reader.hidden));
  $("#read").textContent = reader.hidden ? "Read inline" : "Close reader";
  reader.innerHTML = reader.hidden
    ? ""
    : '<iframe title="SiliconMind research preprint" src="paper.pdf"></iframe>';
};
$("#copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText("pip install siliconmind");
    $("#copied").textContent = "Copied";
  } catch {
    $("#copied").textContent = "Select command to copy";
  }
  setTimeout(() => ($("#copied").textContent = ""), 2500);
};
function nav() {
  const items = all("nav a");
  const active =
    window.innerHeight + scrollY >= document.documentElement.scrollHeight - 2
      ? items.at(-1)
      : items
          .filter((a) => $(a.hash).getBoundingClientRect().top <= 130)
          .at(-1);
  items.forEach((a) => a.classList.toggle("active", a === active));
}
addEventListener("scroll", nav);
nav();
