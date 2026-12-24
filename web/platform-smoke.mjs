import assert from "node:assert/strict";
import { chromium } from "playwright-core";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [1440, 390]) {
    const p = await browser.newPage({
      viewport: { width, height: 930 },
      reducedMotion: width === 390 ? "reduce" : "no-preference",
    });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.setDefaultTimeout(7000);
    await p.goto(process.argv[2]);
    await p.waitForSelector(".cell");
    await p.click(".explode");
    assert.equal(await p.getAttribute(".explode", "aria-pressed"), "true");
    if (process.env.CAPTURE) await p.waitForTimeout(980);
    if (process.env.CAPTURE)
      await p.screenshot({ path: process.env.CAPTURE + "/" + width + ".png" });
    await p.click(".explode");
    assert.equal(await p.locator(".cell").count(), 48);

    const waitState = (text) =>
      p.getByText(text, { exact: true }).first().waitFor();
    await p.click("#step");
    await waitState("Paused");
    assert.match(await p.innerText("#counts"), /^1 \//);
    await p.click("#run");
    await p.waitForFunction(
      () => document.querySelector("#progress").value > 0.04,
    );
    await p.click("#run");
    await waitState("Paused");
    await p.selectOption("#speed", "16");
    await p.click("#run");
    await waitState("Complete");
    assert.match(await p.innerText(".panel:last-child .metrics"), /2,841/);
    if (process.env.CAPTURE) {
      await p
        .locator("#demo")
        .screenshot({ path: process.env.CAPTURE + "/live-" + width + ".png" });
      const download = p.waitForEvent("download");
      await p.click("#export");
      await (
        await download
      ).saveAs(process.env.CAPTURE + "/demo-" + width + ".json");
    }
    await p.selectOption("[name=method]", "gasa-064");
    await p.click("#run");
    await waitState("Complete");
    assert.match(await p.innerText("#inference"), /423 candidates scored/);
    assert.match(await p.innerText(".panel:last-child .metrics"), /2,606/);
    await p.click("#compare");
    await p.waitForSelector("#comparison tbody");
    assert.equal(await p.locator("#comparison tbody tr").count(), 5);
    assert.match(await p.innerText("#comparison .neural"), /2,606/);
    if (process.env.CAPTURE)
      await p
        .locator("#comparison")
        .screenshot({
          path: process.env.CAPTURE + "/compare-" + width + ".png",
        });
    await p.selectOption("#limit", "time");
    await p.click("#compare");
    await p.waitForSelector("#comparison tbody");
    assert.match(await p.innerText("#comparison"), /72 ms per solver/);
    await p.fill("[name=count]", "37");
    await p.fill("[name=seed]", "123");
    await p.fill("[name=start]", "51");
    await p.selectOption("[name=mode]", "clustered");
    await p.selectOption("[name=method]", "gasa-064");
    await p.click("#settings button");
    await waitState("Ready");
    assert.equal(await p.locator(".cell").count(), 74);
    await p.click("#run");
    await waitState("Complete");
    assert.match(await p.innerText("#inference"), /35 of 174 guided/);
    await p.click("[value=saved]");
    await p.waitForSelector(".panel select");
    await p.click("[value=live]");
    await p.waitForSelector(".cell");
    await p.click("[value=saved]");
    await p.waitForSelector(".panel select");
    await p.click(".cell");
    assert.match(await p.innerText("#inspection"), /incident nets/);
    await p.selectOption("#circuit", "random");
    await p.selectOption(".panel select", "multi");
    await p.click("[value=demand]");
    assert.equal(await p.locator(".cell").count(), 128);
    await p.click("#depth");
    assert.equal(await p.locator(".column").count(), 72);
    await p.locator(".column").first().press("Enter");
    assert.equal(await p.locator(".column[aria-pressed=true]").count(), 2);
    assert.match(await p.innerText("#inspection"), /vs/);
    if (process.env.CAPTURE && width === 1440) {
      await p.waitForTimeout(800);
      await p
        .locator("#panels")
        .screenshot({ path: process.env.CAPTURE + "/bins.png" });
    }
    await p.click("[value=fill]");
    await p.click("#depth");
    assert.equal(await p.locator(".cell").count(), 128);
    await p.click("#reset");
    assert.match(await p.innerText(".metrics"), /4,656/);
    await p.selectOption("#study", "1");
    await p.click("#budget button:first-child");
    assert.match(await p.innerText("#plot"), /7.69/);
    await p.click("#read");
    assert.equal(await p.locator("iframe").count(), 1);
    await p.click("#read");
    assert.equal(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      true,
    );
    assert.deepEqual(errors, []);
    console.log(width, "passed");
  }
} finally {
  await browser.close();
}
