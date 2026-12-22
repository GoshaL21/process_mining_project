"""The internal JSON contract shared by every stage of the pipeline.

Every importer (CSV, XES, later BPMN) produces data that ends up as a
``ProcessGraph``; the decomposition, metrics and the frontend only ever
consume ``ProcessGraph``. The TypeScript mirror lives in
``frontend/src/types/graph.ts`` and must be kept in sync with this file.

Conventions
-----------
* ``Node.parent`` is the single source of truth for the hierarchy.
  ``Hierarchy`` is a derived index (convenient for tree views / expand-all).
* A flat DFG has every node with ``parent = None`` and an empty hierarchy.
* Artificial start/end nodes use the ids ``START_NODE_ID`` / ``END_NODE_ID``.
* ``edges`` always holds the leaf-level DFG (``kind="flow"``).
  ``views`` holds one small graph per level of the hierarchy: the top-level
  view (``ROOT_VIEW_ID``) and, for every subprocess, its inner process
  (``kind="aggregated"`` edges between its direct children + start/end).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

START_NODE_ID = "__start__"
END_NODE_ID = "__end__"
ROOT_VIEW_ID = "root"

NodeType = Literal["activity", "subprocess", "start", "end", "gateway"]
EdgeKind = Literal["flow", "aggregated"]
ViewKind = Literal["flat", "decomposed"]


# --------------------------------------------------------------------------- #
# Graph contract
# --------------------------------------------------------------------------- #
class Node(BaseModel):
    """A vertex of the process graph (activity, subprocess, start/end, gateway)."""

    id: str
    label: str
    type: NodeType
    parent: str | None = Field(None, description="Id of the enclosing subprocess, or None at top level.")
    frequency: int = Field(0, ge=0, description="Number of events (activities) or cases (start/end).")
    depth: int = Field(0, ge=0, description="Nesting depth: 0 = top level.")
    meta: dict[str, Any] = Field(default_factory=dict, description="Free-form extras (e.g. naming source).")


class Edge(BaseModel):
    """A directed edge. ``flow`` = real directly-follows relation between leaf nodes;
    ``aggregated`` = edge between supernodes produced by the abstraction step."""

    id: str
    source: str
    target: str
    frequency: int = Field(0, ge=0)
    kind: EdgeKind = "flow"
    weight: float | None = Field(None, description="Clustering weight, if computed.")


class Hierarchy(BaseModel):
    """Derived index of the activity tree (FlexHMiner-style)."""

    roots: list[str] = Field(default_factory=list, description="Top-level subprocess ids.")
    children: dict[str, list[str]] = Field(
        default_factory=dict, description="Subprocess id -> ids of its direct children."
    )


class ViewMetrics(BaseModel):
    """Size of a single view (excluding the artificial start/end nodes)."""

    num_nodes: int
    num_edges: int
    density: float


class View(BaseModel):
    """One level of the hierarchy: what the user sees when opening ``id``
    with all of its child subprocesses collapsed."""

    id: str = Field(description="ROOT_VIEW_ID or a subprocess id.")
    label: str
    node_ids: list[str] = Field(description="Direct children (activities/subprocesses) + start/end.")
    edges: list[Edge]
    metrics: ViewMetrics


class GraphMetrics(BaseModel):
    """Readability / quality metrics of a ProcessGraph.

    ``num_nodes``/``num_edges``/``density`` describe the leaf-level DFG (incl.
    start/end), so they are identical before and after decomposition; the
    ``top_level_*`` and ``*_per_view`` fields show the effect of decomposition.
    """

    num_nodes: int
    num_edges: int
    num_activities: int
    density: float
    num_subprocesses: int = 0
    hierarchy_depth: int = 0
    top_level_nodes: int | None = None
    top_level_edges: int | None = None
    max_nodes_per_view: int | None = None
    max_edges_per_view: int | None = None
    modularity: float | None = None
    crossing_edges: int | None = Field(None, description="Activity-to-activity DF edges whose ends have different parents.")
    crossing_share: float | None = Field(None, description="crossing_edges / all activity-to-activity DF edges.")
    crossing_frequency_share: float | None = Field(
        None, description="Share of DF frequency (transitions) on crossing edges: the weighted crossing_share."
    )
    avg_clicks_to_activity: float = Field(
        0.0, description="Mean number of subprocesses to expand (= ancestors) to see an activity; 0 for a flat DFG."
    )


class LogSummary(BaseModel):
    """Basic statistics of an event log (absent for model-only imports such as BPMN)."""

    num_cases: int
    num_events: int
    num_activities: int
    num_variants: int


class ProcessGraph(BaseModel):
    """The single graph format returned by /decompose and consumed by the UI."""

    dataset_id: str
    view: ViewKind
    nodes: list[Node]
    edges: list[Edge]
    hierarchy: Hierarchy = Field(default_factory=Hierarchy)
    views: dict[str, View] = Field(default_factory=dict)
    metrics: GraphMetrics
    log_summary: LogSummary | None = None
    params: DecomposeParams | None = None
    warnings: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# API request / response models
# --------------------------------------------------------------------------- #
class EdgeWeights(BaseModel):
    """Coefficients of the combined clustering weight (method step 2)."""

    directly_follows: float = Field(0.8, ge=0)
    co_occurrence: float = Field(0.2, ge=0)
    name_similarity: float = Field(0.0, ge=0)

    @model_validator(mode="after")
    def _not_all_zero(self) -> EdgeWeights:
        if self.directly_follows + self.co_occurrence + self.name_similarity <= 0:
            raise ValueError("At least one edge-weight coefficient must be > 0.")
        return self


class SelectionWeights(BaseModel):
    """Score used to pick one split among the valid ones (2..N clusters) found on
    the resolution grid (ADDED by us, see docs/SOURCES.md):

    score = modularity * Q_w - crossing * X_w + more_clusters * [k >= 3]

    Q_w: weighted modularity of the split on the directly-follows frequencies,
    X_w: share of DF frequency between different clusters, k: number of clusters.
    """

    modularity: float = Field(1.0, ge=0)
    crossing: float = Field(0.5, ge=0)
    more_clusters: float = Field(0.05, ge=0)


class DecomposeParams(BaseModel):
    """Parameters of POST /decompose."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    mode: ViewKind = "decomposed"
    weights: EdgeWeights = Field(default_factory=EdgeWeights)
    max_cluster_size: int = Field(7, ge=2)
    max_depth: int = Field(3, ge=1)
    activity_threshold: float = Field(
        0.0, ge=0, le=1, description="Drop activities rarer than this fraction of the most frequent one."
    )
    edge_threshold: float = Field(
        0.0,
        ge=0,
        le=1,
        description="Drop edges rarer than this fraction of the most frequent edge, "
        "except those needed to keep every activity on a path from start to end.",
    )
    algorithm: Literal["leiden", "louvain"] = "leiden"
    resolution: float = Field(
        1.0, gt=0, description="Added to the fixed grid of 13 log-spaced resolutions (1/16 .. 16) searched for the best split."
    )
    selection: SelectionWeights = Field(default_factory=SelectionWeights)
    llm_naming: bool = False
    random_seed: int = 42


class ColumnMapping(BaseModel):
    """Which source columns were used as case id / activity / timestamp."""

    case_id: str
    activity: str
    timestamp: str | None = None


ColumnRole = Literal["case_id", "activity", "timestamp"]


class ColumnPreview(BaseModel):
    """Header and first rows of a CSV, so the user can tell the columns apart."""

    columns: list[str]
    rows: list[list[str]] = Field(description="First rows as text, one value per column.")


class ColumnRequest(BaseModel):
    """``detail`` of the 422 response of POST /upload when the user has to choose
    the columns: they were not detected, or the chosen ones do not work."""

    code: Literal["columns_required"] = "columns_required"
    message: str
    roles: list[ColumnRole] = Field(description="Roles the message is about.")
    suggested: dict[ColumnRole, str | None] = Field(description="Best guess per role (None = no idea).")
    preview: ColumnPreview


class UploadResponse(BaseModel):
    dataset_id: str
    filename: str
    source_format: str
    columns: ColumnMapping | None = None
    preview: ColumnPreview | None = Field(None, description="CSV only: lets the UI offer other columns.")
    summary: LogSummary | None = None
    warnings: list[str] = Field(default_factory=list)


class DatasetInfo(BaseModel):
    dataset_id: str
    filename: str
    source_format: str
    summary: LogSummary | None = None


class MetricsResponse(BaseModel):
    """Before/after metrics for one dataset (after = last decomposition, if any)."""

    dataset_id: str
    flat: GraphMetrics
    decomposed: GraphMetrics | None = None


ProcessGraph.model_rebuild()
