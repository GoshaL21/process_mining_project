/**
 * TypeScript mirror of the backend JSON contract (backend/app/schemas.py).
 * Keep both files in sync.
 */

export const START_NODE_ID = "__start__";
export const END_NODE_ID = "__end__";
export const ROOT_VIEW_ID = "root";

export type NodeType = "activity" | "subprocess" | "start" | "end" | "gateway";
export type EdgeKind = "flow" | "aggregated";
export type ViewKind = "flat" | "decomposed";

export interface GraphNode {
  id: string;
  label: string;
  type: NodeType;
  /** Id of the enclosing subprocess, or null at top level. */
  parent: string | null;
  frequency: number;
  /** Nesting depth: 0 = top level. */
  depth: number;
  meta: Record<string, unknown>;
}

/** Keys the backend puts into `meta` of subprocess nodes. */
export interface SubprocessMeta {
  num_activities?: number;
  /** All activities below the subprocess, most frequent first. */
  activities?: string[];
  naming?: "llm" | "fallback";
  /** Name that would be used without the LLM. */
  fallback_name?: string;
  llm_model?: string;
  llm_cached?: boolean;
  short_description?: string;
}

export interface HealthResponse {
  status: string;
  supported_extensions: string[];
  llm: { configured: boolean; model: string };
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  frequency: number;
  kind: EdgeKind;
  weight: number | null;
}

export interface Hierarchy {
  /** Top-level subprocess ids. */
  roots: string[];
  /** Subprocess id -> ids of its direct children. */
  children: Record<string, string[]>;
}

/** Size of a single view (excluding the artificial start/end nodes). */
export interface ViewMetrics {
  num_nodes: number;
  num_edges: number;
  density: number;
}

/** One level of the hierarchy: the root or one subprocess, with its children collapsed. */
export interface View {
  id: string;
  label: string;
  /** Direct children (activities/subprocesses) + start/end. */
  node_ids: string[];
  /** kind = "aggregated"; built by log projection. */
  edges: GraphEdge[];
  metrics: ViewMetrics;
}

export interface GraphMetrics {
  /** Leaf-level DFG (identical before/after decomposition). */
  num_nodes: number;
  num_edges: number;
  num_activities: number;
  density: number;
  num_subprocesses: number;
  hierarchy_depth: number;
  top_level_nodes: number | null;
  top_level_edges: number | null;
  max_nodes_per_view: number | null;
  max_edges_per_view: number | null;
  modularity: number | null;
  /** Activity-to-activity DF edges whose ends have different parents. */
  crossing_edges: number | null;
  /** crossing_edges / all activity-to-activity DF edges. */
  crossing_share: number | null;
  /** Share of DF frequency (transitions) on crossing edges. */
  crossing_frequency_share: number | null;
  /** Mean number of subprocesses to expand to see an activity (0 = flat). */
  avg_clicks_to_activity: number;
}

export interface LogSummary {
  num_cases: number;
  num_events: number;
  num_activities: number;
  num_variants: number;
}

export interface EdgeWeights {
  directly_follows: number;
  co_occurrence: number;
  name_similarity: number;
}

export interface SelectionWeights {
  modularity: number;
  crossing: number;
  more_clusters: number;
}

export interface DecomposeParams {
  dataset_id: string;
  mode: ViewKind;
  weights: EdgeWeights;
  max_cluster_size: number;
  max_depth: number;
  activity_threshold: number;
  edge_threshold: number;
  algorithm: "leiden" | "louvain";
  /** Extra point on the fixed resolution grid searched for the best split. */
  resolution: number;
  /** Weights of the split score (backend default if omitted). */
  selection?: SelectionWeights;
  llm_naming: boolean;
  random_seed: number;
}

export interface ProcessGraph {
  dataset_id: string;
  view: ViewKind;
  nodes: GraphNode[];
  edges: GraphEdge[];
  hierarchy: Hierarchy;
  /** ROOT_VIEW_ID or subprocess id -> view. */
  views: Record<string, View>;
  metrics: GraphMetrics;
  log_summary: LogSummary | null;
  params: DecomposeParams | null;
  warnings: string[];
}

export interface ColumnMapping {
  case_id: string;
  activity: string;
  timestamp: string | null;
}

export type ColumnRole = keyof ColumnMapping;

/** Header and first rows of a CSV. */
export interface ColumnPreview {
  columns: string[];
  rows: string[][];
}

/** `detail` of the 422 response when the user has to choose the columns. */
export interface ColumnRequest {
  code: "columns_required";
  message: string;
  /** Roles the message is about. */
  roles: ColumnRole[];
  /** Best guess per role (null = no idea). */
  suggested: Record<ColumnRole, string | null>;
  preview: ColumnPreview;
}

export interface UploadResponse {
  dataset_id: string;
  filename: string;
  source_format: string;
  columns: ColumnMapping | null;
  /** CSV only: lets the user pick other columns. */
  preview: ColumnPreview | null;
  summary: LogSummary | null;
  warnings: string[];
}

export interface MetricsResponse {
  dataset_id: string;
  flat: GraphMetrics;
  decomposed: GraphMetrics | null;
}

export const DEFAULT_PARAMS: Omit<DecomposeParams, "dataset_id"> = {
  mode: "decomposed",
  weights: { directly_follows: 0.8, co_occurrence: 0.2, name_similarity: 0 },
  max_cluster_size: 7,
  max_depth: 3,
  activity_threshold: 0,
  edge_threshold: 0,
  algorithm: "leiden",
  resolution: 1,
  llm_naming: false,
  random_seed: 42,
};
