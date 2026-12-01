/**
 * Headless UI smoke test + screenshots (for checks and for the report).
 *
 * Needs: backend on :8000, `npm run dev` on :5173, Google Chrome installed.
 * Usage:  npm run ui:smoke -- [log file] [output dir]
 *   defaults: ../data/samples/repairExample.csv, ./screenshots
 */
import { chromium } from "playwright-core";
import { mkdirSync } from "fs";
import { resolve } from "path";

const log = resolve(process.argv[2] ?? "../data/samples/repairExample.csv");
const out = resolve(process.argv[3] ?? "screenshots");
const url = process.env.UI_URL ?? "http://localhost:5173";
mkdirSync(out, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
page.on("pageerror", (e) => errors.push(String(e)));

const wait = (ms = 1200) => page.waitForTimeout(ms);
const shot = async (name) => { await wait(); await page.screenshot({ path: `${out}/${name}.png` }); };
const nodeIds = () => page.evaluate(() => window.__cy.nodes().map((n) => n.id()));
const click = async (id, double = false) => {
  const p = await page.evaluate((id) => {
    const cy = window.__cy, pos = cy.$id(id).renderedPosition(), r = cy.container().getBoundingClientRect();
    return { x: r.left + pos.x, y: r.top + pos.y };
  }, id);
  await (double ? page.mouse.dblclick(p.x, p.y) : page.mouse.click(p.x, p.y));
};
const check = (cond, msg) => { if (!cond) { errors.push(`CHECK FAILED: ${msg}`); } };

await page.goto(url);
await page.setInputFiles('[data-testid="file-input"]', log);
await page.waitForSelector("table.compare", { timeout: 60000 });
await shot("1-top-level");
const top = await nodeIds();
const sub = top.find((id) => id.startsWith("sp::"));
check(sub, "top level has at least one subprocess");

if (sub) {
  await click(sub);
  await wait(300);
  check((await page.locator(".selected-label").count()) === 1, "click selects a node");
  await click(sub, true);
  await wait();
  check((await nodeIds()).length > top.length, "double-click expands");
  await shot("2-one-expanded");
  await page.click("text=Expand all");
  await shot("3-all-expanded");
  await page.click("text=Collapse all");
  await wait();
  check((await nodeIds()).length === top.length, "collapse all restores top level");
  await page.click("text=Before: flat DFG");
  await shot("4-flat");
  await page.click("text=After: level by level");
  await wait();
  await click(sub, true);
  await shot("5-inner-process");
  check((await page.locator(".breadcrumb a").count()) >= 2, "drill-down updates breadcrumb");
}

console.log(errors.length ? `FAILED\n${errors.join("\n")}` : `OK, screenshots in ${out}`);
await browser.close();
process.exit(errors.length ? 1 : 0);
