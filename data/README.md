# Event logs

`samples/` holds the small logs used by the tests and the demo:

| File | Source | Cases / events / activities |
|---|---|---|
| `repairExample.csv` | ProM tutorial log (Disco-style CSV export) | 1104 / 7733 (complete events) / 8 |
| `repairExample.xes` | ProM example logs (promtools.org) | same log, XES with start+complete events |
| `running-example.xes` | pm4py test data | 6 / 42 / 8 |

Larger logs (Sepsis, Road Traffic Fine Management, BPI Challenge 2012/2017/2019)
are downloaded from the 4TU.ResearchData repository and placed directly in
`data/`. They are gitignored.
