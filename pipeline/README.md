# Working with GlobalWrecks Core

The [Zenodo deposit](https://doi.org/10.5281/zenodo.25254271) holds the data, source registry and release-specific export recipe. This directory provides the reader tools for version 1.0.0. You can run them without the upstream inventories, models or a network connection once you have the files.

## Check a download

Keep the original filenames. For a full download, place the three ZIP files and `START_HERE.md` together. From that directory, check the four payloads against the [published SHA-256 values](deposit/SHA256SUMS.txt).

```sh
shasum -a 256 -c /path/to/wreck-atlas/pipeline/deposit/SHA256SUMS.txt
```

## Examine the CSV edition

Extract [the CSV archive](https://zenodo.org/records/25254271/files/GlobalWrecks-CSV-1.0.0.zip?download=1). Run these commands from the repository root with Python 3.9 or later. Both scripts use only the standard library.

```sh
python3 pipeline/deposit/verify_csv.py /path/to/GlobalWrecks-CSV-1.0.0
python3 pipeline/deposit/study.py /path/to/GlobalWrecks-CSV-1.0.0
```

The first command checks the archive’s internal hashes, table keys, memberships and field lineage. The second repeats [the two-inventory comparison](../research/README.md).

## Query the Parquet edition

Run [queries.sql](deposit/queries.sql) in DuckDB from the extracted Parquet directory. Start with the entity table to count ships and documents. Use observations to compare provider reports. A join can produce several observations per ship. Keep the `wreck_id` column as a string.

## Read a seabed profile

The optional Relief archive links two measured sections to 4,527 sites. Follow the section index and use `offset_m` along one axis at a time. Preserve gaps. The two axes have separate reference heights. The [guide](deposit/GUIDE.md) explains the measurements and exclusions.

[Dictionary](deposit/dictionary.csv) · [Credits](deposit/RIGHTS.md) · [Dataset citation](deposit/CITATION.cff) · [Atlas](../README.md)
