# WreckAtlas · Shipwrecks of the World

[**Explore the chart**](https://aleetreny.github.io/wreck-atlas/) · [**Download GlobalWrecks Core**](https://doi.org/10.5281/zenodo.25254271) · [**Methods and results**](docs/methods.md) · [**Cite this work**](#how-to-cite)

WreckAtlas, by [Alejandro Treny Ortega](https://orcid.org/0009-0006-5270-0481), brings together **187,231 shipwreck records from 44 sources**. Follow a ship’s last voyage, read the accounts of its loss and explore the seabed around its recorded position.

[![World chart of shipwrecks with an engraved coastline, legend and compass rose](web/assets/chart.jpg)](https://aleetreny.github.io/wreck-atlas/)

## A voyage cut short

Open [RMS Titanic](https://aleetreny.github.io/wreck-atlas/#w=gw_ce321f997ea6ccf3966d) and follow the line from Southampton towards New York. At the wreck, the ink changes. The dots trace the journey the ship never finished. The line connects documented places. The actual course may have differed.

[![Titanic’s intended voyage from Southampton to New York, interrupted in the North Atlantic](docs/titanic.png)](https://aleetreny.github.io/wreck-atlas/#w=gw_ce321f997ea6ccf3966d)

Search for **Southampton** to find other ships that left the same port. Or look up the [Gier](https://aleetreny.github.io/wreck-atlas/#w=gw_f25cc5b62261b9f0824d), lost in 1799. Its history survives in the archive even though its precise resting place is unknown.

## Below the surface

In the [Tayleur’s record](https://aleetreny.github.io/wreck-atlas/#w=gw_599f571e6c9bc6d1cb3e), scroll to **The seabed up close**. Turn the relief, switch to real heights and change the direction of the profile. The red ring marks the catalogue position. The survey shows the shape of the seabed around it.

[![Measured seabed around the Tayleur, with a red line marking the cross-section](docs/tayleur.png)](https://aleetreny.github.io/wreck-atlas/#w=gw_599f571e6c9bc6d1cb3e)

*Voyage from UK Hydrographic Office records. Relief adapted from INFOMAR, Geological Survey Ireland and Marine Institute. [Credits and terms](RIGHTS.md).*

## What the atlas covers

| Evidence | Records |
|---|---:|
| Wrecks shown on the chart, rounded to 0.001° | 76,370 |
| Additional records available through search | 110,861 |
| Records with an account or survey note | 91,485 |
| Voyages with both ports identified | 9,870 |
| Seabed survey windows | 11,324 across 7,880 records |

The chart reflects where ships were lost, where people looked and which inventories survive. A blank stretch of sea can tell us as much about the archive as about shipping. [Read the evidence behind the four map layers](docs/methods.md#reading-the-sea).

## Work with the data

[GlobalWrecks Core 1.0.0 on Zenodo](https://zenodo.org/records/25254271) groups **159,839 observations from 35 sources into 145,464 records**. This research edition draws on sources with verified open terms. The interactive atlas includes additional sources with individual conditions.

Choose **CSV** for a spreadsheet or **Parquet** for analysis in code. Both downloads contain the same six tables. The optional **Relief** archive adds profiles linked to 4,527 sites. The deposit omits individual wreck coordinates, archival narratives and detector proposals.

[CSV](https://zenodo.org/records/25254271/files/GlobalWrecks-CSV-1.0.0.zip?download=1) · [Parquet](https://zenodo.org/records/25254271/files/GlobalWrecks-Parquet-1.0.0.zip?download=1) · [Relief](https://zenodo.org/records/25254271/files/GlobalWrecks-Relief-1.0.0.zip?download=1) · [Dictionary](pipeline/deposit/dictionary.csv) · [Check the files](pipeline/README.md)

**Which half-century saw more recorded losses in Ireland?** The answer reverses when you require a position on the map. [Repeat the comparison](research/README.md) using the CSV download.

## Open the chart locally

[Download the viewer](https://github.com/aleetreny/wreck-atlas/archive/refs/tags/v1.0.0.zip), unzip it and open [`web/index.html`](web/index.html) in a modern browser. No build or account is required. **Keep an internet connection** for the chart data. The browser verifies each file against the checksums for this edition.

[Viewer guide and tests](web/README.md) · [Research methods and evaluation](docs/methods.md) · [Rights and attribution](RIGHTS.md)

## How to cite

**For the interactive chart**

> Treny Ortega, A. (2026). *WreckAtlas — Shipwrecks of the World* (v1.0.0) [Interactive atlas]. https://aleetreny.github.io/wreck-atlas/

[Download BibTeX](https://aleetreny.github.io/wreck-atlas/cite/atlas.bib) · [Download RIS](https://aleetreny.github.io/wreck-atlas/cite/atlas.ris) · [CITATION.cff](CITATION.cff)

**For the software**

> Treny Ortega, A. (2026). *WreckAtlas viewer* (v1.0.0) [Computer software]. GitHub. [Source at this version](https://github.com/aleetreny/wreck-atlas/tree/v1.0.0).

**For analyses of the Zenodo files**

> Treny Ortega, A. (2026). *GlobalWrecks Core — Historical shipwreck records, intended voyages and seafloor profiles* (v1.0.0) [Data set]. Zenodo. https://doi.org/10.5281/zenodo.25254271

[Download BibTeX](https://aleetreny.github.io/wreck-atlas/cite/core.bib) · [Download RIS](https://aleetreny.github.io/wreck-atlas/cite/core.ris) · [Dataset CFF](pipeline/deposit/CITATION.cff) · [All versions](https://doi.org/10.5281/zenodo.25254270)

For an individual vessel, use **Copy citation** in its record and keep the original provider credits.

---

WreckAtlas is a historical atlas. Do not use it for navigation, diving or salvage. Treat wrecks as cultural heritage and possible memorials. Please keep sensitive locations out of public reports.
