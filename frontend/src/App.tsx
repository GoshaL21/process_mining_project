import { useCallback, useEffect, useMemo, useState } from "react";
import { decompose, getHealth, getMetrics, uploadLog } from "./api/client";
import GraphView from "./components/GraphView";
import ParamsPanel, { type Params } from "./components/ParamsPanel";
import SidePanel from "./components/SidePanel";
import {
  DENSE_EDGE_LIMIT,
  expandOneLevel,
  flatGraph,
  hierarchyGraph,
  levelGraph,
  subprocessIds,
  subprocessPath,
  topEdges,
} from "./graph/visible";
import {
  DEFAULT_PARAMS,
  ROOT_VIEW_ID,
  type HealthResponse,
  type MetricsResponse,
  type ProcessGraph,
  type UploadResponse,
} from "./types/graph";

/** before = flat DFG; zoom = expand/collapse; levels = one view at a time (log projection). */
type Mode = "before" | "zoom" | "levels";

export default function App() {
  const [upload, setUpload] = useState<UploadResponse | null>(null);
  const [params, setParams] = useState<Params>(DEFAULT_PARAMS);
  const [graph, setGraph] = useState<ProcessGraph | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [mode, setMode] = useState<Mode>("zoom");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [levelView, setLevelView] = useState<string>(ROOT_VIEW_ID);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [llm, setLlm] = useState<HealthResponse["llm"] | null>(null);
  const [showAllEdges, setShowAllEdges] = useState(false);

  useEffect(() => {
    getHealth()
      .then((h) => setLlm(h.llm))
      .catch(() => setLlm({ configured: false, model: "unknown" }));
  }, []);

  const run = useCallback(async (datasetId: string, p: Params) => {
    setBusy(true);
    setError(null);
    try {
      const g = await decompose({ ...p, mode: "decomposed", dataset_id: datasetId });
      setGraph(g);
      setShowAllEdges(false);
      setExpanded(new Set());
      setLevelView(ROOT_VIEW_ID);
      setSelectedId(null);
      setMetrics(await getMetrics(datasetId));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);

  async function onFile(file: File) {
    setBusy(true);
    setError(null);
    setGraph(null);
    setMetrics(null);
    try {
      const resp = await uploadLog(file);
      setUpload(resp);
      await run(resp.dataset_id, params);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  // Dense flat DFGs (> DENSE_EDGE_LIMIT edges) show only their most frequent edges
  // unless the user set an edge filter or asked for all edges: keeps the view
  // readable and the layout fast (BPI 2019: 498 edges took ~35 s in ELK).
  const flatView = useMemo(() => {
    if (!graph || mode !== "before") return null;
    const flat = flatGraph(graph);
    const userFiltered = (graph.params?.edge_threshold ?? 0) > 0;
    if (showAllEdges || userFiltered || flat.edges.length <= DENSE_EDGE_LIMIT) return { graph: flat, cap: null };
    const cap = topEdges(flat);
    return { graph: cap.graph, cap };
  }, [graph, mode, showAllEdges]);

  const visible = useMemo(() => {
    if (!graph) return null;
    if (flatView) return flatView.graph;
    if (mode === "levels") return levelGraph(graph, levelView);
    return hierarchyGraph(graph, expanded);
  }, [graph, mode, expanded, levelView, flatView]);
  const cap = flatView?.cap ?? null;

  const toggle = useCallback(
    (id: string) => {
      if (mode === "levels") {
        if (graph?.views[id]) setLevelView(id);
        return;
      }
      if (mode === "before") return;
      setExpanded((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
    },
    [mode, graph],
  );

  const openLevel = useCallback((id: string) => {
    setMode("levels");
    setLevelView(id);
  }, []);

  const selected = graph?.nodes.find((n) => n.id === selectedId) ?? null;
  const labelOf = (id: string) => graph?.nodes.find((n) => n.id === id)?.label ?? id;
  const hasSubprocesses = !!graph && subprocessIds(graph).length > 0;

  return (
    <div className="app">
      <aside className="side left">
        <h2>Process Decomposition</h2>
        <section>
          <h3>1. Event log</h3>
          <input
            type="file"
            accept=".csv,.xes,.gz"
            disabled={busy}
            data-testid="file-input"
            onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
          />
          {upload && (
            <p className="hint">
              <b>{upload.filename}</b> ({upload.source_format})
              {upload.columns && (
                <>
                  <br />
                  case <code>{upload.columns.case_id}</code> · activity <code>{upload.columns.activity}</code> · time{" "}
                  <code>{upload.columns.timestamp}</code>
                </>
              )}
            </p>
          )}
        </section>
        <ParamsPanel
          params={params}
          onChange={setParams}
          disabled={!upload || busy}
          onApply={() => upload && run(upload.dataset_id, params)}
          llm={llm}
        />
        {error && <p className="error">{error}</p>}
      </aside>

      <main className="main">
        <div className="toolbar">
          <div className="tabs" role="tablist">
            <button className={mode === "before" ? "active" : ""} onClick={() => setMode("before")}>
              Before: flat DFG
            </button>
            <button className={mode === "zoom" ? "active" : ""} onClick={() => setMode("zoom")}>
              After: expand / collapse
            </button>
            <button className={mode === "levels" ? "active" : ""} onClick={() => setMode("levels")}>
              After: level by level
            </button>
          </div>
          {mode === "zoom" && graph && (
            <div className="actions">
              <button disabled={!hasSubprocesses} onClick={() => setExpanded(new Set())}>Collapse all</button>
              <button disabled={!hasSubprocesses} onClick={() => setExpanded(expandOneLevel(graph, expanded))}>
                Expand one level
              </button>
              <button disabled={!hasSubprocesses} onClick={() => setExpanded(new Set(subprocessIds(graph)))}>
                Expand all
              </button>
            </div>
          )}
          {mode === "levels" && graph && (
            <nav className="breadcrumb">
              <a onClick={() => setLevelView(ROOT_VIEW_ID)}>Top level</a>
              {subprocessPath(graph, levelView).map((id) => (
                <span key={id}>
                  {" › "}
                  <a onClick={() => setLevelView(id)}>{labelOf(id)}</a>
                </span>
              ))}
            </nav>
          )}
        </div>
        {cap && (
          <p className="dense-notice" data-testid="dense-notice">
            Dense graph: showing the top {Math.round((100 * cap.shown) / cap.total)}% of edges ({cap.shown} of{" "}
            {cap.total}, frequency ≥ {cap.minFrequency}, {(100 * cap.frequencyShare).toFixed(1)}% of all transitions).
            Adjust in Filtering → Edge filter, or{" "}
            <button className="link" onClick={() => setShowAllEdges(true)}>
              show all edges
            </button>{" "}
            (slow layout).
          </p>
        )}
        <div className="canvas">
          {visible ? (
            <GraphView data={visible} selectedId={selectedId} onSelect={setSelectedId} onToggle={toggle} />
          ) : (
            <div className="placeholder">{busy ? "Working…" : "Upload a CSV or XES event log to start."}</div>
          )}
          {busy && visible && <div className="busy">Working…</div>}
        </div>
        {graph && (
          <p className="help">
            {mode === "zoom" && "Double-click a subprocess to expand or collapse it. Gold edges are aggregated."}
            {mode !== "before" && " ✦ = name generated by the LLM."}
            {mode === "levels" && "Double-click a subprocess to open its inner process (log projection)."}
            {mode === "before" && "Flat directly-follows graph of all activities."}
          </p>
        )}
      </main>

      <SidePanel
        graph={graph}
        metrics={metrics}
        selected={selected}
        isExpanded={(id) => expanded.has(id)}
        onToggle={(id) => {
          if (mode !== "zoom") setMode("zoom");
          toggle(id);
        }}
        onOpenLevel={openLevel}
        onSelect={setSelectedId}
        warnings={[...(upload?.warnings ?? []), ...(graph?.warnings ?? [])]}
      />
    </div>
  );
}
