/** Where the camera starts: pure geometry, unit-tested. */

export interface Box {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface Viewport {
  zoom: number;
  pan: { x: number; y: number };
}

/** Below this zoom node labels are too small to read. */
export const MIN_READABLE_ZOOM = 0.85;
/** Small graphs are not blown up beyond this. */
const MAX_ZOOM = 1.25;
const PADDING = 32;

/** Offset for one axis: centred if everything fits, else `anchor` at `at`, without empty space past the graph's ends. */
function offset(lo: number, hi: number, size: number, zoom: number, anchor: number, at: number): number {
  if ((hi - lo) * zoom <= size - 2 * PADDING) return (size - (lo + hi) * zoom) / 2;
  const wanted = at - anchor * zoom;
  return Math.min(PADDING - lo * zoom, Math.max(size - PADDING - hi * zoom, wanted));
}

/** The whole graph, however small it gets. */
export function fitAll(graph: Box, width: number, height: number): Viewport {
  const fit = Math.min((width - 2 * PADDING) / (graph.x2 - graph.x1), (height - 2 * PADDING) / (graph.y2 - graph.y1));
  const zoom = Math.min(MAX_ZOOM, Math.max(0.01, fit));
  return {
    zoom,
    pan: { x: (width - (graph.x1 + graph.x2) * zoom) / 2, y: (height - (graph.y1 + graph.y2) * zoom) / 2 },
  };
}

/**
 * The whole graph if its labels stay readable. A long left-to-right process does
 * not fit, so then zoom to a readable size and begin at `anchor` (the start
 * node, or the subprocess the user just opened).
 */
export function readableView(graph: Box, anchor: Box, width: number, height: number): Viewport {
  const all = fitAll(graph, width, height);
  if (all.zoom >= MIN_READABLE_ZOOM) return all;
  const zoom = MIN_READABLE_ZOOM;
  return {
    zoom,
    pan: {
      x: offset(graph.x1, graph.x2, width, zoom, anchor.x1, PADDING),
      y: offset(graph.y1, graph.y2, height, zoom, (anchor.y1 + anchor.y2) / 2, height / 2),
    },
  };
}
