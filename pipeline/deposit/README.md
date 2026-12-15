# GlobalWrecks Core export · 1.0.0

This module only builds and checks local archives. No step sends a request, modifies the installed product, creates a record or authorizes publication. The three archives describe one release. Never append identical CSV and Parquet populations.

From the project root at the input revision in SNAPSHOT.json, use the supplied rebuild directory as pipeline/deposit if needed. The pinned local upstream files must already exist. For the export use Python 3.12, DuckDB 2.0.1, PyArrow 26.0.1, Shapely 2.2.0 and h3 4.5.1. Validation in the protected workspace additionally uses the parent pipeline's privacy checks and dependencies.

```sh
python -m unittest pipeline.deposit.test_deposit
python -m pipeline.deposit.build --target data/deposits/recheck
python -m pipeline.deposit.verify data/deposits/recheck
```

Use a fresh directory for every build. The original product manifest hash is pinned in build.py. Raw national inventory hashes are checked separately. The output directory named upload contains only the five review files. SHA256SUMS.txt covers all upload payloads excluding itself. The local report stays outside upload. Review any new source terms, identifier changes, counts, suppressed fields and metadata before a new version.

For readers with just the CSV download the two commands below work in the extracted CSV root from any computer with Python 3.9 or later. They use no upstream data or external modules.

```sh
python verify_csv.py
python study.py
```

The CSV verification checks member hashes, source and anchor membership, route pairs, references, counts and field lineage. The study recomputes the Core counts. The separate original-export check uses only year and location status, aggregated before any Core exclusions. WIID uses nonzero recorded coordinates. AUCHD uses LOCATED, INSPCTED, SURVEYED or EXCVATED. Other AUCHD positions can be administrative placeholders. The original-export comparison requires the two frozen upstream files. No third-party text is copied into the deposit.
