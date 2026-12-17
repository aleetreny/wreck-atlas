# GlobalWrecks Core 1.0.0 · Deposit verification

**Published on 17 December 2026** with the author’s explicit approval. The [version DOI](https://doi.org/10.5281/zenodo.25254271) identifies the 15 December 2026 snapshot, the date in the bibliographic record. The [concept DOI](https://doi.org/10.5281/zenodo.25254270) covers the series. CC BY 4.0 applies to the original compilation. Individual credits and source terms remain in force. Human model review is pending. The Phase 1B release was unchanged.

## Scope

The [export recipe](../../pipeline/deposit/README.md) reads the Core catalogue after verifying the 1B manifest hash and uses two official inventories to check selection. The mixed spatial analysis directory is excluded. All 159,839 observations have attribution, a rights reference and a source URL. Groups inherit linkage decisions from the broader catalogue. Only observations with verified open terms contribute attributes.

The coverage grid aggregates to H3 resolution 2 with no site-to-cell mapping. Requiring ten distinct positions retains 73,611 of the 76,121 sites classified as precise. The aggregate map excludes 2,510. Indexes retain public identifiers that link back to original records. Omitting coordinates cannot guarantee anonymity when records are joined to the source inventory.

The 4,527 relief associations comprise 1,865 BAG, 1,765 INFOMAR, 881 BlueTopo and 16 NCEI. There are 4,394 distinct profile pairs with 1,323,086 sample rows including gaps. Heights are centred on the median of each axis. The deposit excludes georeferenced rasters, archival text, third-party imagery and prospecting results.

## Checks

- Two builds produced five byte-identical files. All three archives passed CRC and SHA-256 checks and were extracted into an empty directory.
- The six CSV and Parquet tables matched in both directions, including row multiplicity. Checks covered keys, anchors, ports, credits and field contributors. Five DuckDB examples ran successfully. The dictionary was checked and twelve comparisons reproduced in standard Python.
- GeoJSON and GeoParquet geometries matched for 595 cells. Tests covered the antimeridian, sample order, missing values and key correspondence. Seven unit tests passed.
- Ellipsoidal exclusion checks passed. A local scan of extracted material, the five deliverables, the editorial selection and Git found no restricted matches. The local deposit directory holds the inventory and test evidence.
- Upload used the local Zenodo tool. After transient HTTP 500 responses the existing contents were checked before continuing. The five objects were verified by size, server MD5 and SHA-256 on remote readback. The draft initially reported `unsubmitted`, `submitted=false` and `doi=null`. Its private receipt remains outside Git.
- On 17 December a second download of all five files matched the SHA-256 values below. Checks covered all 37 files in the CSV archive and all seven module tests. Publishing the reviewed draft returned `done` and `submitted=true`. The version DOI resolved to the [public record](https://zenodo.org/records/25254271) with five open-access files.

## Checksums · 26,935,308 bytes

| File | Bytes | SHA-256 |
|---|---:|---|
| `GlobalWrecks-CSV-1.0.0.zip` | 9336303 | `b5714dea83cc7adfa52e3b5d831752bdc038534e0cfadc888feece9c38ae15d8` |
| `GlobalWrecks-Parquet-1.0.0.zip` | 8117805 | `d62c1f3d04446e0a78e6352e6fd028312487db0ecd88c0bc8c34d23e71aa5454` |
| `GlobalWrecks-Relief-1.0.0.zip` | 9477775 | `3cd1876965a4bd16ae2e3cf5377ed4f3ee5c5d0d6124fbf8c484565a5558938f` |
| `SHA256SUMS.txt` | 366 | `9baab372d56657ce7b4e4f6adfe4d1d44ed78a2ba273e3e3a2be93c932efdb82` |
| `START_HERE.md` | 3059 | `4c19348380c49287e19219283da2c8c2f902294db82ee69532384a24a3dee217` |

The [editorial selection](../../docs/SALIDAS_Y_EXPLORACION.md) and 164 additional sensitivity rows remain separate. Reproduce them with `python -m pipeline.editorial_cases` after building the local 1.0.0 snapshot. They were excluded from the deposit.
