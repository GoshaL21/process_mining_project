import { describe, expect, it } from "vitest";
import { fitAll, MIN_READABLE_ZOOM, readableView, type Box, type Viewport } from "./viewport";

const W = 1000;
const H = 800;
const onScreen = (b: Box, v: Viewport) => ({
  left: b.x1 * v.zoom + v.pan.x,
  right: b.x2 * v.zoom + v.pan.x,
  top: b.y1 * v.zoom + v.pan.y,
  bottom: b.y2 * v.zoom + v.pan.y,
});

describe("readableView", () => {
  const start: Box = { x1: 0, y1: 180, x2: 40, y2: 220 };

  it("shows and centres a graph that fits", () => {
    const g: Box = { x1: 0, y1: 0, x2: 900, y2: 400 };
    const r = onScreen(g, readableView(g, start, W, H));
    expect(r.left).toBeGreaterThanOrEqual(0);
    expect(r.left).toBeCloseTo(W - r.right);
    expect(r.top).toBeCloseTo(H - r.bottom);
  });

  it("starts at the left with readable labels when the process is too long", () => {
    const g: Box = { x1: 0, y1: 0, x2: 5000, y2: 400 };
    const v = readableView(g, start, W, H);
    expect(v.zoom).toBe(MIN_READABLE_ZOOM);
    expect(onScreen(g, v).left).toBeCloseTo(32);
    expect(onScreen(g, v).right).toBeGreaterThan(W);
  });

  it("moves to the anchor, but not past the end of the graph", () => {
    const g: Box = { x1: 0, y1: 0, x2: 5000, y2: 400 };
    const middle: Box = { x1: 2000, y1: 0, x2: 2500, y2: 400 };
    expect(onScreen(middle, readableView(g, middle, W, H)).left).toBeCloseTo(32);
    const last: Box = { x1: 4900, y1: 0, x2: 5000, y2: 400 };
    expect(onScreen(g, readableView(g, last, W, H)).right).toBeCloseTo(W - 32);
  });

  it("fitAll shows everything at any size", () => {
    const g: Box = { x1: 0, y1: 0, x2: 50000, y2: 400 };
    const r = onScreen(g, fitAll(g, W, H));
    expect(r.left).toBeGreaterThanOrEqual(0);
    expect(r.right).toBeLessThanOrEqual(W);
  });
});
