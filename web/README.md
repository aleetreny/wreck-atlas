# WreckAtlas · Shipwrecks of the World

[**Open the chart**](https://aleetreny.github.io/wreck-atlas/) · [Cite the atlas](https://aleetreny.github.io/wreck-atlas/#cite) · [Download GlobalWrecks Core](https://doi.org/10.5281/zenodo.25254271)

The chart shows **76,370 wrecks** with precise catalogue positions. Of these, 24,528 have names and 51,842 do not. Search reaches the full **187,231 records**, including 110,861 without a precise site. These open as documents. The map never assigns them an approximate location.

The atlas combines all 145,464 GlobalWrecks Core records with 41,767 from [eight additional sources](#additional-sources-from-unified). The [data contract](../docs/FRONTEND_DATA_CONTRACT.md) describes the two local views behind this selection.

## A first visit

1. Type **Titanic** and press Enter. The record places the loss in time, tells the story of the ship and shows its intended voyage from Southampton to New York. Scroll down to see the water column to 3,790 m, nearby wrecks and the ship’s length to scale.
2. Choose **Show it on the chart** to see the voyage on the main chart. The line changes to dots at the wreck.
3. Search for **Southampton** and choose the port. Compare ships leaving it with those heading there.
4. Drag the two red pointers under **Years of loss**. Both the count and the chart change as you drag.
5. Choose **Wrecks per area** under **Beneath the water** and click the sea for a reading of that area.

A record keeps its story, voyage, setting, survey views, vessel details and sources together. Only sections with evidence appear. There are no numbered highlights or separate story screens.

## Public edition 1.0.0

The chart footer and help page link to citations for the atlas and dataset. Each offers a copy button, BibTeX and RIS. Every record, including a document without a map position, has a permanent link using `#w=<id>` and a citation of its own. Retain authorship, credits and original terms when reusing an account.

The DOI identifies the 145,464 entities in the research edition. CC BY 4.0 covers the original compilation in that deposit. The expanded web edition has its own source notices. Among its records, 36,464 include a declared licence awaiting verification and 1,532 rely on presumed availability.

The [first Pages deployment](https://github.com/aleetreny/wreck-atlas/actions/runs/50101426495) used commit `e9589a3` and the [private data release](https://github.com/aleetreny/wreck-atlas/releases/tag/chart-2026-12-17). The deployed site contained 4,020 files totalling 878,292,472 bytes. It loads tiles, records and meshes on demand.

### Restore the published edition

From the private repository root, use an authenticated GitHub CLI and Python 3.11 or later. Start with an unused `web/dist` path. This route works without the research database. The assembler checks the seven archive hashes in [pages-data.json](pages-data.json), required indexes and the list of permitted files.

```sh
gh release download chart-2026-12-17 --pattern 'chart-*.zip' --dir _local/pages/20261217
python3 web/tools/pages.py _local/pages/20261217
open web/dist/index.html
```

The [manual Pages workflow](../.github/workflows/pages.yml) follows the same steps on `main`. Run `gh workflow run pages.yml --ref main` to deploy. Code changes can reuse the pinned archives. To roll back, restore the interface and manifest from the same revision and deploy again.

For a **new data edition**, [build and validate the selection](#build-the-data) first. Run `python3 web/tools/pages.py _local/pages/DATE --pack chart-YYYY-MM-DD` with the release date in both places. Create a private release under that tag with the resulting ZIP files. Commit the reviewed manifest with the interface. Keep the archives and generated trees out of Git. Pages includes the meshes and profiles used by records. Diagnostic thumbnails and working files stay local.

### Open a local build

With `web/data/` populated, double-click [index.html](index.html) or run `open web/index.html` on macOS. The browser needs WebGL 2 and `DecompressionStream`. Fonts are embedded.

The initial view loads the chart first. The archive, seabed and accounts stay on disk until requested. Third-party links to sources, images and models open only at the reader’s request. The generated `web/data/` directory takes roughly 1 GiB and is ignored by Git. A fresh clone needs either the published edition restored to `web/dist/` or a local data build. A missing-data message appears if the page cannot find its files.

## Reading the chart

### Chart and controls

An ink dot grows with zoom. Pale dots mark unnamed wrecks. From zoom 5.5, named vessels with room to spare acquire silhouettes, starting with the best documented records. The threshold for each vessel is calculated once. Panning preserves the placement of symbols. Hover for a red ring, a name and a year. The 25 early selections in `tools/featured_world.json` now contribute excerpts and credits to ordinary records without display priority.

GEBCO 2026 supplies the coast, waterlines and stippling. Sea labels from Natural Earth sit entirely over water. GeoNames supplies coastal towns with populations above 25,000.

- Drag to pan. Zoom with the wheel, a pinch, a double-click or double-tap, the + and − buttons or their keyboard equivalents. Arrow keys pan. The reset control and **0** restore the world view.
- Tap or click a vessel to read its record. Close with ×, Escape or a tap on the water. With a sea layer selected, a second tap reads the sea.
- The system’s reduced-motion setting disables animation and inertial panning.
- On desktop the search and title sit at the upper left, the legend below and the record on the right. Below 760 px the title fits on one line. The initial hint disappears after the first record opens. **Legend** and **How to read** open from the bottom controls. Drag the sheet by its handle.

### Search and lists

Search ignores case and accents and responds while typing. It finds ships, catalogue identifiers, ports, named waters and words in archival texts. Choose **Show all** after the first seven name suggestions to see the full list. An identifier works even if the record lacks a name, location and story. Opening a result marked **not on map** leaves the chart in place.

Ports use gazetteer identifiers, so Sydney in Australia and Sydney in Canada remain distinct. **Find … in the stories** searches accounts and short technical notes in their original language, including French, Dutch, Norwegian, Swedish and Finnish.

Lists open from search. The opening sentence distinguishes mapped records from documents. The chart fits and filters to the mapped members while the list is open. Choose **Oldest first** or **Most details first**. For ports, choose **All**, **Leaving here** or **Heading here**. Returning from a record restores the last entry read.

### A ship’s record

1. **Name and date.** The heading gives the loss date at the precision the source supports, then vessel type, flag and tonnage. It can show a year, a span such as 150 BC to AD 400, a period such as the First World War, or an unknown date. Historic England gives 21,006 losses by period. A broad period such as 1540–1901 never becomes a single year. An explicit year in a MaSS title such as *Gier (+1799)* is retained.
2. **In time.** Five-year bars cover dated losses on the chart. A red mark locates this wreck and the strip includes the build year when known.
3. **The account.** Choose **Read the whole record** to expand the source text. Up to three further accounts appear with separate credits. A passage contained in another is shown once. A longer version may replace the shorter one. Original wording is preserved. Machine-written English summaries appear first where available and carry a warning about errors. MaSS headings appear in small capitals and references fold away. Each account gives its source, record number, licence status and, for MaSS, author. The credit distinguishes unverified declarations, missing terms and ShareAlike material.
4. **The last voyage.** A small chart shows the coast, port symbols, a dashed line to the wreck, a red ring there and dots towards the intended destination. **Show it on the chart** draws the voyage on the main chart. The lines are schematic. Planned calls do not prove that a vessel reached them.
5. **Where it lies.** The position and sea are followed by up to four figures.
   - A cube-root water column down to 6,000 m places the ship alongside reference depths of 40 m, 200 m and roughly 3,800 m for the Titanic. The caption uses recorded depth where available, otherwise the GEBCO pixel, and describes relative pressure.
   - A stippled bar separates direct surveying, compiled data of unknown origin and estimates.
   - A compass plot shows mapped wrecks within 10 km. The three nearest named neighbours link to records with distance and year. The text identifies unusually dense areas.
   - Paired bars compare recorded wrecks with a regional estimate of those still undiscovered. An interval expresses uncertainty. The nearest model cell describes the surrounding region.
6. **The seabed up close.** Drag sideways to rotate the survey, switch between plan and oblique views and compare true and exaggerated heights. A red ring marks the recorded position or, for a document, the window centre. Fourteen windows support only scattered points. A west–east or north–south profile crosses the mark. The caption gives instrument, extent, resolution and vertical reference. A seabed shape alone cannot establish the presence of a hull. Use **previous** and **next** to move between surveys.
7. **The vessel.** Available details include the source name, type, construction, dimensions, flag, loss, casualties, survivors, crew and cargo. Known lengths appear on a 0–300 m ruler.
8. **Sources.** Each entry gives terms, notes and a catalogue number.

Documents without precise positions open with an explanation and omit **Where it lies**.

### Beneath the water

Choose one engraving at a time. Select it again to clear it. Each has its own key and a short caption. The underlying grid stays hidden.

| Engraving | Reading | Representation |
|---|---|---|
| **Depth** | GEBCO 2026 at 15 arcseconds, resampled to about 2.4 km at the equator | Tints at 20, 50, 100, 200 and 500 m, then every 1,000 m. The 200 m contour is heavier. **Depth of the wreck** filters the 30,157 recorded depths using a histogram. |
| **Surveyed** (formerly *Soundings*) | Measurement evidence from the GEBCO Type Identifier grid | Dark stippling for echo sounding and multibeam, pale for compiled grids of unspecified origin, blank for interpolation or gravity estimates. |
| **Wrecks per area** | Visible wrecks per 1,000 km², smoothed at the distance in the key | Five hatching classes start at 0.1. Lines thicken and cross from 100, with contours at powers of ten. The layer follows vessel filters, years and the open list. |
| **Undiscovered** (formerly *Uncharted*) | Unified’s regional scenario for unrecorded wrecks per 1,000 km² | Indigo dots grow at 0.1, 0.2, 0.5, 1 and 5 or more. About 63% of the area falls below 0.2. A 70 km Gaussian kernel smooths H3 resolution 3 cells. The coast clips the result. |

With an engraving active, tap the water for **This spot in the sea**. The same figures show water depth with a red cross, seabed measurement, nearby wrecks and the regional estimate. **Back to the spot** returns from a neighbour’s record. None of these layers measures danger.

### Legend and help

**Kinds of vessel** has eight entries in two columns. *Unknown* combines named wrecks of unknown type, shown as a question mark at close range, and unnamed wrecks, which remain dots. Click to toggle a group. Double-click with a mouse to isolate it.

**Years of loss** has a histogram and two red pointers. The count, shading and map update during a drag. The left endpoint includes dates before 1500. The full span includes 57,875 records without a loss year. Narrowing it removes those records. Use the arrow keys, Page Up, Page Down, Home and End, or double-click to reset. The legend scrolls internally in short windows.

**How to read this chart** contains six steps, vessel silhouettes, samples of all four engravings, coverage, limits and credits. **Sources and licences** in the footer jumps to the credits.

## Coverage

| Evidence | Count | Where it appears |
|---|---:|---|
| Archive records | 187,231 (145,464 + 41,767) | Search, lists, records |
| Precisely located wrecks | 76,370 | Chart |
| Searchable accounts or notes | 91,485, including 26,215 mapped | Records and text search |
| Voyages with two identified ports | 9,870, including 5,830 from Core and 3,804 from Historic England | Voyage charts where located, port lists |
| Distinct ports used | 1,566 | Search and lists |
| Mapped wrecks with a loss year | 18,495 | Year filter and timeline |
| Mapped wrecks with a recorded depth | 30,157 | Records and depth filter |
| Survey windows | 11,324 across 7,880 records | Seabed relief and profiles |
| Dense areas (H3 resolution 5, at least ten positions) | 1,567 containing 33,761 mapped wrecks | Records and sea readings |
| Regional model cells (H3 resolution 3) | 31,123 | Undiscovered, records and sea readings |
| Seabed tile packs | 291 across levels 0–6 | Depth and Surveyed |

## Additional sources from Unified

Core uses only observations with verified open licences. The web selection adds public sources with individual credits and terms. Where a source supplies no licence, the atlas records presumed availability and cites the source. This classification does not establish permission to reuse it.

| Source | Terms | New records | Contribution |
|---|---|---:|---|
| Historic England, NMHR | OGL v3.0 declared, pending verification | 35,176 (14,604 with accounts) | 3,804 voyages with both ports. Adds to 1,295 Core records with 1,170 texts and missing hull, loss, cargo and voyage details. |
| MaSS, Netherlands | CC BY-SA 4.0 with author | 2,556 (2,344 with accounts) | English and Dutch accounts, loss years and additions to 20 records. Of 1,116 Dutch accounts, 684 have English summaries. |
| Riksantikvaren, Norway | NLOD 1.0 | 2,125 (1,706 with accounts) | Norwegian texts with 475 English summaries. |
| Oxford OXREP | Public, no stated licence | 1,040 (167 with accounts) | Ancient wreck periods, cargo and depth. Supplements 383 EMODnet and other records. |
| Shom, France | CC BY-SA 4.0 | 778 (169 mapped) | 3,086 French texts and 218 accounts across 3,430 existing mapped records. Adds 248 depths, 96 lengths and 559 survey windows. |
| Wisconsin DNR, Bermuda and Florida MITS | Public, no stated licence | 92 (80 mapped) | Great Lakes, Bermuda and Florida records. |

`build_atlas_view.py` runs before the other generators. An accepted additional source may fill a gap in Core. Related fields come from one observation, including both ports and their identification methods. Core values stand except for 16 accounts that another source repeats and extends. Unified-only records require an eligible anchor. Fields donated by excluded sources are removed. Positions never move.

- **Historic England.** Omit owner and shipyard fields because they often contain nationality and material. Heritage Gateway terms remain unverified. Some texts give a year in phrases such as “Remains of 1891 wreck”. Only 240 follow this pattern, so the build leaves these dates in the text.
- **Shom and Riksantikvaren.** Omit unreliable automatic extractions of flag, cargo, owner, shipyard and hull from French and Norwegian. Keep the original texts. A fixed dictionary translates known Shom types such as *Bateau à vapeur*. Unknown types stay unclassified to avoid reading *débarquement* as *barque*. Shom notes count from 25 characters and other accounts from 80.
- **MaSS.** Common words identify the language of each text.
- **Ports.** All sources exclude disputed legs and phrases misread as ports, including “A FEW DAYS PREVIOUSLY” and “REDUCE SAIL”. A name without a gazetteer identifier resolves only if unique. Ambiguous names stay as text.
- **ShareAlike.** Shom and MaSS text and verbatim fields such as cargo, secondary cause and historical significance live in `data/details/sa*.js`, `data/plates/sapage*.js` and `data/plates/words-sa.js` with source, licence and adaptation notices. Records combine these on demand. `check_collections.py` checks that none of the 3,789 long passages appears elsewhere unless an open source also publishes it.
- **Exclusions.** VLIZ requests contact before use. Japan Coast Guard requires permission to reproduce material. Michigan DNR includes an indemnity clause. IDE Galicia publishes conflicting licences. The help page explains each exclusion.

## Build the data

Run from the repository root using the [analysis environment](../pipeline/phase1b/README.md) with PyArrow, NumPy, SciPy, Pillow and H3. Set `PYTHON` to the interpreter path. The following keeps the selection and cache inside the project.

```bash
umask 077
export PYTHONPATH="$PWD/_local/deps:$PWD:$PWD/web/tools"
cache="$PWD/_local/wreck-atlas-web-cache"
export WA_VIEW="$cache/view"
"$PYTHON" web/tools/build_atlas_view.py
"$PYTHON" web/tools/build_world_coast.py --cache "$cache"
"$PYTHON" web/tools/build_world_data.py  --cache "$cache"
"$PYTHON" web/tools/build_sea_floor.py   --cache "$cache"
"$PYTHON" web/tools/build_collections.py
"$PYTHON" web/tools/check_collections.py
```

1. **`build_atlas_view.py`** reads `data/processed/core` and `data/processed/unified`. It writes records, observations, relief windows, cells, credits and source contributions in `added.json` to `WA_VIEW`. Without an override, the default is `$TMPDIR/wreck-atlas-web-cache/view`. Source rules live in `tools/viewkit.py`.
2. **`build_world_coast.py`** unpacks GEBCO 2026 elevation and TID grids from `data/raw/spatial/gebco_2026/` into the cache on first use, requiring about 15 GiB. It writes a land coverage pyramid of 256 px tiles at levels 0–9 in `web/data/coast/`.
3. **`build_world_data.py`** combines selected entities and observations with Core ports and summary, Natural Earth seas, GeoNames and the land mask. Outputs include `wrecks.js`, `meta.js`, batches of 256 records in `details/d*.js` and separate `details/sa*.js` files. It checks every selected excerpt in `featured_world.json` against the source word by word.
4. **`build_sea_floor.py`** reads GEBCO, the land mask and `data/processed/analysis/ocean/ocean_h3_r3_lgcp.parquet`. It writes RGBA tiles with depth, direct measurement, compiled grid and water fraction, the 2048 × 2048 smoothed surface in `model.js` and reading cells in `cells.js` under `web/data/sea/`. Use `--skip-tiles` to rebuild only the model.
5. **`build_collections.py`** writes `web/data/plates/`. The index holds one row per record, dense areas and ports. Other files include `page*.js`, `words.js`, the separate ShareAlike files, `bed*.js`, `relief/`, `places.js`, `abyss.js` and `credits.js`. Use `--keep-surfaces` to reuse relief. The browser checks the SHA-256 of the identifier order on opening the index.
6. **`check_collections.py`** decodes the browser payload and reconciles membership, texts, 823 media links, dense areas, ports, seabed packs, model intervals (q05 ≤ estimate ≤ q95), all 11,324 meshes and ShareAlike separation.

Generators write owner-only files and never read `data/restricted/`.

## Safeguards

- Only `wreck_site` records with `has_exact_coords` appear on the chart. There are 249 additions to Core, comprising 169 from Shom, 76 from Wisconsin and four from Bermuda. Coordinates are rounded to 0.001° (roughly 100 m). Uncharted candidates and anomalies are excluded under the [heritage protocol](../docs/PROTOCOLO_ETICO_Y_LEGAL.md).
- Each source retains its terms. GEBCO 2026 supplies coast, depth and survey evidence with attribution. Natural Earth supplies seas and GeoNames supplies settlements under CC BY 4.0. Regional estimates use the Phase 1B Unified analysis.
- Records render data as plain text with `textContent` or `fillText`. There are no automatic third-party requests. The 823 external media items have independent rights.
- **Do not use this chart for navigation.** The warning appears in help, records and credits.

## Tests

Run from the repository root with Node, Playwright, Chrome and WebKit. Supply the local paths for Playwright and the WebKit executable.

```bash
PLAYWRIGHT_PATH=… node web/tools/test_atlas.cjs ch
PLAYWRIGHT_PATH=… WEBKIT_PATH=… node web/tools/test_atlas.cjs wk
```

Both journeys cover 1440 × 900 and 390 × 844. A width as the third argument selects one layout. `SHOTS=<dir>` saves each step. `PAGES=1` targets the assembled site and includes citation copying and permanent links. Local runs fail on any page error or HTTP request.

- Check lazy loading, absence of obsolete story screens, tabs and dialogs, all four keys and captions, toggling and median `frameOnce` below 80 ms.
- Check live year counts during a desktop drag, keyboard depth controls, displayed counts and the restriction of depth filtering to **Depth**.
- Read open water and coastal Cornwall, open a neighbour and return. Verify the Titanic’s six figures and main-chart voyage, Southampton list filters, sorting and restored position.
- Check both Sydney ports, pagination, identifier and text search, unnamed wrecks and documents that leave the chart still.
- Inspect relief, depth profile, key, red ring, dense-area count and north–south section.
- Check Gier’s date, author, headings, references and ShareAlike terms, Bay of Panama’s period and voyage without an owner, Ancona 3’s Roman period and deduplicated account, Rutenfjell’s French text, summary and terms, and Klungerholmen’s NLOD notice.
- Verify help steps, vessel types, layer samples, coverage figures and footer link to sources.

After deployment, with the matching edition in `web/dist/`, run `node web/tools/test_pages.cjs` using Playwright and Chrome. It checks anonymous access, the clipboard, eleven origin files, a mapped voyage, an unlocated document, ShareAlike credits and both survey sections. Only atlas requests are permitted.

## File guide

```text
index.html                  Markup, vessel symbols and SVG compass rose
css/atlas.css               Layout, inks, compact and bottom-sheet modes
css/plates.css              Lists, records, figures, voyages, sea layers and relief
css/fonts.css               Embedded IM FELL fonts
js/coast.js                 Coast pyramid and worker distance fields
js/seafloor.js              Seabed tiles and regional surface in workers
js/render.js                WebGL 2 coastline, sea layers and instanced wrecks
js/voyage.js                Voyage chart with local coastline
js/figures.js               Timeline, water column, survey, neighbours, estimates and length
js/archive.js               On-demand records, lists and ports
js/soundings.js             WebGL relief, plan view and metric profile
js/atlas.js                 Camera, gestures, labels, filters, search, records, sea readings and help
tools/build_atlas_view.py   Core selection and additional sources
tools/viewkit.py            Source policies and language rules
tools/build_world_coast.py  Coast from GEBCO 2026
tools/build_world_data.py   Wrecks, records, seas and towns
tools/build_sea_floor.py    Depth, measurement and regional model
tools/build_collections.py  Archive, text, surveys, dense areas and ports
tools/check_collections.py  Data reconciliation and ShareAlike checks
tools/pages.py              Assembly from verified private archives
tools/test_atlas.cjs        Chrome and WebKit journeys from disk
tools/test_pages.cjs        Published edition checks in Chrome
tools/featured_world.json   Excerpts integrated into individual records
tools/recordkit.py          Record names, dates and types
tools/textkit.py            Source text and sentences
tools/make_assets.py        Paper and fonts
```

## Limits

- **Location.** Representative positions, events, documents and unlocated remains stay off the chart. The 15-arcsecond coast grid is about 460 m at the equator. Harbour wrecks can appear on rounded land at maximum zoom. The build treats Dutch polders as land. Lakes appear only where GEBCO supplies bathymetry.
- **Depth.** Level 6 resolves about 2.4 km at the equator. Further zoom magnifies this grid. Coarser tiles appear while a tile loads. Pixel depth can differ from recorded depth or use a different vertical datum. Shom’s 559 additional windows cover records that already had relief.
- **Density and estimates.** Recorded losses depend on survey effort, archive coverage and period. The regional model has wide intervals and cannot predict individual sites. Cells cover about 12,000 km² with 70 km smoothing. Independent regional fits can produce visible seams, including off West Africa. Gaps mark absent model coverage.
- **Archives.** Names follow English or GeoNames usage. Source irregularities, machine extractions and automatic English summaries can contain errors. Date filters exclude undated wrecks once narrowed.
- **Small screens.** At world scale many taps select wrecks. Zoom in to read the sea or use **Where it lies** in a record.
- **Browser testing.** Tested in Chrome and WebKit on desktop and emulated mobile. Safari, Firefox and physical phones remain untested.
