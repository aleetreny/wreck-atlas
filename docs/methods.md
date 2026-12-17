# How WreckAtlas reads the archive

The [chart](https://aleetreny.github.io/wreck-atlas/) and [GlobalWrecks Core](https://doi.org/10.5281/zenodo.25254271) answer different questions. The chart helps readers explore ships, voyages and places. Core gives researchers a fixed, citable set of records with source-level attribution. The evaluations below concern the wider research programme. They use different samples for each question.

## From reports to ships

A hydrographic office, a museum and an archaeological inventory can all describe the same vessel. Core keeps 159,839 observations and groups them into 145,464 entities. Documents and unlocated losses count as entities too. Joining the observations back onto a ship can multiply the number of rows.

The matching process compares names, dates, distances and catalogue references using Splink and the Fellegi–Sunter approach. It applies constraints to the proposed groups. Qwen3-30B reviewed 15,525 ambiguous pairs and could abstain. The combined procedure was checked against cross-references in three archives.

| Documentary comparison | Correct links | Extra links | Missed links | F1 |
|---|---:|---:|---:|---:|
| Ireland | 1,207 | 1 | 85 | 0.9656 |
| Northern Ireland | 168 | 1 | 16 | 0.9518 |
| Wales | 284 | 2 | 62 | 0.8987 |

The pooled F1 is 0.9521. Wales had lower recall. The available cross-references favour documented losses, so these figures do not establish worldwide accuracy. Independent human review remains outstanding.

Structured fields, text rules and a language model help recover ports, years, causes and vessel particulars. Consult the original account when a field matters. Machine summaries can contain errors. A charted voyage connects the reported ports and wreck position. An ambiguous port can remain a name without a point on the chart.

## Reading the sea

| Layer | What it measures | What to look for |
|---|---|---|
| Depth | GEBCO 2026, resampled to about 2.4 km at the equator | A local sounding and a grid average may differ. |
| Surveyed | The source type of the bathymetric grid | Direct measurements, uncertain provenance and estimated depths have different marks. |
| Wrecks per area | Visible records per 1,000 km², smoothed at the scale shown | The picture changes with the filters and the coverage of inventories. |
| Undiscovered | A regional scenario for losses still missing from catalogues | The map smooths 31,123 regional cells over 70 km. Boundaries between regional models can remain visible. |

An empty cell can reflect little traffic, a lack of surveys or gaps in surviving records. The statistical model expresses the expected recorded intensity as the product of an underlying intensity and the chance of detection. The two quantities cannot be separated from counts alone. Results depend on assumptions about exposure, survey effort and preservation.

### How well can a model identify cells with recorded wrecks?

The evaluation used 64,014 eligible hydrographic records on an ocean grid of 211,667 H3 cells at resolution 4. Five spatial folds held out entire blocks. The smallest distance between training and test reference positions was 126.8 km. The models used combinations of traffic, weather, seabed and survey variables.

| Held-out model | ROC AUC | Average precision | Brier score |
|---|---:|---:|---:|
| XGBoost, environment | 0.9588 | 0.6355 | 0.02561 |
| XGBoost, environment and survey effort | 0.9605 | 0.6512 | 0.02489 |
| Bayesian count model with calibration | 0.9549 | 0.6244 | 0.02568 |
| Thinned log-Gaussian Cox process | 0.9511 | 0.6131 | 0.02714 |

Higher values favour the first two metrics. Lower Brier scores indicate smaller probability errors. XGBoost with survey effort performed best on these measures of recorded presence. The point process provides the scenario shown on the chart.

**Can it predict new discoveries?** The strict test required an older, independently dated loss and subsequent detection in newly surveyed areas of the IHO Data Centre for Digital Bathymetry. No eligible cases remained at either the 2015 or 2020 cut-off. The predictive question remains open. None of the layers establishes the danger of a voyage.

## Interpreting the seabed

The viewer displays 11,324 local survey windows linked to 7,880 records. A ring marks a catalogue position or the centre of a survey window. A ridge there may be a hull, natural relief or a survey artefact. Gaps in a section indicate missing measurements. The [Relief edition](../pipeline/deposit/GUIDE.md#relief-companion) uses a stricter selection of multibeam sections.

### BathyWreck-Bench and SeafloorSSL

A separate experiment pretrained a model on 498,623 seabed patches of 64 × 64 cells at 4 m spacing. Supervised training used 64,142 labelled crops. In each evaluation a region was held out and models were scored on continuous seabed. Across five regions, the test covered 6,005.16 km² and 1,242 grouped reference positions.

The comparison below uses a 75 m matching radius and a budget of 100 apparent false alarms per 1,000 km². An unmatched detection counts against the budget even if the archive is incomplete.

| Method | References recovered | Recall |
|---|---:|---:|
| Neural model, random initialisation | 117 | 9.42% |
| Neural model, self-supervised pretraining | 129 | 10.39% |
| Terrain profiles | 237 | 19.08% |
| Combined model | 249 | 20.05% |

Nine of the twelve extra matches over the terrain profiles came from the Pacific. In a separate evaluation of 461.16 km² of selected multibeam windows in Britain, Ireland and Australia, the combined model recovered 25 of 118 references. Those windows favour areas near charted sites. The evidence does not justify autonomous prospecting.

The public atlas displays documented wrecks. It omits detector proposals. No automated match constitutes a discovery.

[Source selection](../web/README.md#additional-sources-from-unified) · [Reproducible archive comparison](../research/README.md) · [Credits](../RIGHTS.md) · [Citations](../README.md#how-to-cite)
