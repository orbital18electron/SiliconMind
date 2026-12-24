// A schematic package illustration. Experiment geometry is drawn separately in app.js.
const canvas = document.querySelector("#chip"),
  ctx = canvas.getContext("2d");
ctx.scale(2, 2);
let seed = 391;
function rand() {
  seed = (seed * 16807) % 2147483647;
  return seed / 2147483647;
}
function point(x, y, z = 0) {
  return [370 + x - y, 321 + (x + y) * 0.55 - z];
}
function path(points, color, width = 0) {
  ctx.beginPath();
  points.forEach(([x, y, z]) => ctx.lineTo(...point(x, y, z)));
  if (width) {
    ctx.lineWidth = width;
    ctx.strokeStyle = color;
    ctx.stroke();
  } else {
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
  }
}
function plane(x, y, w, h, z, col) {
  path(
    [
      [x, y, z],
      [x + w, y, z],
      [x + w, y + h, z],
      [x, y + h, z],
    ],
    col,
  );
}
function block(x, y, w, h, z, d, col, left = "#252628", right = "#101114") {
  path(
    [
      [x, y + h, z],
      [x + w, y + h, z],
      [x + w, y + h, z + d],
      [x, y + h, z + d],
    ],
    left,
  );
  path(
    [
      [x + w, y, z],
      [x + w, y + h, z],
      [x + w, y + h, z + d],
      [x + w, y, z + d],
    ],
    right,
  );
  plane(x, y, w, h, z + d, col);
}
function ring(r, z, color, width = 1) {
  path(
    [
      [-r, -r, z],
      [r, -r, z],
      [r, r, z],
      [-r, r, z],
      [-r, -r, z],
    ],
    color,
    width,
  );
}
function turn(x, y, k, z = 0) {
  for (let i = 0; i < k; i++) [x, y] = [-y, x];
  return [x, y, z];
}
const glow = [];
for (let k = 0; k < 4; k++)
  for (let i = -14; i <= 14; i++) {
    const y = i * 8,
      s = Math.sign(i),
      a = 155 + rand() * 64,
      b = 18 + rand() * 70;
    const line = [
      [115, y],
      [a, y],
      [a + b, y + s * b],
      [a + b + 30 + rand() * 125, y + s * b],
    ].map((p) => turn(...p, k));
    const lit = rand() < 0.24;
    path(line, lit ? "#f97839" : "#b6bbb9", lit ? 1.45 : 0.85);
    const [x1, y1] = point(...line.at(-1));
    ctx.beginPath();
    ctx.arc(x1, y1, lit ? 3.2 : 2, 0, 7);
    ctx.fillStyle = lit ? "#fa6021" : "#9fa6a6";
    ctx.fill();
    if (lit) glow.push(line.map((p) => point(...p)));
  }
// Cache the board and three independent planes at device resolution.
const planes = [];
function capture() {
  const surface = document.createElement("canvas");
  surface.width = canvas.width;
  surface.height = canvas.height;
  surface.getContext("2d").drawImage(canvas, 0, 0);
  planes.push(surface);
  ctx.clearRect(0, 0, 800, 600);
}
capture();
ctx.shadowColor = "#18150fa0";
ctx.shadowBlur = 58;
ctx.shadowOffsetY = 40;
plane(-122, -122, 244, 244, 0, "#191919");
ctx.shadowColor = "transparent";
for (let k = 0; k < 2; k++)
  for (let i = -119; i < 120; i += 6) {
    const x = k ? 121 : i,
      y = k ? i : 121;
    block(x, y, k ? 15 : 3, k ? 3 : 15, -1, 5, "#f1b680", "#9b5323", "#733514");
  }
function layer(r, z, d, c) {
  block(-r, -r, 2 * r, 2 * r, z, d, c);
}
layer(126, 4, 13, "#393a3d");
ring(126, 17, "#6b7074");
layer(122, 17, 3, "#d8793b");
ring(122, 20, "#ffbc76", 2);
// Contact grid on the copper substrate, visible in the exploded view.
for (let i = -110; i <= 110; i += 10)
  for (let j = -110; j <= 110; j += 10) {
    plane(i - 3, j - 3, 6, 6, 20, "#98481e");
    plane(i - 2, j - 2, 4, 4, 20, "#ffc181");
  }
capture();
layer(118, 21, 16, "#1d2024");
for (let i = -114; i < 115; i += 4) {
  plane(i, 116, 1, 2, 37, "#b3a289");
  plane(116, i, 2, 1, 37, "#b3a289");
  path(
    [
      [i, 118, 22],
      [i, 118, 37],
    ],
    "#535355",
    1.5,
  );
  path(
    [
      [118, i, 22],
      [118, i, 37],
    ],
    "#3d3e41",
    1.5,
  );
}
ring(118, 37, "#747679", 1.3);
for (let k = 0; k < 4; k++)
  for (let i = -109; i <= 109; i += 4) {
    const col = rand() < 0.35 ? "#f78a47" : "#979792";
    path(
      [
        [88, i * 0.8],
        [101, i * 0.8],
        [111, i],
        [115, i],
      ].map((p) => turn(...p, k, 37)),
      col,
      0.92,
    );
    path([turn(110, i, k, 37), turn(114, i, k, 37)], "#ebbd8a", 2);
  }
for (let k = 0; k < 4; k++)
  for (let i = -17; i <= 17; i++) {
    const end = 32 + Math.abs(i) * 3;
    path(
      [
        [93, i * 4.8],
        [end, i * 4.8],
        [end - 14, i * 3.4],
        [26, i * 3.4],
      ].map((p) => turn(...p, k, 37)),
      i % 5 ? "#686c72" : "#ff8d45",
      1.3,
    );
    const [x, y] = turn(26, i * 3.4, k);
    plane(x - 1, y - 1, 2, 2, 37, "#ffcc83");
  }
capture();
layer(100, 37, 7, "#444549");
ring(99, 44, "#9c9a90", 1.3);
layer(96, 44, 4, "#15181c");
ring(95, 48, "#ee8449", 1.3);
for (let i = -90; i < 91; i += 2) {
  path(
    [
      [i, -92, 48],
      [i, 92, 48],
    ],
    "#46474a",
    0.55,
  );
  path(
    [
      [-92, i, 48],
      [92, i, 48],
    ],
    "#45484d",
    0.6,
  );
}
function tile(x, y, w, h, level = 0) {
  if (level < 4 && Math.max(w, h) > 19 && rand() > 0.16) {
    const cut = 0.32 + rand() * 0.34;
    if (w > h) {
      tile(x, y, w * cut - 1, h, level + 1);
      tile(x + w * cut, y, w * (1 - cut), h, level + 1);
    } else {
      tile(x, y, w, h * cut - 1, level + 1);
      tile(x, y + h * cut, w, h * (1 - cut), level + 1);
    }
    return;
  }
  const hot = rand() < 0.27,
    d = hot ? 5 : 2 + rand() * 3;
  block(
    x,
    y,
    w,
    h,
    48,
    d,
    hot
      ? "#ff651c"
      : ["#434951", "#292d32", "#686b6b", "#343739"][Math.floor(rand() * 4)],
    hot ? "#cb3f0a" : "#191c20",
    hot ? "#90330c" : "#111214",
  );
  for (let i = 1; i < w - 1; i += 2)
    for (let j = 1; j < h - 1; j += 3) {
      plane(
        x + i,
        y + j,
        1,
        1.8,
        48 + d,
        hot ? "#ffa75d" : rand() > 0.35 ? "#85898b" : "#242729",
      );
    }
  path(
    [
      [x + w, y, 48 + d],
      [x, y, 48 + d],
      [x, y + h, 48 + d],
    ],
    hot ? "#ffe2b6" : "#b2b3af",
    0.65,
  );
}
for (let i = -1; i <= 1; i++)
  for (let j = -1; j <= 1; j++)
    if (i || j) tile(i * 61 - 29, j * 61 - 29, 58, 58);
for (let k = 0; k < 4; k++)
  for (let i = -2; i < 3; i++) {
    path(
      [
        [20, i * 1.25],
        [30 + i * 1.25, i * 1.25],
        [30 + i * 1.25, 30 + i * 1.25],
        [91, 30 + i * 1.25],
      ].map((p) => turn(...p, k, 54)),
      i % 2 ? "#ff5a10" : "#ffb464",
      0.9,
    );
  }
layer(29, 48, 8, "#252525");
ring(29, 56, "#ff9857", 1.5);
ctx.shadowColor = "#ff5318";
ctx.shadowBlur = 32;
plane(-26, -26, 52, 52, 57, "#ff520a");
ctx.shadowColor = "transparent";
for (let x = -24; x < 24; x += 3)
  for (let y = -24; y < 24; y += 3)
    plane(x, y, 2.5, 2.5, 57, rand() < 0.5 ? "#ff7623" : "#ff8738");
ring(26, 58, "#ffdf9c", 1.6);
for (let i = 0; i < 3; i++)
  path(
    [
      [-14, 7 - i * 6, 59],
      [0, 15 - i * 6, 59],
      [14, 7 - i * 6, 59],
    ],
    "#fff5da",
    2.7,
  );
capture();
const mask = ctx.createRadialGradient(370, 300, 255, 370, 300, 382);
mask.addColorStop(0, "#000");
mask.addColorStop(1, "#0000");
const motion = matchMedia("(prefers-reduced-motion: reduce)");
const toggle = document.querySelector(".explode");
let spread = 0,
  target = 0,
  visible = true,
  frame,
  previous = 0;
function render(t) {
  ctx.clearRect(0, 0, 800, 600);
  ctx.drawImage(planes[0], 0, 0, 800, 600);
  ctx.globalCompositeOperation = "destination-in";
  ctx.fillStyle = mask;
  ctx.fillRect(0, 0, 800, 600);
  ctx.globalCompositeOperation = "source-over";
  if (!motion.matches) {
    glow.forEach((l, i) => {
      const f = ((t / 2300 + i * 0.37) % 1) * 3,
        a = Math.floor(f),
        v = f - a;
      const x = l[a][0] * (1 - v) + l[a + 1][0] * v,
        y = l[a][1] * (1 - v) + l[a + 1][1] * v;
      if (
        Math.hypot(x - 370, y - 300) > 310 ||
        Math.abs(x - 370) + Math.abs(y - 295) * 1.8 < 265
      )
        return;
      ctx.fillStyle = "#ff5518";
      ctx.beginPath();
      ctx.arc(x, y, 2.2, 0, 7);
      ctx.fill();
    });
  }

  const lift = motion.matches ? 0 : 3 * Math.sin(t / 850);
  const offsets = [
    49 * spread,
    -10 * spread,
    -99 * spread + lift * (1 - spread),
  ];
  for (let k = 0; k < 3; k++) {
    if (k && spread > 0.05) {
      const r = k === 1 ? 113 : 94;
      for (const x of [-r, r])
        for (const y of [-r, r]) {
          const z = k === 1 ? 21 : 37;
          path(
            [
              [x, y, z - offsets[k - 1]],
              [x, y, z - offsets[k]],
            ],
            "#fe692c",
            1.35,
          );
        }
    }
    ctx.drawImage(planes[k + 1], 0, offsets[k], 800, 600);
  }
}
function animate(t) {
  if (!visible) return;
  if (t - previous >= 32 || motion.matches) {
    const dt = Math.min(60, t - previous);
    previous = t;
    spread = motion.matches
      ? target
      : spread + (target - spread) * (1 - Math.exp(-dt / 155));
    if (Math.abs(target - spread) < 0.001) spread = target;
    render(t);
  }
  if (!motion.matches) frame = requestAnimationFrame(animate);
}
function resume() {
  cancelAnimationFrame(frame);
  previous = performance.now() - 34;
  animate(performance.now());
}
toggle.onclick = () => {
  target = 1 - target;
  toggle.setAttribute("aria-pressed", String(!!target));
  toggle.querySelector("span").textContent = target
    ? "Assemble chip"
    : "Separate layers";
  resume();
};
motion.addEventListener("change", resume);
new IntersectionObserver(([entry]) => {
  visible = entry.isIntersecting;
  resume();
}).observe(canvas);
resume();
