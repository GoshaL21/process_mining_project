/**
 * Generic Cytoscape renderer for a VisibleGraph. Keeps one Cytoscape instance
 * and re-lays it out whenever the visible graph changes. Subprocess nodes with
 * children are drawn as compound nodes.
 *
 * Interaction: click selects a node and dims what is not connected to it,
 * double-click a subprocess calls onToggle.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition, type Layouts, type Position } from "cytoscape";
import elk from "cytoscape-elk";
import { formatCount } from "../format";
import { orderByFlow } from "../graph/order";
import { applyBoxSize, graphStyle, LABEL_FONT, layoutFor, nodeHeight, TITLE_FONT, titleShift } from "../graph/style";
import { fitAll, readableView, type Viewport } from "../graph/viewport";
import type { VisibleGraph } from "../graph/visible";
import { FitIcon, MinusIcon, PlusIcon } from "./Icons";

cytoscape.use(elk);

/** Marker appended to names that came from the LLM. */
export const LLM_MARK = "✦";

const MOVE = { duration: 280, easing: "ease-out-cubic" } as const;
/** Above this many nodes the change is shown at once: animating it would stutter. */
const MAX_ANIMATED_NODES = 150;

interface Props {
  data: VisibleGraph;
  selectedId: string | null;
  /** Subprocess the user just opened or closed: stays in view if the graph does not fit. */
  focusId: string | null;
  onSelect: (id: string | null) => void;
  onToggle: (id: string) => void;
}

function toElements(data: VisibleGraph): ElementDefinition[] {
  const maxFreq = Math.max(1, ...data.edges.map((e) => e.frequency));
  const hasChildren = new Set(data.nodes.map((n) => n.parent).filter(Boolean));
  const nodes: ElementDefinition[] = orderByFlow(data).map((n) => {
    const name = n.llmNamed ? `${n.label} ${LLM_MARK}` : n.label;
    const expanded = n.type === "subprocess" && !n.collapsed && hasChildren.has(n.id);
    let display = n.label;
    if (n.type === "activity") display = `${n.label}\n${formatCount(n.frequency)}`;
    if (n.type === "subprocess") display = expanded ? name : `${name}\n${n.numActivities ?? "?"} activities`;
    const collapsed = n.type === "subprocess" && !expanded;
    return {
      data: {
        id: n.id,
        display,
        type: n.type,
        height: nodeHeight(display, collapsed),
        ...(expanded ? { titleShift: titleShift(display) } : {}),
        ...(n.parent ? { parent: n.parent } : {}),
      },
      classes: expanded ? "expanded" : collapsed ? "collapsed" : "",
    };
  });
  const edges: ElementDefinition[] = data.edges.map((e) => ({
    data: {
      id: e.id,
      source: e.source,
      target: e.target,
      label: formatCount(e.frequency),
      width: 1 + (4 * Math.log1p(e.frequency)) / Math.log1p(maxFreq), // log-scaled 1..5 px
    },
    classes: [e.aggregated ? "aggregated" : "", e.source === e.target ? "loop" : ""].join(" ").trim(),
  }));
  return [...nodes, ...edges];
}

/** Select `id` and dim everything that is not connected to it. */
function applySelection(cy: Core, id: string | null) {
  cy.batch(() => {
    cy.elements().removeClass("faded");
    cy.$(":selected").unselect();
    const node = id ? cy.$id(id) : cy.collection();
    if (node.empty()) return;
    node.select();
    const inner = node.union(node.descendants());
    const edges = inner.connectedEdges();
    const nodes = inner.union(edges.connectedNodes());
    cy.elements().difference(nodes.union(edges).union(nodes.ancestors())).addClass("faded");
  });
}

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export default function GraphView({ data, selectedId, focusId, onSelect, onToggle }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<Core | null>(null);
  const layoutRef = useRef<Layouts | null>(null);
  const pendingLayouts = useRef(0);
  /** Camera to restore when the canvas is resized; null once the user moved it. */
  const autoView = useRef<((cy: Core) => Viewport) | null>(null);
  const [layingOut, setLayingOut] = useState(false);
  // keep the latest props without re-creating the Cytoscape instance
  const latest = useRef({ onSelect, onToggle, selectedId, focusId });
  latest.current = { onSelect, onToggle, selectedId, focusId };

  useEffect(() => {
    const host = containerRef.current;
    if (!host) return;
    // Each instance gets its own <div>: Cytoscape destroys any instance already bound to a
    // container, which would break an ELK layout still running on it (React StrictMode
    // mounts components twice in development).
    const mount = document.createElement("div");
    mount.className = "graph";
    host.appendChild(mount);
    const cy = cytoscape({ container: mount, style: graphStyle(), minZoom: 0.02, maxZoom: 3 });
    // Core-level handlers fire once per event (no duplicate calls from compound bubbling).
    cy.on("tap", (evt) => {
      const t = evt.target;
      latest.current.onSelect(t !== cy && t.isNode() ? t.id() : null);
    });
    cy.on("dbltap", (evt) => {
      const t = evt.target;
      if (t !== cy && t.isNode() && t.data("type") === "subprocess") latest.current.onToggle(t.id());
    });
    cy.on("mouseover", "node", () => { mount.style.cursor = "pointer"; });
    cy.on("mouseout", "node", () => { mount.style.cursor = ""; });
    cy.on("dragpan scrollzoom pinchzoom", () => { autoView.current = null; });
    cy.on("layoutstop", () => {
      pendingLayouts.current = Math.max(0, pendingLayouts.current - 1);
    });
    const resized = new ResizeObserver(() => {
      cy.resize();
      if (autoView.current && cy.nodes().nonempty()) cy.viewport(autoView.current(cy));
    });
    resized.observe(host);
    cyRef.current = cy;
    if (import.meta.env.DEV) (window as unknown as { __cy?: Core }).__cy = cy; // for headless UI checks
    return () => {
      resized.disconnect();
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
    let cancelled = false;

    const draw = (cy: Core) => {
      cy.stop();
      const before = new Map<string, Position>(cy.nodes().map((n) => [n.id(), { ...n.position() }]));
      const parentOf = new Map(data.nodes.map((n) => [n.id, n.parent]));
      /** Where a node comes from: its previous place, or that of the subprocess it was inside. */
      const origin = (id: string): Position | undefined => {
        for (let cur: string | undefined = id; cur; cur = parentOf.get(cur)) {
          const p = before.get(cur);
          if (p) return p;
        }
        return undefined;
      };

      cy.batch(() => {
        cy.elements().remove();
        cy.add(toElements(data)).addClass("unplaced");
      });

      const layout = cy.layout(layoutFor(data.edges.length));
      layoutRef.current = layout;
      pendingLayouts.current += 1;
      setLayingOut(true);
      layout.one("layoutstop", () => {
        if (layoutRef.current !== layout) return; // a newer graph replaced this one
        setLayingOut(false);
        cy.nodes(":parent").forEach(applyBoxSize);
        autoView.current = (c) => {
          const start = c.nodes('[type = "start"]');
          const focus = latest.current.focusId ? c.$id(latest.current.focusId) : c.collection();
          const anchor = focus.nonempty() ? focus : start.nonempty() ? start : c.elements();
          return readableView(c.elements().boundingBox(), anchor.boundingBox(), c.width(), c.height());
        };
        const view = autoView.current(cy);
        applySelection(cy, latest.current.selectedId);
        const leaves = cy.nodes().filter((n) => !n.isParent());
        if (before.size === 0 || leaves.length > MAX_ANIMATED_NODES || reducedMotion()) {
          cy.viewport(view);
          cy.elements().removeClass("unplaced");
          return;
        }
        leaves.forEach((n) => {
          const from = origin(n.id());
          if (!from) return;
          const to = { ...n.position() };
          n.position(from);
          n.animate({ position: to }, MOVE);
        });
        cy.nodes().removeClass("unplaced");
        // edges follow once the nodes are in place: their routes only fit the final positions
        cy.animate({ zoom: view.zoom, pan: view.pan }, { ...MOVE, complete: () => cy.edges().removeClass("unplaced") });
      });
      layout.run();
    };

    // Labels are measured and drawn on a canvas, which does not wait for web fonts by itself.
    const text = data.nodes.map((n) => n.label).join("");
    void Promise.allSettled([document.fonts.load(LABEL_FONT, text), document.fonts.load(TITLE_FONT, text)]).then(() => {
      if (!cancelled && cyRef.current) draw(cyRef.current);
    });
    return () => {
      cancelled = true;
    };
  }, [data]);

  useEffect(() => {
    if (cyRef.current) applySelection(cyRef.current, selectedId);
  }, [selectedId]);

  const zoomBy = useCallback((factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    autoView.current = null;
    cy.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  }, []);

  const fit = useCallback(() => {
    const cy = cyRef.current;
    if (!cy || cy.nodes().empty()) return;
    autoView.current = (c) => fitAll(c.elements().boundingBox(), c.width(), c.height());
    const { zoom, pan } = autoView.current(cy);
    if (reducedMotion()) cy.viewport({ zoom, pan });
    else cy.stop().animate({ zoom, pan }, MOVE);
  }, []);

  return (
    <div className="graph-wrapper">
      <div
        ref={containerRef}
        className="graph-host"
        data-testid="graph"
        role="img"
        aria-label={`Process graph with ${data.nodes.length} nodes and ${data.edges.length} edges. The details panel lists the same nodes.`}
      />
      {layingOut && <p className="status" role="status">Arranging the graph…</p>}
      <div className="zoom-controls" role="group" aria-label="Zoom">
        <button className="icon-btn" onClick={() => zoomBy(1.3)} aria-label="Zoom in" title="Zoom in"><PlusIcon /></button>
        <button className="icon-btn" onClick={() => zoomBy(1 / 1.3)} aria-label="Zoom out" title="Zoom out"><MinusIcon /></button>
        <button className="icon-btn" onClick={fit} aria-label="Show the whole graph" title="Show the whole graph"><FitIcon /></button>
      </div>
    </div>
  );
}
