# Event logs

## Samples (in git)

`samples/` holds the small logs used by the tests and the demo:

| File | Source | Cases / events / activities |
|---|---|---|
| `repairExample.csv` | ProM tutorial log (Disco-style CSV export) | 1104 / 7733 (complete events) / 8 |
| `repairExample.xes` | ProM example logs (promtools.org) | same log, XES with start+complete events |
| `running-example.xes` | pm4py test data | 6 / 42 / 8 |

## Public logs for the experiments (not in git)

The larger logs come from 4TU.ResearchData. They are gitignored, so you need
to download them yourself. Put each one at the path below, because that is
where `experiments/config.toml` looks for it. Keep the original file name and
leave `.gz` files compressed; the XES importer reads them directly.

| Log | Expected path | Download (direct file) | DOI | Size |
|---|---|---|---|---|
| Sepsis Cases | `data/logs/sepsis/Sepsis Cases - Event Log.xes.gz` | [file](https://data.4tu.nl/file/33632f3c-5c48-40cf-8d8f-2db57f5a6ce7/643dccf2-985a-459e-835c-a82bce1c0339) | [10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460](https://doi.org/10.4121/uuid:915d2bfb-7e84-49ad-a286-dc35f063a460) | 0.2 MB |
| Road Traffic Fine Management | `data/logs/road_traffic/Road_Traffic_Fine_Management_Process.xes.gz` | [file](https://data.4tu.nl/file/806acd1a-2bf2-4e39-be21-69b8cad10909/b234b06c-4d4f-4055-9f14-6218e3906d82) | [10.4121/uuid:270fd440-1057-4fb9-89a9-b699b47990f5](https://doi.org/10.4121/uuid:270fd440-1057-4fb9-89a9-b699b47990f5) | 3.5 MB |
| BPI Challenge 2012 | `data/logs/bpi2012/BPI_Challenge_2012.xes.gz` | [file](https://data.4tu.nl/file/533f66a4-8911-4ac7-8612-1235d65d1f37/3276db7f-8bee-4f2b-88ee-92dbffb5a893) | [10.4121/uuid:3926db30-f712-4394-aebc-75976070e91f](https://doi.org/10.4121/uuid:3926db30-f712-4394-aebc-75976070e91f) | 3.3 MB |
| BPI Challenge 2017 | `data/logs/bpi2017/BPI Challenge 2017.xes.gz` | [file](https://data.4tu.nl/file/34c3f44b-3101-4ea9-8281-e38905c68b8d/f3aec4f7-d52c-4217-82f4-57d719a8298c) | [10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b](https://doi.org/10.4121/uuid:5f3067df-f10b-45da-b98b-86ae4c7a310b) | 30 MB |
| BPI Challenge 2019 | `data/logs/bpi2019/BPI_Challenge_2019.xes` | [file](https://data.4tu.nl/file/35ed7122-966a-484e-a0e1-749b64e3366d/864493d1-3a58-47f6-ad6f-27f95f995828) | [10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1](https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1) | 730 MB (uncompressed XES) |

For example:

```bash
mkdir -p data/logs/sepsis
curl -L -o "data/logs/sepsis/Sepsis Cases - Event Log.xes.gz" \
  https://data.4tu.nl/file/33632f3c-5c48-40cf-8d8f-2db57f5a6ce7/643dccf2-985a-459e-835c-a82bce1c0339
```

Notes:
* Every log is imported with the lifecycle filter `complete`, so BPI 2012 and
  BPI 2017 lose their `start`/`schedule`/... events (see `experiments/config.toml`).
* BPI 2019 needs about 3.6 GB of RAM and roughly 1.5 minutes, most of it spent
  parsing the XES. You can skip it with `run_all.py --only ...`.
* The logs are published under CC BY 4.0. Cite the DOIs above when you use them.
