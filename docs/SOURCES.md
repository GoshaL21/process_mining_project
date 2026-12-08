# What we borrowed and what we added

Each borrowed idea is also tagged with a comment in the code that names its source.

| Method step | Borrowed (source) | Added by us | Code |
|---|---|---|---|
| 1. Log → DFG | Standard DFG discovery (pm4py) | Frequency filters for activities (log projection) and edges, both relative to the most frequent one | `decomposition/dfg.py` |
| 2. Edge weights | Clustering activities on a weighted graph derived from the DFG (Sun & Bauer 2016); combining name-based with structural similarity (US 12,591,599) | Symmetrised and normalised DF weight; case-level co-occurrence (Jaccard); configurable linear combination; lexical token-Jaccard standing in for embeddings | `decomposition/weights.py` |
| 3. Hierarchy | Activity tree as the hierarchy (FlexHMiner, Lu et al. 2020); graph clustering of activities (Sun & Bauer 2016); Leiden (Traag et al. 2019) and Louvain (Blondel et al. 2008) | Recursive top-down splitting with a size limit N and a depth limit; automatic resolution search for 2..N clusters per split (multiply/divide by 1.6, then bisect on a log scale once one resolution gives too few and another too many clusters); singleton clusters kept as plain activities | `decomposition/clustering.py` |
| 4. Abstraction | Log projection to build each subprocess's DFG (FlexHMiner); supernodes with aggregated edges, and separate evaluation of the high-level model and each sub-model (Sun & Bauer 2016) | Consecutive visits of the same child subprocess merged into one occurrence; explicit start/end nodes in every inner view | `decomposition/abstraction.py` |
| 5. Naming | Semantic layer on top of a structural process-graph clustering (US 12,591,599) | The LLM is used **only to name** clusters that the clustering already fixed (it never sees or changes the partition); batching of all clusters into few requests; on-disk cache keyed by activity set + model + prompt version; strict JSON validation; deterministic fallback name (most frequent activity) whenever there is no key, a timeout, an HTTP error or an invalid reply. Prompt: [`naming_v1.txt`](../backend/app/llm/prompts/naming_v1.txt) | `app/llm/`, `decomposition/naming_step.py` |
| 6. Metrics | Modularity (Newman & Girvan 2004); evaluating the abstract model and the sub-models (Sun & Bauer 2016) | Max nodes and edges per view; top-level size; crossing edges | `metrics/graph_metrics.py` |
| UI | Interactive choice of the level of detail of a clustered process graph (US 12,591,599); hierarchy navigation over the activity tree (FlexHMiner) | Edge aggregation for any mix of expanded and collapsed subprocesses; three linked views (flat, expand/collapse, level by level) | `frontend/src/graph/visible.ts` |

## References
- X. Lu, A. Gal, H. A. Reijers. *Discovering Hierarchical Processes Using Flexible Activity Trees for Event Abstraction.* ICPM 2020, arXiv:2010.08302.
- Y. Sun, B. Bauer. *A Graph and Trace Clustering-based Approach for Abstracting Mined Business Process Models.* ICEIS 2016, doi:10.5220/0005833900630074.
- US Patent 12,591,599. *Semantic clustering for process discovery graphs.*
- V. A. Traag, L. Waltman, N. J. van Eck. *From Louvain to Leiden: guaranteeing well-connected communities.* Scientific Reports 9, 2019.
- V. D. Blondel et al. *Fast unfolding of communities in large networks.* J. Stat. Mech. 2008.
- M. E. J. Newman, M. Girvan. *Finding and evaluating community structure in networks.* Phys. Rev. E 69, 2004.
