const $ = (s) => document.querySelector(s);
const all = (s) => [...document.querySelectorAll(s)];
const methods = {
  random: "Random",
  greedy: "Greedy",
  anneal: "Simulated annealing",
  multi: "Multi-objective",
  "gasa-064": "GASA · GraphSAGE",
};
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
  const c = data[$("#circuit").value];
  all(".column").forEach((g) =>
    g.setAttribute("aria-pressed", String(+g.dataset.bin === i)),
  );
  const scores = all(".panel select").map((s) =>
    c.results[s.value][layer][i].toFixed(3),
  );
  $("#inspection").textContent =
    "Bin (" +
    ((i % 6) + 1) +
    ", " +
    (Math.floor(i / 6) + 1) +
    ") · " +
    scores.join(" vs ");
}
function show() {
  const raised = depth && layer !== "nets";
  $("#depth").hidden = layer === "nets";
  $("#depth").setAttribute("aria-pressed", String(raised));
  $("#depth").textContent = raised ? "2D view" : "3D view";

  const c = data[$("#circuit").value],
    W = c.width,
    H = c.height;
  const layouts = all(".panel select").map((s) => c.results[s.value]);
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
async function init() {
  data = await fetch("examples.json").then((r) => r.json());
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
    $("#circuit").selectedIndex = 0;
    all(".panel select").forEach(
      (s, i) => (s.value = i ? "gasa-064" : "random"),
    );
    $("#layers button").click();
  };
  function choose(e) {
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
  show();
}
init().catch(
  () =>
    ($("#panels").textContent =
      "Could not load the layouts. Refresh to retry."),
);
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
