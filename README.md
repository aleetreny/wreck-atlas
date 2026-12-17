# WreckAtlas · Shipwrecks of the World

[**Explore the chart**](https://aleetreny.github.io/wreck-atlas/) · [**Download GlobalWrecks Core**](https://doi.org/10.5281/zenodo.25254271) · [**Cite the atlas or dataset**](https://aleetreny.github.io/wreck-atlas/#cite)

WreckAtlas brings together **187,231 shipwreck records from 44 sources**. Follow a ship’s last voyage, read the accounts of its loss and explore the shape of the seabed where it came to rest.

[![The world chart showing recorded shipwrecks, the engraved coastline, the legend and the compass rose](web/assets/chart.jpg)](https://aleetreny.github.io/wreck-atlas/)

## Where to begin

Open the [Titanic](https://aleetreny.github.io/wreck-atlas/#w=gw_ce321f997ea6ccf3966d) and follow the line from Southampton towards New York. The line changes at the wreck. The dots beyond it mark the journey the ship never finished. The chart connects documented places. The ship’s actual course may have differed.

Try searching for **Southampton** to see which other ships left the same port. For a different kind of record, read the MaSS account of the [Gier](https://aleetreny.github.io/wreck-atlas/#w=gw_f25cc5b62261b9f0824d), lost in 1799. A ship can have a history even when its precise resting place is unknown.

| In the interactive atlas | Coverage |
|---|---:|
| Wrecks with a precise catalogue position, shown to 0.001° | 76,370 |
| Additional records available through search | 110,861 |
| Records with an account or survey note | 91,485 |
| Voyages with both departure and destination ports | 9,870 |
| Seabed survey windows | 11,324 across 7,880 records |

[How the chart works](web/README.md) · [Coverage and selection](web/README.md#coverage) · [Sources and terms](web/README.md#additional-sources-from-unified)

## Work with the data

[GlobalWrecks Core 1.0.0 on Zenodo](https://zenodo.org/records/25254271) is the research edition. It groups **159,839 observations from 35 sources into 145,464 records**. Its scope is narrower than the chart’s because it draws on sources with verified open terms.

Choose **CSV** for a spreadsheet or **Parquet** for analysis in code. Both downloads contain the same six tables. The optional **Relief** archive adds seabed profiles linked to 4,527 sites. The deposit omits individual wreck coordinates, archival narratives and detector proposals.

[Data guide](pipeline/deposit/GUIDE.md) · [Classroom exercise](pipeline/deposit/CLASSROOM.md) · [Rights and attribution](pipeline/deposit/RIGHTS.md)

## How to cite

**For the interactive chart**

> Treny Ortega, A. (2026). *WreckAtlas — Shipwrecks of the World* (v1.0.0) [Interactive atlas]. https://aleetreny.github.io/wreck-atlas/

[Download BibTeX](https://aleetreny.github.io/wreck-atlas/cite/atlas.bib) · [Download RIS](https://aleetreny.github.io/wreck-atlas/cite/atlas.ris) · [CITATION.cff](CITATION.cff)

**For analyses of the Zenodo files**

> Treny Ortega, A. (2026). *GlobalWrecks Core — Historical shipwreck records, intended voyages and seafloor profiles* (v1.0.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.25254271

[Download BibTeX](https://aleetreny.github.io/wreck-atlas/cite/core.bib) · [Download RIS](https://aleetreny.github.io/wreck-atlas/cite/core.ris) · [Author’s ORCID](https://orcid.org/0009-0006-5270-0481)

Each record has a permanent link and its own citation. When quoting an account or using a measurement, retain the original provider’s credit and terms. CC BY 4.0 covers the original compilation in the deposit. Additional sources in the atlas have their own terms, some declared but unverified and some unspecified.

## Reading the evidence

A dense cluster of dots can reflect a busy shipping lane, a well-surveyed coast or a particularly thorough archive. *Wrecks per area* counts documented losses. *Undiscovered* gives a regional estimate that depends on assumptions about detection. A feature on the seabed requires further evidence before it can be identified as a hull. Independent human validation of the models is pending.

**Do not use the chart for navigation or to assess the risk of a voyage.** Potential new discoveries are excluded from public releases. See the [heritage protection protocol](docs/PROTOCOLO_ETICO_Y_LEGAL.md).

## Repository guide

| Task | Starting points |
|---|---|
| Run or rebuild the atlas | [Web guide](web/README.md) · [Data manifest](web/pages-data.json) · [Manual deployment](.github/workflows/pages.yml) |
| Reproduce the deposit | [Export recipe](pipeline/deposit/README.md) · [Deposit checks](research/audits/DEPOSIT_CORE_1_0_0.md) |
| Read the local data | [Data contract](docs/FRONTEND_DATA_CONTRACT.md) · [Environment and verification](pipeline/phase1b/README.md) |
| Evaluate the models | [Backend audit](research/audits/FINAL_COMPLETENESS_AUDIT.md) · [Human review protocol](research/review_1b/README.md) |
| Continue development | [Project instructions](AGENTS.md) · [Scientific specification](docs/GOAL_SPEC_V2.md) |

The public site uses selected files from this private repository and data archives pinned by SHA-256. Raw inputs, model weights and review queues stay out of both Git and Pages. Original project briefs and research logs retain their working language.

<details>
<summary>Local data inventory and checksums · Phase 1B, 15 December 2026</summary>

| View | Observations | Entities | Sites | Museum tier | Voyages | Survey windows |
|---|---:|---:|---:|---:|---:|---:|
| Unified | 243,293 | 208,094 | 130,463 | 13,512 | 9,886 | 11,659 |
| Core | 159,839 | 145,464 | 98,801 | 11,140 | 5,830 | 10,765 |

The two local views overlap. Core rebuilds the groups using observations with verified open licences. Some Unified groups contain contributions under several licences. The shared gallery covers 8,104 entities, with 8,434 windows drawn exclusively from multibeam surveys.

The `data/processed/` package contains 46,736 files totalling 2,863,635,354 bytes, including both root indexes.

| Index | SHA-256 |
|---|---|
| `manifest.json` | `c52db8d08d95a6655a082448e989def2d6fc582a59bd867822709df4cf7c8ecb` |
| `SHA256SUMS` | `8d6bf93d3bd0dcc83eaeef3ac677a3bfc8173dfa4e51e59fa6fab37139d917dc` |

See the [data contract](docs/FRONTEND_DATA_CONTRACT.md), [audit](research/audits/FINAL_COMPLETENESS_AUDIT.md) and [verification commands](pipeline/phase1b/README.md). Git stores code and aggregate evidence. The data, weights and annotation packs remain local. Backend readiness grants no permission to publish the full mixed catalogue or run automated prospecting.

</details>
