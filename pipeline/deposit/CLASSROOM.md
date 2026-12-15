# Ten minutes with two archives · Diez minutos con dos archivos

### 1. Predict before opening a map · Antes de mirar el mapa

Which half-century has more recorded losses in each archive? Using study/selection.csv, choose full_50_years and rank the two periods by records. Cover that column and do it again with located. Use the original record year, with one vote per source record.

¿Qué medio siglo contiene más pérdidas registradas en cada archivo? En study/selection.csv filtra full_50_years. Ordena por records, tapa esa columna y repite con located. Cada ficha original cuenta una vez en su inventario. No sumes las filas de las tres pruebas.

| Archive / Archivo | All / Todas 1850–99 | All / Todas 1900–49 | Located / Localizadas 1850–99 | Located / Localizadas 1900–49 |
|---|---:|---:|---:|---:|
| Ireland · WIID | 6,277 | 2,642 | 347 | 648 |
| Australasia · AUCHD | 2,874 | 1,921 | 346 | 399 |

### 2. Try to break your explanation · Intenta refutar tu explicación

The ranking flips in both. Now select matched_38_years. Remove 1914–18 and 1939–45 and the corresponding offsets from the earlier half-century (1864–68 and 1889–95), all inclusive. For Ireland the located counts become 254 and 209. For Australasia they become 265 and 296. The reversal persists in only one inventory. The fraction located still increases in both. This changes the sample composition and cannot isolate the effect of war.

La inversión se da en ambos inventarios. Al retirar los años de guerra y los intervalos equivalentes cincuenta años antes, desaparece en Irlanda y se mantiene en Australasia. Sin embargo, la proporción localizada sigue aumentando en ambos. ¿Qué papel pueden tener la conservación de los barcos, los archivos y los sondeos? Para comparar peligrosidad harían falta, entre otras cosas, las travesías que sí llegaron.

Use source_check.csv to check the direction against the original exports. These have different eligibility rules. In particular, Core drops a substantial set of later Irish entries with third-party provenance. Do not compare an original numerator with a Core denominator.

### 3. Follow one ship · Sigue un barco

Search for `gw_599f571e6c9bc6d1cb3e` in entities and observations. The Tayleur sailed from Liverpool for Melbourne in 1854. Four records give the same loss year. UKHO gives a length of 76.2 m and INFOMAR reports 71 m. Can you tell which definition was used? Keep both. A later survey or database detection year does not date the voyage.

Busca ese identificador en voyages y resuelve sus dos puertos con ports. En el ZIP Relief abre `sections/p_5fedb17e0b6443bb5643ac1a.csv`. Filtra un solo eje y representa relief_m frente a offset_m dejando huecos. La ventana tiene un 58,7 % de cobertura. ¿Qué se puede afirmar del relieve y qué seguiría sin saberse sobre el barco?

[University of Liverpool · Loss of Emigrant ship Tayleur](https://www.liverpool.ac.uk/~cmi/books/emigrant/tayleur.html) · [Royal Museums Greenwich · Bound for Australia](https://www.rmg.co.uk/collections/library/rmgl-126571).
