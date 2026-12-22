/** App shell: header with the view switch, event log + parameters, graph, details. */
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { ColumnsRequiredError, decompose, getHealth, getMetrics, uploadLog } from "./api/client";
import ColumnDialog from "./components/ColumnDialog";
import EmptyState from "./components/EmptyState";
import GraphView from "./components/GraphView";
import { AlertIcon, ChevronIcon, CloseIcon, LeftPanelIcon, RightPanelIcon } from "./components/Icons";
import LogPanel from "./components/LogPanel";
import ParamsPanel, { type Params } from "./components/ParamsPanel";
import SidePanel from "./components/SidePanel";
import { formatCount } from "./format";
import {
  DENSE_EDGE_LIMIT,
  expandOneLevel,
  flatGraph,
  hierarchyGraph,
  levelGraph,
  parentMap,
  representative,
  subprocessIds,
  subprocessPath,
  topEdges,
} from "./graph/visible";
import {
  DEFAULT_PARAMS,
  ROOT_VIEW_ID,
  type ColumnMapping,
  type ColumnRequest,
  type HealthResponse,
  type MetricsResponse,
  type ProcessGraph,
  type UploadResponse,
} from "./types/graph";

/** before = flat DFG; zoom = expand/collapse; levels = one view at a time (log projection). */
type Mode = "before" | "zoom" | "levels";

const MODES: { mode: Mode; label: string }[] = [
  { mode: "before", label: "Before: flat DFG" },
  { mode: "zoom", label: "After: expand / collapse" },
  { mode: "levels", label: "After: level by level" },
];

const HELP: Record<Mode, string> = {
  before: "Every activity of the log in one graph.",
  zoom: "Double-click a subprocess to expand or collapse it.",
  levels: "Double-click a subprocess to open its inner process.",
};

/** Side panels start open only where they leave enough room for the graph. */
const isWider = (px: number) => window.matchMedia(`(min-width: ${px}px)`).matches;

export default function App() {
  /** The open log; `file` is kept so it can be imported again with other columns. */
  const [log, setLog] = useState<{ file: File; upload: UploadResponse } | null>(null);
  /** File waiting for the user to choose its columns. */
  const [asking, setAsking] = useState<{ file: File; request: ColumnRequest } | null>(null);
  const [params, setParams] = useState<Params>(DEFAULT_PARAMS);
  const [applied, setApplied] = useState<Params>(DEFAULT_PARAMS);
  const [graph, setGraph] = useState<ProcessGraph | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [mode, setMode] = useState<Mode>("zoom");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [levelView, setLevelView] = useState<string>(ROOT_VIEW_ID);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  /** Subprocess opened or closed last: the camera keeps it in view. */
  const [focusId, setFocusId] = useState<string | null>(null);
  /** What the app is waiting for, or null. */
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [llm, setLlm] = useState<HealthResponse["llm"] | null>(null);
  const [showAllEdges, setShowAllEdges] = useState(false);
  const [panels, setPanels] = useState(() => ({ left: isWider(1000), right: isWider(1280) }));
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    getHealth()
      .then((h) => setLlm(h.llm))
      .catch(() => setLlm({ configured: false, model: "unknown" }));
  }, []);

  /** Build and show the graph. Throws if the backend fails. */
  async function build(datasetId: string, p: Params) {
    setBusy("Finding subprocesses…");
    const g = await decompose({ ...p, mode: "decomposed", dataset_id: datasetId });
    const m = await getMetrics(datasetId);
    setGraph(g);
    setMetrics(m);
    setApplied(p);
    setShowAllEdges(false);
    setExpanded(new Set());
    setLevelView(ROOT_VIEW_ID);
    setSelectedId(null);
    setFocusId(null);
  }

  async function apply() {
    if (!log) return;
    setError(null);
    try {
      await build(log.upload.dataset_id, params);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  /** Import a file; the current graph stays until the new one is ready. */
  async function importLog(file: File, columns?: ColumnMapping) {
    setBusy(`Reading ${file.name}…`);
    setError(null);
    try {
      const upload = await uploadLog(file, columns);
      setLog({ file, upload });
      setAsking(null);
      await build(upload.dataset_id, params);
    } catch (e) {
      if (e instanceof ColumnsRequiredError) setAsking({ file, request: e.request });
      else setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function changeColumns() {
    if (!log?.upload.columns || !log.upload.preview) return;
    const { columns, preview } = log.upload;
    setAsking({ file: log.file, request: { code: "columns_required", message: "", roles: [], suggested: columns, preview } });
  }

  const openFile = () => fileInput.current?.click();

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file && !busy) void importLog(file);
  }

  // Dense flat DFGs (> DENSE_EDGE_LIMIT edges) show only their most frequent edges
  // unless the user set an edge filter or asked for all edges: keeps the view readable.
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
      setFocusId(id);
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

  const showLevel = useCallback((id: string) => {
    setMode("levels");
    setLevelView(id);
    setSelectedId(null);
  }, []);

  function setAll(next: Set<string>) {
    setFocusId(null);
    setExpanded(next);
  }

  const selected = graph?.nodes.find((n) => n.id === selectedId) ?? null;
  const labelOf = (id: string) => graph?.nodes.find((n) => n.id === id)?.label ?? id;
  /** On screen a node inside a collapsed subprocess is represented by that subprocess. */
  const highlightedId = graph && selected && mode === "zoom" ? representative(selected.id, parentMap(graph), expanded) : selectedId;
  const allSubprocesses = useMemo(() => (graph ? subprocessIds(graph) : []), [graph]);
  const path = graph && mode === "levels" ? [ROOT_VIEW_ID, ...subprocessPath(graph, levelView)] : [];
  const hasAggregated = visible?.edges.some((e) => e.aggregated) ?? false;
  const hasSubprocess = visible?.nodes.some((n) => n.type === "subprocess") ?? false;
  const togglePanel = (side: "left" | "right") => setPanels((p) => ({ ...p, [side]: !p[side] }));

  return (
    <div className="app">
      <input
        ref={fileInput}
        type="file"
        accept=".csv,.xes,.gz"
        hidden
        data-testid="file-input"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ""; // choosing the same file again must fire a change
          if (file) void importLog(file);
        }}
      />

      <header className="topbar">
        <button
          className="icon-btn"
          aria-expanded={panels.left}
          aria-controls="left-panel"
          aria-label="Event log and parameters"
          title={`${panels.left ? "Hide" : "Show"} event log and parameters`}
          onClick={() => togglePanel("left")}
        >
          <LeftPanelIcon />
        </button>
        <h1>Process Decomposition</h1>
        <div className="tabs" role="group" aria-label="View">
          {MODES.map(({ mode: m, label }) => (
            <button key={m} aria-pressed={mode === m} disabled={!graph} onClick={() => setMode(m)}>
              {label}
            </button>
          ))}
        </div>
        <button
          className="icon-btn"
          aria-expanded={panels.right}
          aria-controls="right-panel"
          aria-label="Details and metrics"
          title={`${panels.right ? "Hide" : "Show"} details and metrics`}
          onClick={() => togglePanel("right")}
          disabled={!graph}
        >
          <RightPanelIcon />
        </button>
      </header>

      <aside id="left-panel" className="side left" hidden={!panels.left} aria-label="Event log and parameters">
        <LogPanel upload={log?.upload ?? null} summary={graph?.log_summary ?? null} busy={!!busy} onOpen={openFile} onChangeColumns={changeColumns} />
        <ParamsPanel
          params={params}
          onChange={setParams}
          disabled={!log || !!busy}
          changed={!!graph && JSON.stringify(params) !== JSON.stringify(applied)}
          onApply={apply}
          llm={llm}
        />
      </aside>

      <main
        className="main"
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={onDrop}
      >
        {error && !asking && (
          <div className="banner error" role="alert">
            <AlertIcon />
            <p>{error}</p>
            <button className="icon-btn" onClick={() => setError(null)} aria-label="Dismiss" title="Dismiss"><CloseIcon /></button>
          </div>
        )}

        {graph && visible && (
          <div className="viewbar">
            {mode === "zoom" && (
              <div className="btn-group" role="group" aria-label="Subprocesses">
                <button className="btn" disabled={expanded.size === 0} onClick={() => setAll(new Set())}>Collapse all</button>
                <button className="btn" disabled={expanded.size === allSubprocesses.length} onClick={() => setAll(expandOneLevel(graph, expanded))}>
                  Expand one level
                </button>
                <button className="btn" disabled={expanded.size === allSubprocesses.length} onClick={() => setAll(new Set(allSubprocesses))}>
                  Expand all
                </button>
              </div>
            )}
            {mode === "levels" && (
              <nav className="breadcrumb" aria-label="Level">
                <ol>
                  {path.map((id, i) => (
                    <li key={id}>
                      {i > 0 && <ChevronIcon />}
                      <button className="link" aria-current={i === path.length - 1 ? "page" : undefined} onClick={() => showLevel(id)}>
                        {id === ROOT_VIEW_ID ? "Top level" : labelOf(id)}
                      </button>
                    </li>
                  ))}
                </ol>
              </nav>
            )}
            <p className="graph-size">
              {formatCount(visible.nodes.length)} nodes, {formatCount(visible.edges.length)} edges
            </p>
          </div>
        )}

        {cap && (
          <p className="banner notice" data-testid="dense-notice">
            <span>
              Showing {formatCount(cap.shown)} of {formatCount(cap.total)} edges: the most frequent ones and those that keep every
              activity connected. They carry {(100 * cap.frequencyShare).toFixed(1)}% of all transitions.{" "}
              <button className="link" onClick={() => setShowAllEdges(true)}>Show all edges</button>
            </span>
          </p>
        )}

        <div className="canvas" aria-busy={!!busy}>
          {visible ? (
            <GraphView data={visible} selectedId={highlightedId} focusId={focusId} onSelect={setSelectedId} onToggle={toggle} />
          ) : (
            !busy && <EmptyState onOpen={openFile} />
          )}
          {busy && !asking && <p className="status" role="status">{busy}</p>}
          {dragging && <div className="drop-hint">Drop the file to open it</div>}
        </div>

        {graph && (
          <footer className="legend">
            <ul aria-label="Legend">
              <li><span className="swatch activity" aria-hidden="true" /> Activity</li>
              {hasSubprocess && <li><span className="swatch subprocess" aria-hidden="true" /> Subprocess</li>}
              <li><span className="line" aria-hidden="true" /> Transitions, wider = more frequent</li>
              {hasAggregated && <li><span className="line aggregated" aria-hidden="true" /> Sum of several transitions</li>}
              {applied.llm_naming && mode !== "before" && <li><span aria-hidden="true">✦</span> Named by the LLM</li>}
            </ul>
            <p>{HELP[mode]}</p>
          </footer>
        )}
      </main>

      {graph && (
        <aside id="right-panel" className="side right" hidden={!panels.right} aria-label="Details and metrics">
          <SidePanel
            graph={graph}
            metrics={metrics}
            selected={selected}
            isExpanded={(id) => mode === "zoom" && expanded.has(id)}
            onToggle={(id) => {
              if (mode === "zoom") return toggle(id);
              setMode("zoom");
              setFocusId(id);
              setExpanded(new Set([...expanded, ...subprocessPath(graph, id)]));
            }}
            onOpenLevel={showLevel}
            onSelect={setSelectedId}
            warnings={[...(log?.upload.warnings ?? []), ...graph.warnings]}
          />
        </aside>
      )}

      {asking && (
        <ColumnDialog
          key={`${asking.file.name} ${asking.file.size} ${asking.file.lastModified}`}
          filename={asking.file.name}
          request={asking.request}
          busy={!!busy}
          error={error}
          onSubmit={(columns) => void importLog(asking.file, columns)}
          onCancel={() => {
            setAsking(null);
            setError(null);
          }}
        />
      )}
    </div>
  );
}
