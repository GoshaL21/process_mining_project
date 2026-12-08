/**
 * Generic Cytoscape renderer for a VisibleGraph. Keeps one Cytoscape instance
 * and re-lays it out whenever the visible graph changes. Subprocess nodes with
 * children are drawn as compound nodes.
 *
 * Interaction: click selects a node, double-click a subprocess calls onToggle.
 */
import { useEffect, useRef } from "react";
import cytoscape, { type Core, type ElementDefinition, type Layouts } from "cytoscape";
import elk from "cytoscape-elk";
import { GRAPH_STYLE, LAYOUT, titleWidth } from "../graph/style";
import type { VisibleGraph } from "../graph/visible";

cytoscape.use(elk);

/** Marker appended to names that came from the LLM. */
export const LLM_MARK = "✦";

interface Props {
  data: VisibleGraph;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onToggle: (id: string) => void;
}

function toElements(data: VisibleGraph): ElementDefinition[] {
  const maxFreq = Math.max(1, ...data.edges.map((e) => e.frequency));
  const hasChildren = new Set(data.nodes.map((n) => n.parent).filter(Boolean));
  const nodes: ElementDefinition[] = data.nodes.map((n) => {
    const name = n.llmNamed ? `${n.label} ${LLM_MARK}` : n.label;
    let display = n.label;
    if (n.type === "activity") display = `${n.label}\n${n.frequency}`;
    if (n.type === "subprocess" && n.collapsed) display = `▸ ${name}\n${n.numActivities ?? "?"} activities`;
    if (n.type === "subprocess" && !n.collapsed) display = `▾ ${name}`;
    const classes = n.type === "subprocess" ? (n.collapsed || !hasChildren.has(n.id) ? "collapsed" : "expanded") : "";
    const titleShift = classes === "expanded" ? titleWidth(display) + 12 : 0;
    return { data: { id: n.id, display, type: n.type, titleShift, ...(n.parent ? { parent: n.parent } : {}) }, classes };
  });
  const edges: ElementDefinition[] = data.edges.map((e) => ({
    data: {
      id: e.id,
      source: e.source,
      target: e.target,
      frequency: e.frequency,
      width: 1 + (6 * Math.log1p(e.frequency)) / Math.log1p(maxFreq), // log-scaled 1..7 px
    },
    classes: [e.aggregated ? "aggregated" : "", e.source === e.target ? "loop" : ""].join(" ").trim(),
  }));
  return [...nodes, ...edges];
}

export default function GraphView({ data, selectedId, onSelect, onToggle }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const layoutRef = useRef<Layouts | null>(null);
  const pendingLayouts = useRef(0);
  // keep latest callbacks without re-creating the Cytoscape instance
  const handlers = useRef({ onSelect, onToggle });
  handlers.current = { onSelect, onToggle };

  useEffect(() => {
    const host = containerRef.current;
    if (!host) return;
    // Each instance gets its own <div>: Cytoscape destroys any instance already bound to a
    // container, which would break an ELK layout still running on it (React StrictMode
    // mounts components twice in development).
    const mount = document.createElement("div");
    mount.className = "graph";
    host.appendChild(mount);
    const cy = cytoscape({ container: mount, style: GRAPH_STYLE, wheelSensitivity: 0.3 });
    // Core-level handlers fire once per event (no duplicate calls from compound bubbling).
    cy.on("tap", (evt) => {
      const t = evt.target;
      handlers.current.onSelect(t !== cy && t.isNode() ? t.id() : null);
    });
    cy.on("dbltap", (evt) => {
      const t = evt.target;
      if (t !== cy && t.isNode() && t.data("type") === "subprocess") handlers.current.onToggle(t.id());
    });
    cy.on("layoutstop", () => {
      pendingLayouts.current = Math.max(0, pendingLayouts.current - 1);
    });
    cyRef.current = cy;
    if (import.meta.env.DEV) (window as unknown as { __cy?: Core }).__cy = cy; // for headless UI checks
    return () => {
      layoutRef.current?.stop();
      layoutRef.current = null;
      mount.remove();
      // ELK computes asynchronously and cannot be cancelled: destroying now would make the
      // finished layout write into a destroyed instance. Destroy once pending layouts are done.
      if (pendingLayouts.current > 0) cy.one("layoutstop", () => cy.destroy());
      else cy.destroy();
      pendingLayouts.current = 0;
      cyRef.current = null;
    };
  }, []);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    layoutRef.current?.stop(); // an animated layout of the previous elements may still be running
    cy.batch(() => {
      cy.elements().remove();
      cy.add(toElements(data));
    });
    layoutRef.current = cy.layout(LAYOUT);
    pendingLayouts.current += 1;
    layoutRef.current.run();
  }, [data]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.$(":selected").unselect();
    if (selectedId) cy.$id(selectedId).select();
  }, [selectedId, data]);

  return (
    <div className="graph-wrapper">
      <div ref={containerRef} className="graph-host" data-testid="graph" />
      <button className="fit-btn" onClick={() => cyRef.current?.fit(undefined, 24)}>
        Fit
      </button>
    </div>
  );
}
