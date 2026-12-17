# What disappears when a ship must fit on the map?

The Wreck Inventory of Ireland contains 6,277 dated observations for 1850–1899 in GlobalWrecks Core. The next half-century contains fewer than half as many. Yet a reader using only records with precise positions would see almost twice as many in the later period.

| Inventory and period | All dated observations | With a precise position | Share |
|---|---:|---:|---:|
| Ireland, 1850–1899 | 6,277 | 347 | 5.5% |
| Ireland, 1900–1949 | 2,642 | 648 | 24.5% |
| Australasia, 1850–1899 | 2,874 | 346 | 12.0% |
| Australasia, 1900–1949 | 1,921 | 399 | 20.8% |

Both inventories change order when we require a position. The two world wars offer one possible explanation. Remove 1914–1918 and 1939–1945, then remove the corresponding years fifty years earlier. This leaves two periods of 38 years each.

Among the located records, the earlier period now leads in Ireland (254 against 209). The later one still leads in Australasia (296 against 265). In both inventories the **share with a position** rises.

The comparison concerns the survival and coverage of records. Measuring risk would also require an estimate of the number of voyages at sea.

## Reproduce the figures

1. Extract [GlobalWrecks Core CSV 1.0.0](https://zenodo.org/records/25254271/files/GlobalWrecks-CSV-1.0.0.zip?download=1).
2. From the repository root, pass the extracted directory to [the comparison script](../pipeline/deposit/study.py).

```sh
python3 pipeline/deposit/study.py /path/to/GlobalWrecks-CSV-1.0.0
```

The script uses the reported loss year of each observation in the WIID and AUCHD inventories. It checks all 12 combinations against `study/selection.csv`. An entity may occur in more than one inventory. Keep the inventories separate.

**Sources.** National Monuments Service, Government of Ireland, Wreck Inventory of Ireland Database (CC BY 4.0). Commonwealth of Australia, Australasian Underwater Cultural Heritage Database (CC BY 3.0 AU). [Compilation and credits](../pipeline/deposit/RIGHTS.md) · [Version DOI](https://doi.org/10.5281/zenodo.25254271).

[Methods and model evaluation](../docs/methods.md) · [Cite WreckAtlas](../README.md#how-to-cite)
