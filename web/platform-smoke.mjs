import assert from "node:assert/strict";
import { chromium } from "playwright-core";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [1440, 390]) {
    const p = await browser.newPage({
      viewport: { width, height: 930 },
      reducedMotion: "reduce",
    });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.setDefaultTimeout(7000);
    await p.goto(process.argv[2]);
    await p.waitForSelector(".cell");
    if (process.env.CAPTURE)
      await p.screenshot({ path: process.env.CAPTURE + "/" + width + ".png" });
    assert.equal(await p.locator(".cell").count(), 48);
    await p.click(".cell");
    assert.match(await p.innerText("#inspection"), /incident nets/);
    await p.selectOption("#circuit", "random");
    await p.selectOption(".panel select", "multi");
    await p.click("[value=demand]");
    assert.equal(await p.locator(".cell").count(), 128);
    await p.click("[value=fill]");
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
