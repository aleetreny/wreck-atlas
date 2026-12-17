# GlobalWrecks · Phase 1B data contract

Local root `data/processed/`. Schema `wreck-atlas/1b.1`. The static package contains 46,736 objects totalling 2,863,635,354 bytes. The SHA-256 of `manifest.json` is `c52db8d08d95a6655a082448e989def2d6fc582a59bd867822709df4cf7c8ecb`.

`SHA256SUMS` occupies 4,964,765 bytes and has SHA-256 `8d6bf93d3bd0dcc83eaeef3ac677a3bfc8173dfa4e51e59fa6fab37139d917dc`. It covers the manifest and every data object. From the repository root, verify it with `(cd data/processed && shasum -a 256 -c SHA256SUMS)`.

The manifest lists relative paths, byte counts and SHA-256 digests. It excludes the two root indexes to avoid circular dependencies. Each Parquet entry includes `rows`, Arrow-typed `fields` and column `statistics` with null counts and available numerical extrema. Missing values mean unknown. Nested arrays and binary values carry type descriptions. Invalidate dependent indexes whenever a hash changes. Keep queries within one version.

**Scope.** This historical catalogue draws on heterogeneous sources. Never use it for navigation, locating remains or assessing individual hazards. Local delivery grants no publication rights. All detector proposals and terrain-adjusted positions are excluded. Keep workspaces, review queues, vision weights and inference histories private.

## Public editions · 17 December 2026

The [interactive atlas](https://aleetreny.github.io/wreck-atlas/) uses a [selection of 187,231 records](../web/README.md#additional-sources-from-unified). The web package includes only the assets used by the chart. Positions for 76,370 mapped sites are checked against the catalogue and rounded to 0.001°. Links using `#w=gw_…` also resolve unlocated records. The [research files](https://doi.org/10.5281/zenodo.25254271) form a separate Core extract of 145,464 entities without individual positions or narratives. Neither public edition distributes the entire local tree.

## Choose a view

| View | Observations | Entities | Sites | Geocoded | Museum tier | Voyages | Survey windows |
|---|---:|---:|---:|---:|---:|---:|---:|
| `unified/` | 243,293 | 208,094 | 130,463 | 184,170 | 13,512 | 9,886 | 11,659 |
| `core/` | 159,839 | 145,464 | 98,801 | 122,324 | 11,140 | 5,830 | 10,765 |

- **Unified** combines records under different terms. `license_status` reports the most restrictive group status in this order, from `verified_open` through `enrichment_only`, `presumed_open_unlabeled`, `distinct_license_review` and `share_alike` to `nc_nd_restricted`. Presumed availability describes a public source without a verified label. It does not establish commercial permission. Read each original licence in `observations`.
- **Core** recalculates values using each group’s members with verified open licences. A mixed group may have fewer Core fields or a different anchor. Filtering `core_strict_open` within Unified selects only groups that qualify in full. Retain `source_url`, `license_raw`, `attribution` and `credits.json` in all variants. External assets have independent rights.
- `analysis/` uses Unified. Its `analysis/core/` directory contains lightweight spatial extracts from the same analysis. The GlobalWrecks Core database excludes this mixed analysis. `context_by_sa/` stores ShareAlike historical port and voyage context separately.

## Entities, dates and voyages

`observations.parquet` contains one row per source `rid` with its group’s `wreck_id`. `globalwrecks.parquet` contains one row per group. The `anchor` refers to the only `rid` with `is_anchor` true in that group and view. `wreck_id` is stable within a release. Use `rid` to reconcile releases. `globalwrecks.geo.parquet` contains geocoded rows as EPSG:4326 points ordered longitude, latitude in degrees. `h3_5` is hexadecimal text. Never convert identifiers to JavaScript numbers.

- `record_kind` distinguishes `wreck_site`, `documentary`, `historical_event`, `unlocated` and `hulk`. Use the first for site counts. For precise maps also require `has_exact_coords`. This describes the source category. `chart_polygon`, `polygon_centroid`, `approximate` and `named_location` are representative positions. NMHR documents can share a locality. `as_ingested_exact` preserves the status before polygon checks.
- `year_for_filter` excludes conflicts and years incompatible with intervals. Years BC are negative, with no year zero. `year_sunk` is the selected loss year. Observations retain the source year in `reported_year_sunk`. Never substitute `discovery_year` or LINZ `source_year` for a loss date. `depth_m` and `length_m` are metres. Check `tonnage_type` and `engine_hp_unit` before comparing values.
- `lineage` is a JSON string listing exceptions by field group. A missing entry points back to the anchor. Outside the bundles below, keys match field names. Observations hold JSON strings `evidence` and `crosscheck`. `model_fields` lists model contributions. `quote` identifies a literal passage. `confidence` is self-reported. `concise_summary_en` is machine-written and subject to review. Render prose as plain text.
- Join `routes` by `wreck_id` and link `origin_id` and `destination_id` to `ports.port_id`. Each pair contains distinct endpoints from one observation. Intermediate calls describe intentions. `route_review_reason` marks ambiguous pairs retained as names alone for review. If members support different port pairs, `has_route_conflict=true` and the entity loses both endpoints. Each view checks its own observations. `origin_km` and `destination_km` measure ellipsoidal distances to the recorded point. They cannot reconstruct a course. Unified includes 4,290 voyages at precise sites and 3,342 documentary voyages. Filter by kind and precision. Historical ports may represent towns or port complexes. Method scores are heuristic.
- `coverage` gives denominators and completeness by region, century, kind, tier and anchor source. Never sum across dimensions. `summary.json` gives totals per view. Views overlap, including voyages and survey windows.

| Lineage key | Fields taken together from one observation |
|---|---|
| `tonnage` | `tonnage`, `tonnage_type` |
| `loss_date` | `loss_date`, `year_sunk` |
| `year_min` | `year_min`, `year_max`, `period` |
| `discovery_year` | `discovery_year`, `sensor` |
| `origin_port` | `origin_port`, `destination_port`, `origin_id`, `destination_id`, `intermediate_ports`, `origin_method`, `destination_method`, `origin_confidence`, `destination_confidence` |
| `shipyard` | `shipyard`, `build_city` |
| `engine_hp` | `engine_hp`, `engine_hp_unit` |
| `cause_primary` | `cause_primary`, `cause_secondary`, `attacking_vessel` |
| `lives_lost` | `lives_lost`, `survivors`, `crew_count` |
| `cargo_category` | `cargo_category`, `cargo_detail`, `cargo` |
| `narrative` | `narrative`, `concise_summary_en`, `confidence`, `text_hash` |

## Tiers and map indexes

`richness_score` measures documentation on a scale capped at 100. Points come from name (12), year (9) or bounded interval (4), text (up to 16), cause (5), type (4), voyage (13), supported multibeam window (10), photograph (4), model (5), historical and technical fields (2 each up to 20) and multiple sources (2). Independent filters are `has_narrative` (80 characters), `has_mbes_vignette`, `mbes_supported`, `has_bathymetry`, `has_photo`, `has_3d_model`, `has_complete_route`, `has_exact_coords`, `core_strict_open` and `is_flagship_complete`.

Tier 1 requires a named, located site plus at least one of the following.

- A narrative of at least 180 characters, a date or period, and 38 points.
- Supported multibeam coverage with a date or additional content.
- A complete voyage with a date or narrative.
- At least 55 points.
- A complete record with name, year, voyage, length, flag, cause and casualties.

Tier 2 covers documented records, tier 3 basic records and tier 0 hulks.

`wrecks.pmtiles` contains Web Mercator vector tiles at extent 4096 and zooms 0–12. Rows beyond ±85.051129° or without geometry remain in Parquet. Zooms 0–5 show `clusters` at H3 resolutions 1, 1, 2, 3, 4 and 5 respectively. Zooms 4–12 also include `cemeteries`. Both layers contain `h3` and `n`. `clusters.parquet` counts precise sites only, reports distinct positions and applies an editorial threshold of ten distinct positions at r5. At zooms 6–12, `tier1`, `tier2` and `tier3` include `wreck_id` and `kind`. Never add counts across scales.

## Bathymetry, water column and media

`gallery.parquet` and `gallery.json` index one window per observation. `primary` marks the preferred window for each entity and `gallery_rid` references it. Resolve `cog`, `png`, `profile` and `mesh` under the shared `gallery/` root. Unified contains 11,659 sets, 9,377 distinct COGs and 8,104 entities. Multibeam accounts for 8,434 windows across 6,071 entities. At least half the pixels in a multibeam window were measured for 5,537 entities. Of these, 4,890 also have a precise position on the contributing observation. The centre belongs to the `rid` and can differ from the anchor. `source_kind` identifies the survey method. `partial_coverage` means less than 50% coverage. Measured relief around a catalogue position cannot establish that a hull is visible.

| Surface type | Windows |
|---|---:|
| `blended_mbes_lidar_voidfilled` | 810 |
| `multibeam` | 8,434 |
| `multibeam_lidar` | 2,378 |
| `topobathy_lidar` | 37 |

For multibeam-only analysis require `source_kind = 'multibeam'` and `partial_coverage = false`. This excludes both mixed products and LiDAR. To count sites, group by `wreck_id` after filtering for support. For precise centres also filter `has_exact_coords` on gallery rows before grouping.

Each COG stores float32 elevations in metres, NaN for NoData, a projected CRS and window spacing. For 2,399 BAG windows declaring an explicit WGS84 transformation, profile JSON retains the source `source_grid.wkt` and six `source_grid.affine` coefficients. In a, b, c, d, e, f order, the corner at column i and row j is (a·i + b·j + c, d·i + e·j + f). Add 0.5 to both indices for centres. The COG uses its own EPSG georeferencing. Only the origin of 25 windows was adjusted to preserve position during CRS conversion. Verification requires less than 1 mm difference in WGS84 for all pixel centres and corners. Apply no further correction when rendering. This tolerance describes the conversion alone. Survey accuracy and hull position remain separate questions.

Read `datum`, `reprojected` and `credit` per asset. Datum may be unknown and lakes may have positive elevations. The RGBA relief PNG uses transparency for gaps. Profile JSON includes `west_east` and `north_south` with `step_m`, `elevation_m` and `relative_m`. Missing values are null. Read `mesh` as `rows × cols` signed little-endian 16-bit integers, row by row from the north-west corner. Discard −32768 before decoding `offset_m + scale_m × code`. Read dimensions and scale from `profile.mesh`. Use `dx_m` and `dy_m` for centre spacing. Never treat gaps as zero.

`abyss/column` has 6,896 rows from 0 to 6,895 m, with light and depth zones. Idealised absolute pressure in Pa is 101325 + 1025 × 9.80665 × depth in metres. `ships.json` holds references and illustrative profiles. `abyss/models` lists CC BY 4.0 links with creator, publisher and method. In `media`, `verified` indicates checked link availability. `asset_terms_known` flags licence metadata. For NOAA join `media.asset_id` to `models.id`. `association` distinguishes a source link, official embed and identical title within the relevant NOAA geographical collection. Of 251 verified model associations in Unified, 17 include licence information. They include 17 distinct CC BY 4.0 URLs. Check all others individually before reuse. No third-party media files are redistributed. `satellites/` keeps documents separated by licence and Alaska references.

## The Invisible Ocean

Join `analysis/core/ocean_r2…r5.parquet` on `h3` to `h3_index` in the matching resolution of `analysis/ocean/ocean_h3_*_lgcp.parquet`. Resolutions 2 and 3 aggregate r4. Coastal r5 has partial coverage. Gaps represent missing data. `observed_count` counts selected hydrographic anchors. `observed_density` and `true_risk_lambda` are per 1,000 km² of water. The latter is a latent intensity conditional on model assumptions. `detect_prob` is a modelled detection probability from 0 to 1. `uncertainty` is the q95−q05 width of intensity. `blindspot_score` ranks the q05 estimate of the remaining latent count on a 0–100 percentile scale within each resolution. Dominant hazard and effort contributions retain sign on the log and logit scales.

The r2 site and r4 anchor tables split losses into antiquity through 500, sail through 1849, steam through 1913, the wars of 1914–1945 and the modern era through 2026. PPW flags documentary indications of potential pollution. At r4, era composition is calibrated to each era total with an undated remainder. PPW is calibrated separately and overlaps eras. Means are bounded by each cell’s hydrographic total. Intervals condition on estimated composition without propagating its error. Unsupported predictions are null. At r2 each era is normalised to its own site total. `scenarios.json` summarises raw diagnostics, optimisation and sensitivity. Evaluation totals never recalibrate test predictions. Select one resolution and population before grouping `causes.parquet`. Read `populations.json` for denominators. Out-of-sample results use `_oof`. Hindcasts have a separate domain. See the [spatial dictionary](../pipeline/ocean_v2/README.md).

## Query without an inference server

Paths below assume a single view directory. Register remote objects with [DuckDB-WASM](https://duckdb.org/docs/clients/wasm/data_ingestion) or open the local database read-only. The Unified database includes lightweight analysis tables. See the [test consumer](../pipeline/phase1b/consumer.cjs).

```sql
SELECT wreck_id, name, year_for_filter, richness_score, gallery_rid
FROM 'globalwrecks.parquet'
WHERE tier = 1 AND has_exact_coords AND mbes_supported
ORDER BY richness_score DESC, wreck_id LIMIT 50;

SELECT r.wreck_id, r.origin_km, r.destination_km, a.port_id, b.port_id
FROM 'routes.parquet' r
JOIN 'ports.parquet' a ON a.port_id = r.origin_id
JOIN 'ports.parquet' b ON b.port_id = r.destination_id
WHERE r.record_kind = 'wreck_site' AND r.has_exact_coords;
```

For static hosting of approved objects, reserve an immutable prefix per version in R2 with Pages as the consumer. Restrict CORS to approved origins for GET, HEAD and Range. Check for 206 responses, Content-Range, stable size and ETag. Serve PMTiles, GeoTIFF, DuckDB and Parquet byte-for-byte without HTTP recompression. Publish only approved objects and their credits. See [PMTiles storage](https://docs.protomaps.com/pmtiles/cloud-storage). The full local package remains private.

## Release inventory

| Path | Bytes | Parquet rows |
|---|---:|---:|
| `abyss/column.json` | 827,769 | — |
| `abyss/column.parquet` | 149,654 | 6,896 |
| `abyss/models.json` | 9,386 | — |
| `abyss/models.parquet` | 7,439 | 26 |
| `abyss/ships.json` | 8,652 | — |
| `analysis/core/observed_reference_r4.parquet` | 33,520,230 | 211,667 |
| `analysis/core/ocean_r2.parquet` | 236,937 | 4,684 |
| `analysis/core/ocean_r3.parquet` | 1,264,922 | 31,123 |
| `analysis/core/ocean_r4.parquet` | 8,011,110 | 211,667 |
| `analysis/core/ocean_r5.parquet` | 14,104,665 | 352,222 |
| `analysis/ocean/MANIFEST.json` | 32,133 | — |
| `analysis/ocean/causes.parquet` | 437,640 | 120,979 |
| `analysis/ocean/hindcast_2015.parquet` | 8,283,470 | 212,058 |
| `analysis/ocean/hindcast_2020.parquet` | 8,294,514 | 212,058 |
| `analysis/ocean/lgcp_coefficients.parquet` | 17,224 | 316 |
| `analysis/ocean/ocean_era_models_h3_r4.parquet` | 55,569,014 | 211,667 |
| `analysis/ocean/ocean_h3_r2_lgcp.parquet` | 800,060 | 4,684 |
| `analysis/ocean/ocean_h3_r3_lgcp.parquet` | 4,945,425 | 31,123 |
| `analysis/ocean/ocean_h3_r4_lgcp.parquet` | 42,040,132 | 211,667 |
| `analysis/ocean/ocean_h3_r5_coastal_lgcp.parquet` | 62,800,226 | 352,222 |
| `analysis/ocean/populations.json` | 22,948 | — |
| `analysis/ocean/scenarios.json` | 6,770 | — |
| `analysis/ocean/site_era_models_h3_r2.parquet` | 770,160 | 4,684 |
| `analysis/ocean/temporal.json` | 35,330 | — |
| `analysis/ocean/validation_summary.json` | 97,591 | — |
| `context_by_sa/ports.geo.parquet` | 32,617 | 479 |
| `context_by_sa/routes.geo.parquet` | 1,478,348 | 2,652 |
| `core/clusters.parquet` | 1,541,872 | 37,560 |
| `core/coverage.parquet` | 30,787 | 273 |
| `core/credits.json` | 34,812 | — |
| `core/gallery.json` | 15,785,479 | — |
| `core/gallery.parquet` | 2,477,070 | 10,765 |
| `core/globalwrecks.duckdb` | 162,017,280 | — |
| `core/globalwrecks.geo.parquet` | 16,739,706 | 122,324 |
| `core/globalwrecks.parquet` | 17,776,242 | 145,464 |
| `core/media.parquet` | 49,693 | 825 |
| `core/observations.parquet` | 19,970,384 | 159,839 |
| `core/ports.json` | 2,561,823 | — |
| `core/ports.parquet` | 443,430 | 13,765 |
| `core/routes.json` | 2,831,798 | — |
| `core/routes.parquet` | 272,983 | 5,830 |
| `core/summary.json` | 688 | — |
| `core/wrecks.pmtiles` | 28,443,384 | — |
| `satellites/alaska_events.parquet` | 80,792 | 6,368 |
| `satellites/documents_by3.parquet` | 6,671 | 1 |
| `satellites/documents_by4.parquet` | 69,227 | 643 |
| `satellites/documents_cc0.parquet` | 6,991 | 2 |
| `satellites/documents_ogl_ca.parquet` | 8,264 | 7 |
| `satellites/documents_pd_us.parquet` | 30,693 | 239 |
| `unified/clusters.parquet` | 1,598,714 | 38,824 |
| `unified/coverage.parquet` | 32,058 | 296 |
| `unified/credits.json` | 53,501 | — |
| `unified/gallery.json` | 17,182,059 | — |
| `unified/gallery.parquet` | 2,620,903 | 11,659 |
| `unified/globalwrecks.duckdb` | 340,799,488 | — |
| `unified/globalwrecks.geo.parquet` | 28,765,596 | 184,170 |
| `unified/globalwrecks.parquet` | 29,476,488 | 208,094 |
| `unified/media.parquet` | 126,116 | 1,993 |
| `unified/observations.parquet` | 35,774,977 | 243,293 |
| `unified/ports.json` | 2,561,823 | — |
| `unified/ports.parquet` | 443,430 | 13,765 |
| `unified/routes.json` | 4,881,963 | — |
| `unified/routes.parquet` | 425,736 | 9,886 |
| `unified/summary.json` | 758 | — |
| `unified/wrecks.pmtiles` | 37,654,891 | — |

| Series | Files | Total bytes | Bytes per object |
|---|---:|---:|---:|
| .i16 | 11,659 | 625,846,826 | 10,658–665,858 |
| .json | 11,659 | 56,619,961 | 1,691–15,385 |
| .png | 11,659 | 357,724,395 | 236–465,225 |
| .tif | 11,659 | 765,854,840 | 1,063–802,934 |
| spatial weights | 33 | 28,864,235 | 448–2,015,803 |

Every member of each series is listed in the manifest with its path, size and checksum. The manifest itself occupies 6,377,396 bytes.
