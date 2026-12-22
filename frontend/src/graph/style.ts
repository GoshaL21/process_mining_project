/** Cytoscape stylesheet and ELK layout for all three graph modes. Colours come from styles.css. */
import type cytoscape from "cytoscape";
import type { NodeSingular } from "cytoscape";

export const FONT_FAMILY = "IBM Plex Sans Condensed";
const LABEL = { size: 12, weight: 500, line: 1.25 };
const TITLE = { size: 13, weight: 600 };
export const LABEL_FONT = `${LABEL.weight} ${LABEL.size}px "${FONT_FAMILY}"`;
export const TITLE_FONT = `${TITLE.weight} ${TITLE.size}px "${FONT_FAMILY}"`;

const NODE_WIDTH = 148;
const TEXT_WIDTH = NODE_WIDTH - 16;
/** Space between an expanded subprocess and its children; the title sits in it. */
const BOX_PADDING = 32;
const TITLE_INSET = 12;

let measureCtx: CanvasRenderingContext2D | null = null;

function textWidth(text: string, font: string): number {
  measureCtx ??= document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length * 7;
  measureCtx.font = font;
  return measureCtx.measureText(text).width;
}

/** Number of lines `text` takes in a node (greedy word wrap, like Cytoscape's). */
function lineCount(text: string, font: string): number {
  let lines = 0;
  for (const paragraph of text.split("\n")) {
    let line = "";
    lines += 1;
    for (const word of paragraph.split(" ")) {
      const longer = line ? `${line} ${word}` : word;
      if (line && textWidth(longer, font) > TEXT_WIDTH) {
        lines += 1;
        line = word;
      } else line = longer;
    }
  }
  return lines;
}

/** Height that fits the wrapped label of an activity or a collapsed subprocess. */
export function nodeHeight(display: string, collapsed: boolean): number {
  const lines = lineCount(display, collapsed ? TITLE_FONT : LABEL_FONT);
  return Math.ceil(lines * (collapsed ? TITLE.size : LABEL.size) * LABEL.line) + (collapsed ? 22 : 14);
}

/** `text-margin-x` that moves the title of an expanded subprocess into the top-left corner of its box. */
export const titleShift = (display: string): number => textWidth(display, TITLE_FONT) + TITLE_INSET;

/**
 * Draw an expanded subprocess as large as ELK planned it. By default Cytoscape
 * wraps the box around the child nodes only, so edges routed above or below
 * them would leave the box or cross its title.
 */
export function applyBoxSize(box: NodeSingular): void {
  type Rect = { x: number; y: number; width: number; height: number };
  const planned = box.scratch("elk") as Rect;
  const children = box.children().map((n) => n.scratch("elk") as Rect);
  const left = Math.min(...children.map((c) => c.x)) - BOX_PADDING;
  const top = Math.min(...children.map((c) => c.y)) - BOX_PADDING;
  const right = planned.width - BOX_PADDING - Math.max(...children.map((c) => c.x + c.width));
  const bottom = planned.height - BOX_PADDING - Math.max(...children.map((c) => c.y + c.height));
  const share = (a: number, b: number) => `${a + b > 0 ? (100 * a) / (a + b) : 50}%`;
  box.style({
    "min-width": `${planned.width - 2 * BOX_PADDING}px`,
    "min-width-bias-left": share(left, right),
    "min-width-bias-right": share(right, left),
    "min-height": `${planned.height - 2 * BOX_PADDING}px`,
    "min-height-bias-top": share(top, bottom),
    "min-height-bias-bottom": share(bottom, top),
  });
}

export function graphStyle(): cytoscape.StylesheetJson {
  const root = getComputedStyle(document.documentElement);
  const token = (name: string) => root.getPropertyValue(`--${name}`).trim();
  return [
    {
      selector: "node",
      style: {
        label: "data(display)",
        "text-wrap": "wrap",
        "text-max-width": `${TEXT_WIDTH}px`,
        "text-valign": "center",
        "text-halign": "center",
        "font-family": FONT_FAMILY,
        "font-size": LABEL.size,
        "font-weight": LABEL.weight,
        "line-height": LABEL.line,
        color: token("ink"),
        shape: "round-rectangle",
        "corner-radius": "6px",
        width: NODE_WIDTH,
        height: "data(height)",
        "background-color": token("activity-fill"),
        "border-width": 1,
        "border-color": token("activity-line"),
        "overlay-opacity": 0,
        "transition-property": "opacity",
        "transition-duration": 150,
      },
    },
    {
      selector: 'node[type = "start"], node[type = "end"]',
      style: { shape: "ellipse", width: 44, height: 44, "background-color": token("start-fill"), "border-color": token("start-line") },
    },
    { selector: 'node[type = "end"]', style: { "background-color": token("end-fill"), "border-color": token("end-line") } },
    {
      // collapsed subprocess = one supernode, drawn as a stack: there is more inside
      selector: "node.collapsed",
      style: {
        "background-color": token("subprocess-fill"),
        "border-color": token("subprocess-line"),
        "border-width": 1.5,
        color: token("subprocess-ink"),
        "font-size": TITLE.size,
        "font-weight": TITLE.weight,
        ghost: "yes",
        "ghost-offset-x": 4,
        "ghost-offset-y": 4,
        "ghost-opacity": 0.45,
      },
    },
    {
      // expanded subprocess = compound box around its children
      selector: "node.expanded",
      style: {
        "background-color": token("subprocess-fill"),
        "background-opacity": 0.28,
        "border-color": token("subprocess-line"),
        "border-style": "dashed",
        "border-width": 1.5,
        "corner-radius": "10px",
        // Title in the top-left corner inside the box. "left" puts the label just outside
        // the left border; titleShift (text width + inset) moves it back inside.
        "text-wrap": "none",
        "text-valign": "top",
        "text-halign": "left",
        "text-margin-x": (ele: NodeSingular) => ele.data("titleShift") as number,
        "text-margin-y": 24,
        "font-size": TITLE.size,
        "font-weight": TITLE.weight,
        color: token("subprocess-ink"),
        padding: `${BOX_PADDING}px`,
      },
    },
    { selector: "node:selected", style: { "border-width": 3, "border-color": token("focus") } },
    {
      selector: "edge",
      style: {
        width: "data(width)",
        label: "data(label)",
        "font-family": FONT_FAMILY,
        "font-size": 11,
        "font-weight": LABEL.weight,
        color: token("ink"),
        "text-background-color": token("canvas"),
        "text-background-opacity": 0.9,
        "text-background-padding": "2px",
        "text-background-shape": "roundrectangle",
        "curve-style": "bezier",
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.8,
        "line-color": token("edge"),
        "target-arrow-color": token("edge"),
        "overlay-opacity": 0,
        "transition-property": "opacity",
        "transition-duration": 150,
      },
    },
    { selector: "edge.aggregated", style: { "line-color": token("edge-aggregated"), "target-arrow-color": token("edge-aggregated") } },
    { selector: "edge.loop", style: { "loop-direction": "0deg", "loop-sweep": "50deg", "control-point-step-size": 44 } },
    { selector: ".faded", style: { opacity: 0.18 } },
    { selector: ".unplaced", style: { opacity: 0, "transition-duration": 0 } },
  ] as cytoscape.StylesheetJson;
}

/**
 * Node placement: NETWORK_SIMPLEX keeps small graphs tidier but does not scale: it needs about
 * 10 s for the 176 edges of BPI 2017 and 50 s for the 445 of BPI 2019, and
 * blocks the browser meanwhile. BRANDES_KOEPF needs 1 s and 2 to 4 s.
 */
const SIMPLEX_EDGE_LIMIT = 100;

/**
 * ELK "layered" layout, left to right, for nested compound nodes. The edges
 * follow ELK's own routes, which go around nodes: a straight line between two
 * nodes can disappear behind a third one, which then looks disconnected.
 */
export const layoutFor = (edgeCount: number) => ({
  name: "elk",
  nodeDimensionsIncludeLabels: false,
  fit: false, // GraphView moves the camera
  animate: false, // GraphView animates from the previous positions
  useElkEdgeGeometry: true,
  elkEdgeRadius: 8,
  nodeLayoutOptions: (node: NodeSingular) => {
    if (node.isParent()) {
      const p = BOX_PADDING;
      return {
        "elk.padding": `[top=${p},left=${p},bottom=${p},right=${p}]`,
        "elk.nodeSize.constraints": "MINIMUM_SIZE",
        "elk.nodeSize.minimum": `(${(node.data("titleShift") as number) + TITLE_INSET}, 0)`,
      };
    }
    if (node.data("type") === "start") return { "elk.layered.layering.layerConstraint": "FIRST_SEPARATE" };
    if (node.data("type") === "end") return { "elk.layered.layering.layerConstraint": "LAST_SEPARATE" };
    return {};
  },
  elk: {
    algorithm: "layered",
    "elk.direction": "RIGHT",
    "elk.edgeRouting": "ORTHOGONAL",
    "elk.layered.cycleBreaking.strategy": "MODEL_ORDER", // loops point back in the order of orderByFlow()
    "elk.hierarchyHandling": "INCLUDE_CHILDREN",
    "elk.layered.spacing.nodeNodeBetweenLayers": 66,
    "elk.layered.spacing.edgeNodeBetweenLayers": 22,
    "elk.layered.spacing.edgeEdgeBetweenLayers": 14,
    "elk.spacing.nodeNode": 28,
    "elk.spacing.edgeNode": 18,
    "elk.spacing.edgeEdge": 14,
    "elk.layered.nodePlacement.strategy": edgeCount > SIMPLEX_EDGE_LIMIT ? "BRANDES_KOEPF" : "NETWORK_SIMPLEX",
  },
}) as unknown as cytoscape.LayoutOptions;
