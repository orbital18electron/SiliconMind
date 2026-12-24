// Exercise the running local workbench, leaving one real comparison in history.
import assert from "node:assert/strict";
import { chromium } from "playwright-core";
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 990 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.setDefaultTimeout(15000);
  const button = (name) => page.getByRole("button", { name, exact: true });
  const click = (name) => button(name).click();
  const grab = async (name) => {
    if (process.env.CAPTURE)
      await page.screenshot({
        path: process.env.CAPTURE + "/" + name + ".png",
        fullPage: true,
      });
  };
  await page.goto(process.env.SILICONMIND_URL || "http://127.0.0.1:8070");
  await page.waitForSelector(".metrics");
  await page.waitForSelector(".primary:enabled");
  await click("Reset parameters");
  const neural =
    (await page.locator("select").nth(1).inputValue()) === "gasa-064";
  await click("Equal time");
  await page.getByLabel("Cells", { exact: true }).fill("64");
  await page.getByLabel("Design seed").fill("63018");
  await page.getByLabel("Place seed").fill("918");
  await page
    .locator("select")
    .nth(2)
    .selectOption(neural ? "gasa-063" : "weighted-sa");
  const running = page.waitForResponse((r) => r.url().endsWith("/api/run"));
  await click("Run experiment");
  assert.equal((await running).status(), 200);
  await page.waitForSelector(".primary:enabled");
  assert.equal(await page.locator(".error,.note").count(), 0);
  assert.equal(await page.locator(".cell").count(), 128);
  await page.mouse.move(0, 0);
  await grab("workbench");
  console.log(await page.locator(".detail").innerText());
  await click("Congestion");
  await page.waitForSelector(".heatkey");
  await grab("congestion");
  await click("Density");
  assert.match(await page.locator(".heatkey").innerText(), /Cell area/);
  await click("Placement");
  await page.getByRole("switch", { name: "Nets" }).click();
  await page.getByRole("switch", { name: "Nets" }).click();
  await page.locator(".panel .icon").first().click();
  await page.locator(".expanded").waitFor();
  await page.locator('.expanded [title="Zoom in"]').click();
  await page.locator('.expanded [title="Fit die"]').click();
  await page.keyboard.press("Escape");
  await page.locator(".cell").first().click();
  await page.getByText("GraphSAGE move predictions").waitFor();
  if (neural) await page.locator("dialog tbody tr").first().waitFor();
  await grab("inspector");
  await click("Close");
  await click("Export");
  const downloaded = page.waitForEvent("download");
  await click("Metrics · CSV");
  assert.match((await downloaded).suggestedFilename(), /\.csv$/);
  await click("Close");
  await click("Benchmarks");
  await page.getByText("v0.6.4 · Equal runtime").waitFor();
  if (await page.locator("tbody").count()) {
    await grab("benchmark");
    if (await button("Mapped").count()) await click("Mapped");
  }
  if (process.env.FRESH_WORKBENCH) {
    await click("OpenROAD");
    await page.getByText("No local OpenROAD studies yet").waitFor();
    await click("Refresh studies");
    await page.getByText("No local OpenROAD studies yet").waitFor();
  }
  await click("History");
  await page.locator(".saved").first().click();
  await page.waitForSelector(".metrics");
  assert.equal(await page.locator(".note").count(), 0);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(
    await page.evaluate(() => document.documentElement.scrollWidth),
    390,
  );
  await grab("mobile");
  await click("Import netlist");
  await page.locator("dialog input[type=file]").setInputFiles({
    name: "test.json",
    mimeType: "application/json",
    buffer: Buffer.from("{}"),
  });
  await click("Import circuit");
  await page.locator("dialog [role=alert]").waitFor();
  await click("Close");
  assert.deepEqual(errors, []);
  console.log("Desktop and mobile smoke checks passed");
} finally {
  await browser.close();
}
