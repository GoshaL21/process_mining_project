# What we borrowed and what we added

Each borrowed idea is also tagged with a comment in the code that names its source.

| Method step | Borrowed (source) | Added by us | Code |
|---|---|---|---|
| 1. Log → DFG | Standard DFG discovery (pm4py); an edge filter that keeps every activity on a path from start to end (goal: Chapela-Campa et al. 2022) | Frequency filters for activities (log projection) and edges, both relative to the most frequent one; how the edge filter reaches that goal: besides the edges above the cut-off it keeps two trees of strongest edges, one from the start and one to the end | `decomposition/dfg.py` |
| 2. Edge weights | Clustering activities on a weighted graph derived from the DFG (Sun & Bauer 2016); combining name-based with structural similarity (US 12,591,599) | Symmetrised and normalised DF weight; case-level co-occurrence (Jaccard); configurable linear combination; lexical token-Jaccard standing in for embeddings | `decomposition/weights.py` |
| 3. Hierarchy | Activity tree as the hierarchy (FlexHMiner, Lu et al. 2020); graph clustering of activities (Sun & Bauer 2016); Leiden (Traag et al. 2019) and Louvain (Blondel et al. 2008) | Recursive top-down splitting with a size limit N and a depth limit; hierarchy cleanup (a subprocess with ≤ N + 2 activities is not split again; a subprocess whose view has exactly one child subprocess or ≤ 2 nodes is flattened into its parent if the parent stays ≤ N nodes); resolution selection per split: Leiden on a fixed grid of resolutions, best valid split by the score below (fallback: bisection search for any 2..N split); singleton clusters kept as plain activities | `decomposition/clustering.py` |
| 4. Abstraction | Log projection to build each subprocess's DFG (FlexHMiner); supernodes with aggregated edges, and separate evaluation of the high-level model and each sub-model (Sun & Bauer 2016) | Consecutive visits of the same child subprocess merged into one occurrence; explicit start/end nodes in every inner view | `decomposition/abstraction.py` |
| 5. Naming | Semantic layer on top of a structural process-graph clustering (US 12,591,599) | The LLM is used **only to name** clusters that the clustering already fixed (it never sees or changes the partition); batching of all clusters into few requests; on-disk cache keyed by activity set + model + prompt version; strict JSON validation; deterministic fallback name (most frequent activity) whenever there is no key, a timeout, an HTTP error or an invalid reply. Prompt: [`naming_v1.txt`](../backend/app/llm/prompts/naming_v1.txt) | `app/llm/`, `decomposition/naming_step.py` |
| 6. Metrics | Modularity (Newman & Girvan 2004); evaluating the abstract model and the sub-models (Sun & Bauer 2016) | Max nodes and edges per view; top-level size; crossing edges | `metrics/graph_metrics.py` |
| UI | Interactive choice of the level of detail of a clustered process graph (US 12,591,599); hierarchy navigation over the activity tree (FlexHMiner); layered layout (ELK); node order by the greedy heuristic of Eades, Lin & Smyth 1993 | The heuristic weighted by edge frequency, with loops starting where cases enter them; the edge cap of dense flat graphs keeps every activity connected; edge aggregation for any mix of expanded and collapsed subprocesses; three linked views (flat, expand/collapse, level by level) | `frontend/src/graph/visible.ts`, `order.ts`, `style.ts` |

## Resolution selection (added by us)

For every split, community detection runs with a fixed seed on 13 log-spaced
resolutions from 1/16 to 16, plus the user's `resolution` if it is not already
on the grid. Each distinct result with 2..N clusters is scored:

```
score = w_mod · Q_w  −  w_cross · X_w  +  w_k · [k ≥ 3]

Q_w = Σ_c ( L_c / m − (d_c / 2m)² )      weighted modularity (Newman 2004)
X_w = 1 − Σ_c L_c / m                     share of DF frequency between clusters
```

- `m`: total symmetric directly-follows frequency between the activities being
  split (self-loops excluded).
- `L_c`: the frequency inside cluster `c`.
- `d_c`: the summed frequency of the edges incident to `c`'s activities.
- `k`: the number of clusters.

Defaults: `w_mod = 1.0`, `w_cross = 0.5`, `w_k = 0.05`, configurable as
`selection` in `POST /decompose`. The split with the highest score wins; ties go
to the lower resolution. If no grid point gives 2..N clusters, a bisection
search (multiply/divide by 1.6, then bisect on a log scale between the largest
"too few" and the smallest "too many" resolution) returns the first valid split.
If there are no DF counts (DF weight 0), the similarity weights are used instead.

Why: Leiden's own objective (RB configuration, γ = resolution) does not tell
which γ to use. Taking the first γ that gives 2..N clusters made the result
depend on the start value (on Sepsis: 3 or 6 top-level nodes). The score ranks
the candidates on the quantity the user sees: how much of the flow stays inside
a box (Q_w, X_w). The small bonus favours a richer split over a plain 2-way one
when the two are close. The grid is fixed rather than centred on the start
value, so the start resolution can only add a candidate.

## References
- X. Lu, A. Gal, H. A. Reijers. *Discovering Hierarchical Processes Using Flexible Activity Trees for Event Abstraction.* ICPM 2020, arXiv:2010.08302.
- Y. Sun, B. Bauer. *A Graph and Trace Clustering-based Approach for Abstracting Mined Business Process Models.* ICEIS 2016, doi:10.5220/0005833900630074.
- US Patent 12,591,599. *Semantic clustering for process discovery graphs.*
- V. A. Traag, L. Waltman, N. J. van Eck. *From Louvain to Leiden: guaranteeing well-connected communities.* Scientific Reports 9, 2019.
- V. D. Blondel et al. *Fast unfolding of communities in large networks.* J. Stat. Mech. 2008.
- M. E. J. Newman, M. Girvan. *Finding and evaluating community structure in networks.* Phys. Rev. E 69, 2004.
- D. Chapela-Campa, M. Dumas, M. Mucientes, M. Lama. *Efficient edge filtering of directly-follows graphs for process mining.* Information Sciences, 2022.
- P. Eades, X. Lin, W. F. Smyth. *A fast and effective heuristic for the feedback arc set problem.* Information Processing Letters 47, 1993.
