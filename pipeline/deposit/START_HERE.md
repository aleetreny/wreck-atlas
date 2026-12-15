# GlobalWrecks Core · 1.0.0

**How much maritime history disappears when every loss has to fit on a map?**

Start with the Irish inventory. Of 6,277 dated records in 1850–1899, 347 have a recorded point in this extract. In 1900–1949 the corresponding figures are 2,642 and 648. Filtering for a point reverses the order of the two periods. Try the same comparison in the Australasian inventory, then change the years. See CLASSROOM.md for the counterexample.

Alejandro Treny Ortega · 15 December 2026 snapshot · English data guide and bilingual teaching exercise.

## Choose one download

* **GlobalWrecks-CSV-1.0.0.zip** for historians, journalists and classes. Extract, open study/selection.csv in a spreadsheet or run `python study.py` with Python 3.9+ to regenerate the comparison. Run `python verify_csv.py` to verify checksums and joins. No installations beyond Python. Open grid.geojson directly in QGIS.
* **GlobalWrecks-Parquet-1.0.0.zip** for analysis. Same six tables as CSV with types, GeoParquet and five DuckDB examples in queries.sql. Open grid.geo.parquet in a GeoParquet reader. Choose CSV or Parquet. Appending them doubles the data.
* **GlobalWrecks-Relief-1.0.0.zip** is optional. Two intersecting seabed profiles for each of 4,527 linked sites. Start with tables/sections.csv. Join wreck_id to either catalogue and use section_id to open one of 4,394 distinct CSV files. Elevations are relative. A catalogue association does not establish that a hull is visible.

## Count the right thing

35 sources contributed 159,839 records grouped into 145,464 entities. These comprise 98,801 wreck sites, 24,292 documentary entries, 15,900 unlocated entries, 6,458 historical events and 13 hulks. Only the first category is the site inventory. This is a worldwide compilation with geographically uneven coverage. A voyage joins two intended endpoints. There are 5,830 such pairs, including 4,169 tied to a site classed as exact.

Open GUIDE.md for sampling, linkage and limitations, dictionary.csv for column names, SOURCES.json and RIGHTS.md for rights, CLASSROOM.md for the exercise, CITATION.cff for citation and SNAPSHOT.json for provenance. SHA256SUMS covers the contents of each ZIP. SHA256SUMS.txt covers the downloads other than itself.

**Safety.** Only coarse areas are mapped. Individual positions, navigational directions, survey imagery and detector proposals are omitted. Do not use these data for navigation, salvage, site targeting or inferring absolute risk. Review original evidence before attributing identities or causes.

## En español

Empieza con el ZIP CSV. En CLASSROOM.md hay una actividad de diez minutos para comparar dos inventarios y abrir el expediente del Tayleur. Busca su identificador en las tablas y sigue los créditos hasta las fuentes. El paquete de relieve permite leer dos cortes del fondo. Los huecos significan «sin medida». No se debe deducir la presencia de un casco a partir de una elevación. La licencia de la compilación es CC BY 4.0. Conserva las atribuciones de las fuentes originales.
