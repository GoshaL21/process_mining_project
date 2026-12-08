# Experiment results

Two runs of the same experiments:

* **Baseline** (commit `9b47cd4`): first version of the method. Results in
  `results/` (CSV files, `graphs/`, `hierarchies.md`, `screenshots/`).
* **v2** (2026-12-08, after the fixes below). Results in `results/v2/`, with
  the same layout plus `runtime_cold.csv` (first import) and `comparison.csv`.

Both use `experiments/run_all.py` and `experiments/sweep.py` with default
parameters. `experiments/compare.py` builds the before/after tables. The
baseline lacked the two new metrics, so for it they are recomputed from its
saved graphs.

**Setup.** Default parameters for every log: weights DF 0.8 / co-occurrence 0.2
/ name 0, at most N = 7 activities per view, max depth 3, Leiden, resolution
1.0, seed 42, no filtering except BPI 2019 in v2 (see below), and only
`complete` lifecycle events. LLM naming is off, so the subprocess names are
the fallback names ("most frequent activity +k"). Machine: MacBook, 8 cores,
16 GB RAM.

**Metric glossary.**
* *Flat*: the full DFG of all activities (start/end not counted).
* *Top*: nodes and edges in the top-level view.
* *Max view*: the largest single view the user ever has to read.
* *Q*: modularity of the top-level partition on the undirected, frequency-weighted DF graph.
  An activity directly at the top level counts as its own community.
* *Crossing DF edges*: share of activity-to-activity DF edges whose two
  activities have different parents (any subprocess boundary, not only the
  top level).
* *Crossing transitions*: the same, weighted by edge frequency (share of all
  transitions).
* *Avg. clicks*: mean number of subprocesses a user must expand before an
  activity is visible (0 for a flat DFG).

## v2: what changed

| Commit | Change |
|---|---|
| `b6dcbd4` | Parsed logs cached as Parquet (key: file SHA-256 + importer version + options) |
| `1a0890b` | Flat view: above 200 edges only the 200 most frequent are drawn, with a notice and "show all edges" |
| `ffa0b3e` | Resolution chosen by a score over a fixed grid of 13 resolutions (+ the user's), instead of the first that gives 2..N clusters |
| `ba6cb2e` | Hierarchy cleanup: a subprocess with ≤ N + 2 activities is not split; subprocesses with one child subprocess or ≤ 2 nodes are flattened |
| `0867310` | BPI 2019: activity filter 0.1 % (relative to the most frequent activity) |
| `d1204d3` | New metrics: crossing transitions (weighted) and average clicks |
| `d81c42f` | Filter sliders in 0.1 % steps (the 0.1 % filter could not be set in the UI before) |

Split score (documented in `docs/SOURCES.md`):
`score = 1.0 · Q_w − 0.5 · X_w + 0.05 · [k ≥ 3]`, where Q_w is the weighted
modularity of the split on DF frequencies and X_w is the share of DF frequency
between its clusters.

## v2: overview (baseline → v2)

| Log | Max view nodes | Subprocesses | Depth | Avg. clicks | Q | Crossing edges | Crossing transitions | Runtime (s), first / cached import |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| repairExample | 6 → 6 | 2 → 1 | 1 → 1 | 1.00 → 0.75 | 0.21 → 0.07 | 16 % → 16 % | 17 % → 17 % | 0.1 → 0.1 / 0.1 |
| running-example | 4 → 4 | 2 → 2 | 1 → 1 | 1.00 → 1.00 | 0.15 → 0.15 | 38 % → 38 % | 33 % → 33 % | 0.0 → 0.1 / 0.0 |
| Sepsis | 4 → 4 | 6 → 5 | 2 → 2 | 1.62 → 1.50 | 0.27 → 0.27 | 78 % → 78 % | 32 % → 32 % | 0.5 → 0.5 / 0.1 |
| Road Traffic | 5 → 5 | 3 → 3 | 1 → 1 | 1.00 → 1.00 | 0.22 → 0.22 | 64 % → 64 % | 29 % → 29 % | 22.2 → 20.4 / 5.4 |
| BPI 2012 | 7 → **9** | 6 → 3 | 2 → 1 | 1.39 → **1.00** | 0.43 → 0.43 | 47 % → 38 % | 26 % → **14 %** | 7.2 → 6.8 / 1.0 |
| BPI 2017 | 7 → 7 | 7 → 5 | 2 → 2 | 1.50 → 1.33 | 0.50 → 0.50 | 66 % → 65 % | 21 % → 21 % | 41.7 → 39.6 / **2.9** |
| BPI 2019 (filter 0.1 %) | 7 → 7 | 14 → 7 | 3 → 2 | 2.17 → **1.43** | 0.02 → **0.20** | 80 % → 75 % | 27 % → 27 % | 80.0 → 70.0 / **13.5** |
| BPI 2019, no filter | 7 → 7 | 14 → 11 | 3 → 2 | 2.17 → 1.41 | 0.02 → **0.20** | 80 % → 78 % | 27 % → 27 % | 80.0 → – / 15.4 |

![Nodes per view before vs. after (v2)](results/v2/plots/before_after_view_size.png)

**Summary.**
* **Speed:** with a cached import, every log runs in under 16 s, and the two
  logs that were over 30 s (BPI 2017: 42 s, BPI 2019: 80 s) now take 2.9 s and
  13.5 s. The first import is still slow (pm4py), but only once per file. With
  cached imports, the peak memory of the full run is 1.6 GB instead of 4.7 GB
  (only three columns are kept). A first run still peaks at 4.5 GB while
  pm4py parses BPI 2019.
* **UI:** the flat view of BPI 2019 now lays out in about 3 s instead of about
  35 s: 200 of 538 edges, carrying 99.7 % of the transitions. Re-uploading BPI 2019
  takes about 23 s until the top level is shown, instead of about 90 s (most of
  that is sending 730 MB to the backend).
* **Thinner hierarchies, fewer clicks:** every log that had 2-node or
  single-child subprocesses lost them. Average clicks to an activity drop on 5
  of 7 logs (BPI 2019: 2.17 → 1.43) and never rise.
* **Quality:** the split score fixed the worst case: BPI 2019's Q goes from
  0.02 to 0.20. The method changes alone do this; the unfiltered run gives the
  same Q. Elsewhere the top-level partitions are unchanged, so Q is equal. The
  one drop (repairExample) is a metric artifact (see below).
* **Robustness:** the result no longer depends on the resolution value. In the
  sweep, 0.5, 1 and 2 give identical results for all 9 combinations of N and
  weights.
* **Trade-off:** views of up to N + 2 = 9 nodes are now allowed for
  subprocesses (BPI 2012: one view of 9 nodes and 40 edges).

## v2: per log (baseline vs. v2)

### repairExample

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 8 | 8 |
| Top-level nodes / edges | 2 / 1 | 3 / 2 |
| Max nodes / edges per view | 6 / 15 | 6 / 15 |
| Subprocesses | 2 | 1 |
| Hierarchy depth | 1 | 1 |
| Avg. clicks to an activity | 1.00 | 0.75 |
| Modularity Q | 0.21 | 0.07 |
| Crossing DF edges (share) | 16 % | 16 % |
| Crossing transitions (weighted share) | 17 % | 17 % |
| Runtime, first import (s) | 0.1 | 0.1 |
| Runtime, cached import (s) | – | 0.1 |

`Register` + `Analyze Defect` formed a 2-node subprocess. It is flattened, so
the top level now shows the repair subprocess plus these two activities (3
nodes). Q drops from 0.21 to 0.07 only because the metric counts the two
top-level activities as single-activity communities: the clusters themselves
are unchanged, and the crossing shares are identical.

### running-example

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 8 | 8 |
| Top-level nodes / edges | 2 / 2 | 2 / 2 |
| Max nodes / edges per view | 4 / 9 | 4 / 9 |
| Subprocesses | 2 | 2 |
| Hierarchy depth | 1 | 1 |
| Avg. clicks to an activity | 1.00 | 1.00 |
| Modularity Q | 0.15 | 0.15 |
| Crossing DF edges (share) | 38 % | 38 % |
| Crossing transitions (weighted share) | 33 % | 33 % |
| Runtime, first import (s) | 0.0 | 0.1 |
| Runtime, cached import (s) | – | 0.0 |

Unchanged. The two clusters already had 4 activities each, and the rework loop
(`reinitiate request` → `check ticket`) still crosses between them.

### Sepsis

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 16 | 16 |
| Top-level nodes / edges | 3 / 6 | 3 / 6 |
| Max nodes / edges per view | 4 / 9 | 4 / 9 |
| Subprocesses | 6 | 5 |
| Hierarchy depth | 2 | 2 |
| Avg. clicks to an activity | 1.62 | 1.50 |
| Modularity Q | 0.27 | 0.27 |
| Crossing DF edges (share) | 78 % | 78 % |
| Crossing transitions (weighted share) | 32 % | 32 % |
| Runtime, first import (s) | 0.5 | 0.5 |
| Runtime, cached import (s) | – | 0.1 |

`Release A` + `Return ER` (a 2-node subprocess) are now direct children of the
admission box, which has 4 nodes. The top-level split (admission and wards /
lab tests / ER triage) is unchanged. The new weighted metric puts the
spaghetti finding in proportion: 78 % of the DF edges cross a boundary, but
only 32 % of the transitions do. Most crossing edges are rare back-and-forth
moves, such as lab tests repeated later in the stay.

### Road Traffic Fines

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 11 | 11 |
| Top-level nodes / edges | 3 / 6 | 3 / 6 |
| Max nodes / edges per view | 5 / 18 | 5 / 18 |
| Subprocesses | 3 | 3 |
| Hierarchy depth | 1 | 1 |
| Avg. clicks to an activity | 1.00 | 1.00 |
| Modularity Q | 0.22 | 0.22 |
| Crossing DF edges (share) | 64 % | 64 % |
| Crossing transitions (weighted share) | 29 % | 29 % |
| Runtime, first import (s) | 22.2 | 20.4 |
| Runtime, cached import (s) | – | 5.4 |

Clusters unchanged. The cached import cuts the run from 20 s to 5 s.
`Payment` still sits in the "Create Fine" box (see the baseline notes).

### BPI Challenge 2012

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 23 | 23 |
| Top-level nodes / edges | 3 / 6 | 3 / 6 |
| Max nodes / edges per view | 7 / 40 | 9 / 40 |
| Subprocesses | 6 | 3 |
| Hierarchy depth | 2 | 1 |
| Avg. clicks to an activity | 1.39 | 1.00 |
| Modularity Q | 0.43 | 0.43 |
| Crossing DF edges (share) | 47 % | 38 % |
| Crossing transitions (weighted share) | 26 % | 14 % |
| Runtime, first import (s) | 7.2 | 6.8 |
| Runtime, cached import (s) | – | 1.0 |

The offer-handling cluster (9 activities) is no longer split into three small
boxes of 4, 3 and 2 activities (N + 2 rule). The hierarchy becomes one level
deep, every activity is one click away, and the share of transitions crossing
a boundary drops from 26 % to 14 %: the old inner split cut the main offer
flow (create → send → select → accept). The cost is a 9-node, 40-edge view,
the densest in the study.

### BPI Challenge 2017

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 24 | 24 |
| Top-level nodes / edges | 3 / 6 | 3 / 6 |
| Max nodes / edges per view | 7 / 27 | 7 / 27 |
| Subprocesses | 7 | 5 |
| Hierarchy depth | 2 | 2 |
| Avg. clicks to an activity | 1.50 | 1.33 |
| Modularity Q | 0.50 | 0.50 |
| Crossing DF edges (share) | 66 % | 65 % |
| Crossing transitions (weighted share) | 21 % | 21 % |
| Runtime, first import (s) | 41.7 | 39.6 |
| Runtime, cached import (s) | – | 2.9 |

The two 2-activity clusters (`O_Accepted` + `A_Pending`; `O_Sent (online
only)` + `W_Call after offers`) are flattened into the validation box, which
now shows 6 nodes: the incomplete-files loop, the refusal sub-box and these
four activities. The cached import cuts the run from 40 s to 3 s.

### BPI Challenge 2019

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 42 | 30 |
| Top-level nodes / edges | 4 / 8 | 4 / 12 |
| Max nodes / edges per view | 7 / 26 | 7 / 26 |
| Subprocesses | 14 | 7 |
| Hierarchy depth | 3 | 2 |
| Avg. clicks to an activity | 2.17 | 1.43 |
| Modularity Q | 0.02 | 0.20 |
| Crossing DF edges (share) | 80 % | 75 % |
| Crossing transitions (weighted share) | 27 % | 27 % |
| Runtime, first import (s) | 80.0 | 70.0 |
| Runtime, cached import (s) | – | 13.5 |

#### BPI 2019 without the activity filter

| Metric | Baseline | v2 |
|---|---:|---:|
| Activities | 42 | 42 |
| Top-level nodes / edges | 4 / 8 | 7 / 25 |
| Max nodes / edges per view | 7 / 26 | 7 / 26 |
| Subprocesses | 14 | 11 |
| Hierarchy depth | 3 | 2 |
| Avg. clicks to an activity | 2.17 | 1.41 |
| Modularity Q | 0.02 | 0.20 |
| Crossing DF edges (share) | 80 % | 78 % |
| Crossing transitions (weighted share) | 27 % | 27 % |
| Runtime, first import (s) | 80.0 | – |
| Runtime, cached import (s) | – | 15.4 |

* **Method changes:** the baseline put the whole main flow in one top-level
  box, reached through a 3-level chain with two 2-node views. The split score
  now separates it into "Record Goods Receipt +6" (requisition, PO item,
  order confirmation, goods receipt, service entry, vendor invoice) and
  "Record Invoice Receipt +2" (invoice receipt, clearing, payment block) at the
  top level. Q rises from 0.02 to 0.20 and the depth from 3 to 2, with or
  without the filter. The exception box now holds three coherent groups:
  deletions and approvals, cancellations and debit memos, and quantity, price
  and delivery changes.
* **Filter (0.1 %):** removes 12 rare activities (843 of 1.6M events). Without
  it, the SRM error states and the currency/payment-term changes stay in
  small top-level boxes (top view 7 nodes and 25 edges, compared with 4 and 12).
  One of them, `SRM: Incomplete +1`, has only 2 nodes but is kept: flattening it
  would make the top level 8 > N nodes.
* **Runtime:** 13.5 s with a cached import (80 s in the baseline). Clustering
  takes 5 s and the metrics 3 s; the 13-point grid adds no measurable time,
  because computing the co-occurrence dominates.

## v2: parameter sweep (Sepsis)

Same grid as the baseline (`results/v2/sweep_sepsis.csv`). The "resolution"
axis is now the extra grid point.

![Modularity vs N (v2)](results/v2/plots/sweep_modularity.png)
![Readability vs N (v2)](results/v2/plots/sweep_readability.png)
![Modularity heat map (v2)](results/v2/plots/sweep_resolution_heatmap.png)

* **No dependence on the resolution value:** for each of the 9 combinations of
  N and weights, resolutions 0.5, 1 and 2 give identical results (the heat map
  rows are flat). In the baseline the top level had 3 or 6 nodes depending on
  the start value.
* **Weights:** DF only gives 4 clusters (Q 0.28), 0.8/0.2 gives 3 (Q 0.27), and
  0.5/0.5 gives 2–3 (Q 0.12). The score now avoids the many-cluster splits the
  first-hit search sometimes returned (0.5/0.5 with 7 boxes): their crossing
  penalty is too high.
* **N:** N = 5 and N = 7 give the same tree. N = 10 keeps a 10-activity
  cluster as one view (10 ≤ N + 2), depth 1.
* **Seeds:** 20 seeds still give a single top-level partition.

## v2: status of the baseline limits

| Limit (baseline) | Status in v2 |
|---|---|
| Sensitive to start resolution | **Fixed**: identical results for resolution 0.5 / 1 / 2 (sweep) |
| Deep, thin hierarchy (BPI 2019, 2-activity clusters) | **Fixed** for single-child and ≤ 2-node subprocesses, unless the parent would exceed N (one case: BPI 2019 without the filter) |
| Modularity near 0 on BPI 2019 | **Fixed** by the split score (0.02 → 0.20) |
| Slow import (BPI 2017: 37 s, BPI 2019: 58 s) | **Fixed for repeat imports** (cached import < 0.4 s); the first import is unchanged |
| Slow UI on dense graphs | **Fixed** by default (top 200 edges, about 3 s); "show all edges" is still slow |
| Rare-activity grab bags (BPI 2019) | **Fixed** with the 0.1 % filter; without it, small rare-activity boxes remain at the top |
| Too flat for small logs (repairExample) | Partly: the 2-node box is gone; the log still has a single 6-activity subprocess |
| Activities used in many phases (`Payment`, Sepsis releases) | Open: a property of the undirected clustering |
| Loops across clusters | Open: 16–78 % of DF edges still cross. The weighted share (14–33 %) shows that most crossings are rare transitions |
| New: views up to N + 2 nodes | By design of the cleanup rule (BPI 2012: 9 nodes / 40 edges) |
| New: Q is lower when activities sit directly at the top level | Metric artifact (each such activity is its own community); read Q together with the crossing shares |

---

# Baseline (commit `9b47cd4`)

The sections below are the original results, unchanged except that headings
were demoted one level. Their crossing column counts any subprocess boundary
(see the glossary).

### Overview

| Log | Cases | Events | Activities | Variants | Flat nodes / edges | Top nodes / edges | Max view nodes / edges | Subprocesses | Depth | Q | Crossing |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| repairExample | 1,104 | 7,733 | 8 | 62 | 8 / 19 | 2 / 1 | 6 / 15 | 2 | 1 | 0.21 | 16 % |
| running-example | 6 | 42 | 8 | 6 | 8 / 16 | 2 / 2 | 4 / 9 | 2 | 1 | 0.15 | 38 % |
| Sepsis | 1,050 | 15,214 | 16 | 846 | 16 / 115 | 3 / 6 | 4 / 9 | 6 | 2 | 0.27 | 78 % |
| Road Traffic Fines | 150,370 | 561,470 | 11 | 231 | 11 / 70 | 3 / 6 | 5 / 18 | 3 | 1 | 0.22 | 64 % |
| BPI 2012 | 13,087 | 164,506 | 23 | 4,336 | 23 / 138 | 3 / 6 | 7 / 40 | 6 | 2 | 0.43 | 47 % |
| BPI 2017 | 31,509 | 475,306 | 24 | 5,623 | 24 / 159 | 3 / 6 | 7 / 27 | 7 | 2 | 0.50 | 66 % |
| BPI 2019 | 251,734 | 1,595,923 | 42 | 11,973 | 42 / 498 | 4 / 8 | 7 / 26 | 14 | 3 | 0.02 | 80 % |

![Nodes per view before vs. after](results/plots/before_after_view_size.png)

**Main result.** On every log, no view has more than N = 7 nodes. The largest
graph a user has to read goes from 42 nodes and 498 edges (flat BPI 2019) to 7
nodes and 26 edges, and from 23–24 activities to 7 for the two loan logs. No
warnings were raised: every split found 2..N clusters.

### Runtime (seconds)

| Log | Import | DFG | Clustering | Abstraction | Metrics | Total |
|---|---:|---:|---:|---:|---:|---:|
| repairExample | 0.02 | 0.01 | 0.02 | 0.01 | 0.01 | 0.09 |
| running-example | 0.02 | 0.00 | 0.00 | 0.00 | 0.00 | 0.04 |
| Sepsis | 0.39 | 0.01 | 0.04 | 0.02 | 0.01 | 0.50 |
| Road Traffic Fines | 15.5 | 0.64 | 2.0 | 0.54 | 1.4 | 22.4 |
| BPI 2012 | 5.8 | 0.16 | 0.42 | 0.18 | 0.15 | 7.2 |
| **BPI 2017** | **37.3** | 0.67 | 1.6 | 0.70 | 0.47 | **42.1** |
| **BPI 2019** | **58.5** | 2.0 | 8.1 | 3.2 | 2.6 | **80.0** |

Naming took 0 s because it was off. With an LLM it is one request per 25
clusters, and cached names cost nothing. The full run over all 7 logs took
154 s with a peak RSS of 4.7 GB (BPI 2019).

### Per log

#### repairExample (small, 8 activities)

| Subprocess | Activities |
|---|---|
| Test Repair +5 | Repair (Simple), Repair (Complex), Test Repair, Restart Repair, Inform User, Archive Repair |
| Register +1 | Register, Analyze Defect |

* **Works:** intake (register, analyse) is separated from the repair–test–restart loop.
* **Limit (too flat):** 8 activities is just over N = 7, so the top level is
  only 2 boxes and one of them still holds 6 of the 8 activities. For a log this
  small, the decomposition adds a click without making anything easier to read.

#### running-example (small, 8 activities)

| Subprocess | Activities |
|---|---|
| check ticket +3 | register request, examine casually, examine thoroughly, check ticket |
| decide +3 | decide, reinitiate request, pay compensation, reject request |

* **Works:** splits the log into intake/examination and decision/outcome.
* **Limit (loop across clusters):** `reinitiate request` sits in the decision
  cluster but leads back to `check ticket`/`examine` in the other cluster. The
  loop shows up as a back edge between the two boxes (2 top-level edges, 38 %
  of DF edges crossing), so the rework cycle is only visible after expanding.

#### Sepsis (medium, 16 activities, spaghetti)

| Subprocess | Activities |
|---|---|
| Admission NC +9 → Admission IC +3 | Admission IC, Release B, Release D, Release E |
| Admission NC +9 → Admission NC +3 | Admission NC, IV Antibiotics, IV Liquid, Release C |
| Admission NC +9 → Release A +1 | Release A, Return ER |
| Leucocytes +2 | Leucocytes, CRP, LacticAcid |
| ER Triage +2 | ER Registration, ER Triage, ER Sepsis Triage |

* **Works:** clear clusters for ER intake and lab tests, and a 3-level
  hierarchy whose views have at most 4 nodes.
* **Limit (mixed clusters):** the five release types are spread over three
  clusters and paired with the admission ward they usually follow. This makes
  sense in terms of control flow, but a domain expert would expect one
  "Discharge" group.
* **Limit (crossing edges):** lab tests are repeated throughout the stay, so
  78 % of the DF edges cross subprocess borders and Q is only 0.27. On a
  spaghetti log the boxes are readable, but the top level is still almost fully
  connected (6 edges between 3 boxes).

#### Road Traffic Fines (medium, 11 activities, 560k events)

| Subprocess | Activities |
|---|---|
| Insert Date Appeal to Prefecture +4 | Insert Date Appeal to Prefecture, Send Appeal to Prefecture, Receive Result Appeal from Prefecture, Notify Result Appeal to Offender, Appeal to Judge |
| Insert Fine Notification +2 | Insert Fine Notification, Add penalty, Send for Credit Collection |
| Create Fine +2 | Create Fine, Send Fine, Payment |

* **Works:** the appeal sub-process (prefecture and judge) is isolated cleanly,
  and the notification/penalty/collection path is a separate box.
* **Limit (activity used in many phases):** `Payment` can happen after any step
  but lands in the "Create Fine" cluster, because most payments directly follow
  `Create Fine`. Edges into Payment from the other two boxes make up most of the
  64 % crossing share.
* **Limit (shallow):** with 11 activities the hierarchy has depth 1.

#### BPI Challenge 2012 (large, 23 activities, complete events only)

| Subprocess | Activities |
|---|---|
| W_Completeren aanvraag +8 → W_Completeren aanvraag +3 | W_Completeren aanvraag, W_Nabellen offertes, A_CANCELLED, O_CANCELLED |
| W_Completeren aanvraag +8 → O_SELECTED +2 | O_SELECTED, A_ACCEPTED, A_FINALIZED |
| W_Completeren aanvraag +8 → O_SENT +1 | O_CREATED, O_SENT |
| W_Nabellen incomplete dossiers +6 | A_REGISTERED, A_APPROVED, A_ACTIVATED, O_ACCEPTED, O_SENT_BACK, W_Valideren aanvraag, W_Nabellen incomplete dossiers |
| A_SUBMITTED +6 | A_SUBMITTED, A_PARTLYSUBMITTED, A_PREACCEPTED, A_DECLINED, O_DECLINED, W_Afhandelen leads, W_Beoordelen fraude |

* **Works well (Q = 0.43, second highest):** the three top-level boxes match
  the known phases of this log: application intake and pre-screening, offer
  handling (create, send, select, cancel), and validation and approval. The
  clusters mix the A_/O_/W_ prefixes, so they follow behaviour rather than
  naming.
* **Limit (outcome activities):** decline and cancel outcomes are attached to
  the phase where they mostly occur (`A_DECLINED` to intake, `A_CANCELLED` to
  offers) instead of forming an "end states" group.
* The 7-node view (validation) has 40 edges, the densest view across all logs.

#### BPI Challenge 2017 (large, 24 activities)

| Subprocess | Activities |
|---|---|
| A_Validating +11 → A_Validating +4 | A_Validating, A_Incomplete, O_Returned, W_Validate application, W_Call incomplete files |
| A_Validating +11 → O_Refused +2 | O_Refused, A_Denied, W_Assess potential fraud |
| A_Validating +11 → O_Accepted +1 | O_Accepted, A_Pending |
| A_Validating +11 → O_Sent (online only) +1 | O_Sent (online only), W_Call after offers |
| O_Created +6 | O_Create Offer, O_Created, O_Sent (mail and online), O_Cancelled, A_Complete, A_Cancelled, W_Complete application |
| A_Create Application +4 | A_Create Application, A_Submitted, A_Concept, A_Accepted, W_Handle leads |

* **Works (Q = 0.50, the highest):** the same three phases as in 2012
  (application, offers, validation/decision). The validation box splits into
  the incomplete-files loop, refusal, and acceptance, which is a readable
  2-level story.
* **Limit (tiny clusters):** two inner clusters have only 2 activities
  (`O_Accepted` + `A_Pending` always occur together, 17,228 each). Each one is
  an extra click for little information.
* **Slow:** 42 s, of which 37 s is XES import (see below).

#### BPI Challenge 2019 (large, 42 activities, 1.6M events)

| Subprocess | Activities |
|---|---|
| Record Goods Receipt +11 → Record Goods Receipt +8 → Record Goods Receipt +5 | Create Purchase Order Item, Create Purchase Requisition Item, Receive Order Confirmation, Record Goods Receipt, Record Service Entry Sheet, Vendor creates invoice |
| … → Record Goods Receipt +8 → Change Quantity +2 | Change Quantity, Change Price, Release Purchase Requisition |
| Record Goods Receipt +11 → Record Invoice Receipt +2 | Record Invoice Receipt, Clear Invoice, Remove Payment Block |
| Delete Purchase Order Item +16 (4 children) | deletions/blocks/approvals (6), subsequent invoices + misc. (5), cancellations/debit memo (4), Change Currency + Change payment term |
| SRM: In Transfer to Execution Syst. +10 (2 children) | the SRM life-cycle (7), SRM deleted/failed + Change Final Invoice Indicator (4) |
| SRM: Incomplete +1 | SRM: Incomplete, SRM: Held (6 events each) |

* **Works:** 42 activities and 498 edges become views of at most 7 nodes. The
  "happy path" (create PO item → goods receipt → invoice → clear), the
  exception handling (deletions, cancellations, changes), and the SRM system
  events end up in separate boxes, which is a sensible first cut.
* **Limit (low modularity, Q = 0.02):** one box holds the main flow, which
  carries almost all of the DF frequency. A partition with one dominant
  community can hardly beat the modularity null model, so Q is near zero even
  though the split is meaningful. On logs like this, Q is the wrong yardstick.
* **Limit (deep and thin):** to reach the main flow you open 3 levels, and two
  of those views contain only 2 nodes each (`sp::2` → `sp::2.1` → `sp::2.1.1`).
* **Limit (rare-activity grab bags):** `SRM: Incomplete +1` (6 events each) is
  a top-level box, and the "subsequent invoice" cluster mixes unrelated rare
  changes (`Change Storage Location`, `Update Order Confirmation`,
  `Set Payment Block`). Rare activities have tiny DF weights, so Leiden puts
  them wherever is cheapest. An activity filter (e.g. 0.1 %) would remove most
  of them.
* **Slow:** 80 s in total (58.5 s import, 8 s clustering), plus about 90 s for
  browser upload and decomposition in the UI.

### Parameter sweep (Sepsis)

27 runs: N ∈ {5, 7, 10} × start resolution ∈ {0.5, 1, 2} × weights DF/co-occurrence
∈ {1.0/0.0, 0.8/0.2, 0.5/0.5} (`results/sweep_sepsis.csv`).

![Modularity vs N](results/plots/sweep_modularity.png)
![Readability vs N](results/plots/sweep_readability.png)
![Modularity heat map](results/plots/sweep_resolution_heatmap.png)

* **Co-occurrence weight:** more co-occurrence lowers modularity (DF only 0.28,
  0.8/0.2 0.27, 0.5/0.5 0.12 at start resolution 1). Lab tests, triage and
  admission occur in almost every case, so their Jaccard values are all close to
  1 and blur the phases. This matches the repairExample finding in the README
  (Q 0.21 → 0.01). The 0.8/0.2 default costs little modularity, and its
  largest view is the smallest for N ≤ 7 (4 nodes).
* **N:** modularity does not depend on N here, because the top-level split
  already has ≤ 5 clusters at the start resolution. N mainly decides whether
  big clusters are split again. With N = 10, the 10-activity cluster is not
  split (largest view 10, depth 1) and the crossing share drops (fewer, bigger
  boxes).
* **Start resolution:** this matters more than expected. With N = 7 and
  0.8/0.2, the top level has 6 nodes at start resolution 0.5 or 2, but 3 nodes
  at 1.0. The search stops at the *first* resolution that gives 2..N clusters,
  so starting high gives many small clusters and starting low gives few big
  ones. One setting (N = 5, resolution 2, 0.5/0.5) even gave Q ≈ 0.
* **Seeds:** the default setting gives the same top-level partition for all 20
  seeds (`seed_stability_sepsis.csv`), so Leiden's randomness is not an issue
  at this size.

**Bug found by the sweep (fixed).** The first sweep had a run where the
resolution search alternated between 0.8 (1 cluster) and 1.28 (7 clusters)
without ever trying a value in between. It ended with a view of 7 clusters
where N = 5 was asked for. The search now bisects on a log scale between the
largest "too few" and the smallest "too many" resolution, and a regression
test covers it (`test_resolution_search_bisects_instead_of_oscillating`). All
numbers above are from the fixed version.

### Summary of limits

| Limit | Where | Why |
|---|---|---|
| Clusters mix unrelated activities | BPI 2019 (rare changes), Road Traffic (`Payment`), Sepsis (release types) | Rare activities and activities that occur in many phases have weak or spread DF ties, so the clustering puts them wherever is cheapest |
| Very flat hierarchy | repairExample, running-example, Road Traffic (depth 1, 2–3 top boxes) | Logs only slightly bigger than N get one split; the extra click adds little |
| Deep, thin hierarchy | BPI 2019 (3 levels, 2-node views), BPI 2017 (2-activity clusters) | Recursive splitting always creates ≥ 2 children, even when one child is tiny |
| Loops across clusters | running-example (reinitiate), Sepsis (lab tests), BPI 2012/2017 (offer ↔ validation) | Clustering is undirected, so rework loops become back edges between boxes; 47–80 % of DF edges cross on the real logs |
| Modularity misleading | BPI 2019 (Q = 0.02 with a meaningful split) | One dominant flow carries most of the weight |
| Sensitive to start resolution | Sepsis sweep (3 vs. 6 top nodes) | First-hit resolution search |
| Slow import | BPI 2017 (37 s), BPI 2019 (58 s), Road Traffic (15 s) | pm4py XES parsing (pure Python); the pipeline itself takes ≤ 21 s even on BPI 2019 |
| Slow UI on dense graphs | BPI 2019 flat view: about 35 s of blocked browser | ELK layered layout of 42 nodes and 498 edges runs on the main thread |

The fixes applied after this baseline, and their effect, are in the v2 section above.
