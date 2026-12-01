/** Cytoscape stylesheet for all three graph modes. */
import type cytoscape from "cytoscape";

export const TITLE_FONT_SIZE = 12;
export const TITLE_FONT_FAMILY = "system-ui, sans-serif";

let measureCtx: CanvasRenderingContext2D | null = null;

/** Pixel width of a compound-node title, measured with the same font as the label. */
export function titleWidth(text: string): number {
  measureCtx ??= document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length * 7;
  measureCtx.font = `bold ${TITLE_FONT_SIZE}px ${TITLE_FONT_FAMILY}`;
  return measureCtx.measureText(text).width;
}

export const GRAPH_STYLE: cytoscape.StylesheetJson = [
  {
    selector: "node",
    style: {
      label: "data(display)",
      "text-wrap": "wrap",
      "text-max-width": "140px",
      "text-valign": "center",
      "text-halign": "center",
      "font-size": 11,
      color: "#1d2733",
      shape: "round-rectangle",
      width: 150,
      height: 42,
      "background-color": "#dfe9f5",
      "border-width": 1,
      "border-color": "#5b7fa6",
    },
  },
  {
    selector: 'node[type = "start"], node[type = "end"]',
    style: { shape: "ellipse", width: 40, height: 40, "font-size": 9, "background-color": "#cde8cf", "border-color": "#4c8a52" },
  },
  { selector: 'node[type = "end"]', style: { "background-color": "#f6d0d0", "border-color": "#a65151" } },
  {
    // collapsed subprocess = one supernode
    selector: "node.collapsed",
    style: {
      "background-color": "#f3e7c9",
      "border-color": "#a07a1f",
      "border-width": 2,
      "font-weight": "bold",
      height: 54,
      shape: "round-rectangle",
    },
  },
  {
    // expanded subprocess = compound box around its children
    selector: "node.expanded",
    style: {
      "background-color": "#fbf7ec",
      "background-opacity": 0.6,
      "border-color": "#a07a1f",
      "border-style": "dashed",
      "border-width": 2,
      // Title in the top-left corner inside the box (edges usually enter at the centre).
      // "left" puts the label just outside the left border; titleShift (measured
      // text width + margin) moves it back inside.
      "text-valign": "top",
      "text-halign": "left",
      "text-margin-x": (ele: cytoscape.NodeSingular) => ele.data("titleShift") as number,
      "text-margin-y": 24,
      "font-weight": "bold",
      "font-size": TITLE_FONT_SIZE,
      "font-family": TITLE_FONT_FAMILY,
      color: "#6b5212",
      padding: "28px",
    },
  },
  { selector: "node:selected", style: { "border-width": 3, "border-color": "#e07b00" } },
  {
    selector: "edge",
    style: {
      width: "data(width)",
      label: "data(frequency)",
      "font-size": 9,
      color: "#3a4550",
      "text-background-color": "#ffffff",
      "text-background-opacity": 0.85,
      "text-background-padding": "1px",
      "curve-style": "bezier",
      "target-arrow-shape": "triangle",
      "arrow-scale": 0.9,
      "line-color": "#8c9aa8",
      "target-arrow-color": "#8c9aa8",
    },
  },
  { selector: "edge.aggregated", style: { "line-color": "#b88a2a", "target-arrow-color": "#b88a2a" } },
  { selector: "edge.loop", style: { "loop-direction": "-45deg", "loop-sweep": "-60deg" } },
];

/** ELK "layered" layout: top-down, handles nested compound nodes. */
export const LAYOUT: cytoscape.LayoutOptions = {
  name: "elk",
  nodeDimensionsIncludeLabels: true,
  fit: true,
  padding: 24,
  animate: true,
  animationDuration: 300,
  elk: {
    algorithm: "layered",
    "elk.direction": "DOWN",
    "elk.hierarchyHandling": "INCLUDE_CHILDREN",
    "elk.layered.spacing.nodeNodeBetweenLayers": 45,
    "elk.spacing.nodeNode": 30,
    "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
  },
} as cytoscape.LayoutOptions;
