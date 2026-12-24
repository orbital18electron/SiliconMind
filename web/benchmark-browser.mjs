// Run against a staged site. Stream individual results into an ignored run folder.
import { chromium } from "playwright-core";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage();
  await page.goto(new URL("examples.json", process.argv[2]).href);
  console.error(
    browser.version(),
    await page.evaluate(() => navigator.userAgent),
  );
  await page.evaluate(() => {
    window.solver = new Worker("/worker.js", { type: "module" });
  });
  const run = (config, rotation) =>
    page.evaluate(
      ({ config, rotation, timed }) =>
        new Promise((resolve, reject) => {
          window.solver.onerror = (e) => reject(Error(e.message));
          window.solver.onmessage = ({ data }) =>
            data.error ? reject(Error(data.error)) : resolve(data.rows);
          window.solver.postMessage({ config, rotation, timed, compare: true });
        }),
      { config, rotation, timed: process.argv.includes("--timed") },
    );
  for (const count of [24, 48, 80])
    await run({ count, mode: "random", seed: 90000, start: 1234 }, 0);
  let i = 0;
  for (const count of [24, 48, 80])
    for (const mode of ["random", "clustered", "hierarchical"])
      for (let j = 0; j < 3; j++) {
        const seed = 130001 + i++;
        for (const start of [301, 302, 303]) {
          const config = { count, mode, seed, start };
          const rows = await run(config, (i + start) % 5);
          console.log(JSON.stringify({ config, rows }));
        }
      }
} finally {
  await browser.close();
}
