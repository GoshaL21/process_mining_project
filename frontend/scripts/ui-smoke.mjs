/**
 * Headless UI smoke test + screenshots (for checks and for the report).
 *
 * Needs: backend on :8000, `npm run dev` on :5173, Google Chrome installed.
 * Usage:  npm run ui:smoke -- [log file] [output dir] [--llm]
 *   defaults: ../data/samples/repairExample.csv, ./screenshots
 *   --llm    turn on "LLM names" before uploading and check the naming UI
 *            (works with or without an API key: without one, fallback names
 *            and a note are expected)
 *   --activity-filter=0.05 / --edge-filter=0.05
 *            set the filter sliders before uploading (fractions, 0..0.5)
 * Also checks that the column dialog opens for a CSV whose columns are not
 * recognised, and that every view runs from Start (left) to End (right)
 * without disconnected nodes.
 * Env: UI_URL (default http://localhost:5173), UI_TIMEOUT_MS (how long to
 *      wait for the first decomposition; default 60000, raise for big logs)
 */
import { chromium } from "playwright-core";
import { mkdirSync } from "fs";
import { basename, resolve } from "path";

const args = process.argv.slice(2);
const useLlm = args.includes("--llm");
const [logArg, outArg] = args.filter((a) => !a.startsWith("--"));
const log = resolve(logArg ?? "../data/samples/repairExample.csv");
const out = resolve(outArg ?? "screenshots");
const url = process.env.UI_URL ?? "http://localhost:5173";
const timeout = Number(process.env.UI_TIMEOUT_MS ?? 60000);
const flag = (name) => {
  const a = args.find((x) => x.startsWith(`--${name}=`));
  return a === undefined ? 0 : Number(a.split("=")[1]);
};
const filters = { "Activity filter": flag("activity-filter"), "Edge filter": flag("edge-filter") };
mkdirSync(out, { recursive: true });

const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: 1500, height: 900 } });
page.setDefaultTimeout(timeout); // clicks wait for the main thread; ELK on big graphs can block it
const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
page.on("pageerror", (e) => errors.push(String(e)));

/** Wait until the graph is laid out and the camera stands still. */
const settle = async () => {
  await page.waitForTimeout(100); // let React hand the new graph to Cytoscape
  await page.waitForFunction(() => {
    const cy = window.__cy;
    return cy?.nodes().nonempty() && !document.querySelector(".status") && cy.elements(".unplaced").empty() && !cy.animated();
  });
  await page.waitForTimeout(200); // opacity transitions
};
const t0 = Date.now();
const timings = {};
const shot = async (name) => {
  await settle();
  await page.screenshot({ path: `${out}/${name}.png` });
  await checkGraph(name);
  timings[name] = Math.round((Date.now() - t0) / 1000);
};
const nodeIds = () => page.evaluate(() => window.__cy.nodes().map((n) => n.id()));
const click = async (id, double = false) => {
  const p = await page.evaluate((id) => {
    const cy = window.__cy, pos = cy.$id(id).renderedPosition(), r = cy.container().getBoundingClientRect();
    return { x: r.left + pos.x, y: r.top + pos.y };
  }, id);
  await (double ? page.mouse.dblclick(p.x, p.y) : page.mouse.click(p.x, p.y));
};
const check = (cond, msg) => { if (!cond) { errors.push(`CHECK FAILED: ${msg}`); } };
/** Every view runs from Start on the left to End on the right and has no loose nodes. */
const checkGraph = async (view) => {
  const wrong = await page.evaluate(() => {
    const leaves = window.__cy.nodes().filter((n) => !n.isParent());
    const box = (n) => n.boundingBox({ includeLabels: false });
    const start = leaves.filter('[type = "start"]'), end = leaves.filter('[type = "end"]');
    const ids = (nodes) => nodes.map((n) => n.id());
    return {
      disconnected: ids(leaves.filter((n) => n.connectedEdges().filter((e) => !e.isLoop()).empty())),
      leftOfStart: start.empty() ? [] : ids(leaves.filter((n) => box(n).x1 < box(start).x1 - 1)),
      rightOfEnd: end.empty() ? [] : ids(leaves.filter((n) => box(n).x2 > box(end).x2 + 1)),
    };
  });
  for (const [problem, nodes] of Object.entries(wrong)) check(nodes.length === 0, `${view}: ${problem}: ${nodes.join(", ")}`);
};

await page.goto(url);

// Column dialog: a CSV with unknown headers asks for its columns instead of failing.
const dialog = page.locator('[data-testid="column-dialog"]');
await page.setInputFiles('[data-testid="file-input"]', {
  name: "unknown-columns.csv",
  mimeType: "text/csv",
  buffer: Buffer.from("Ticket,What,Closed On\n1,open,2024-01-01 10:00\n1,close,2024-01-02 10:00\n"),
});
await dialog.waitFor();
errors.splice(0, errors.length, ...errors.filter((e) => !e.includes("422"))); // the browser logs the expected 422
for (const [role, column] of [["case_id", "Ticket"], ["activity", "What"], ["timestamp", "Closed On"]]) {
  await dialog.locator(`[data-role="${role}"]`).selectOption(column);
}
await dialog.locator("button[type=submit]").click();
await dialog.waitFor({ state: "detached" });
await settle();
check((await page.locator(".pairs dd").allTextContents()).join() === "Ticket,What,Closed On", "the chosen columns are used");
await checkGraph("column dialog");

if (useLlm) await page.check('[data-testid="llm-toggle"]');
for (const [label, value] of Object.entries(filters)) {
  // range sliders: fill() sets the value and fires the input event React listens to
  if (value <= 0) continue;
  const slider = page.locator(`label:has-text("${label}") input[type=range]`);
  await slider.fill(String(value));
  // a slider snaps to its step: make sure the value really is the one requested
  check(Math.abs(Number(await slider.inputValue()) - value) < 1e-9, `${label} set to ${value}`);
}
await page.setInputFiles('[data-testid="file-input"]', log);
await page.locator(".log-name", { hasText: basename(log) }).waitFor({ timeout });
await page.waitForFunction(() => !document.querySelector(".status"), null, { timeout });
const summary = { llm: useLlm, llmNamed: 0, subprocesses: 0, notes: [], seconds_until_screenshot: timings };
await shot("1-top-level");
const top = await nodeIds();
const sub = top.find((id) => id.startsWith("sp::"));
check(sub, "top level has at least one subprocess");

if (sub) {
  await click(sub);
  await page.waitForTimeout(400); // longer than a double-click, so the next click counts on its own
  check((await page.locator(".selected-label").count()) === 1, "click selects a node");
  check((await page.locator('[data-testid="activity-list"] li').count()) > 0, "side panel lists the activities");
  const labels = await page.evaluate(() =>
    window.__cy.nodes('[type = "subprocess"]').map((n) => n.data("display")),
  );
  summary.subprocesses = labels.length;
  summary.llmNamed = labels.filter((l) => l.includes("✦")).length;
  summary.notes = await page.locator(".warnings li").allTextContents();
  if (useLlm) {
    const explained = summary.notes.some((t) => t.includes("LLM"));
    check(summary.llmNamed > 0 || explained, "LLM names shown, or a note explains the fallback");
    if (summary.llmNamed > 0) check((await page.locator(".selected-label .llm-badge").count()) === 1, "LLM badge in side panel");
    await shot("0-llm-selected");
  } else {
    check(summary.llmNamed === 0, "no LLM marker when naming is off");
  }
  await click(sub, true);
  await settle();
  check((await nodeIds()).length > top.length, "double-click expands");
  await shot("2-one-expanded");
  const expandAll = page.getByRole("button", { name: "Expand all" });
  if (await expandAll.isEnabled()) await expandAll.click(); // disabled if the only subprocess is already open
  await shot("3-all-expanded");
  await page.click("text=Collapse all");
  await settle();
  check((await nodeIds()).length === top.length, "collapse all restores top level");
  await page.click("text=Before: flat DFG");
  await shot("4-flat");
  const notice = page.locator('[data-testid="dense-notice"]');
  if (await notice.count()) summary.denseNotice = (await notice.textContent()).trim();
  await page.click("text=After: level by level");
  await settle();
  await click(sub, true);
  await shot("5-inner-process");
  check((await page.locator(".breadcrumb button").count()) >= 2, "drill-down updates breadcrumb");
}

console.log(JSON.stringify(summary));
console.log(errors.length ? `FAILED\n${errors.join("\n")}` : `OK, screenshots in ${out}`);
await browser.close();
process.exit(errors.length ? 1 : 0);
