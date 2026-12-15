# Integración de El Océano Invisible v2

Tras finalizar y cerrar ambos Parquet de fase 1B, ejecutar desde la raíz

```sh
bash pipeline/ocean_v2/run.sh
```

El comando comprueba las pruebas unitarias antes de entrenar. Usa el Python científico compartido, las dependencias de `_local/deps` y tres hilos en CPU. Para ejecutar solo las pruebas, añadir `--test`. Con `--trial-v1` hace el ensayo integral con enlaces y extracciones existentes de v1 y las observaciones de `data/interim/unified/observations.parquet`. Los nuevos registros del ensayo quedan como entidades provisionales independientes y se pueden repetir entre fuentes y escalas. Las observaciones de la fase final deben llegar ya enlazadas.

## Entradas de solo lectura

- `data/interim/phase1b/linked.parquet` aporta una fila por `rid`, con una única ancla `is_anchor` por `wreck_id`. El campo `anchor` corresponde al `rid` de esa ancla. Las columnas obligatorias están en `catalog.KEYS` y `catalog.BASE`. Las auxiliares `year_min`, `year_max` y `regional_kind` permiten clasificar intervalos y separar topografía de hidrografía.
- `data/interim/phase1b/fields.parquet` requiere el mismo conjunto de `rid` y las columnas anulables `year_sunk`, `cause_primary` y `ppw_risk_proxy`. La ausencia de cualquier archivo hace fallar la ejecución final. No se recuperan extracciones de v1 en ese modo.
- Las mallas contemporáneas se leen de `data/interim/spatial/h3_r4_ocean_features.parquet` y `h3_r5_coastal_features.parquet`, con recibos de la reconstrucción nativa, arrecifes y ERA5. No se leen recuentos, predicciones ni pesos de v1.
- Los cortes históricos se reconstruyen a partir de `data/raw/catalog/ukho.zip`, `data/raw/catalog/etopo1.grd.gz` con su `.meta` y `data/raw/spatial/dcdb/dcdb_multibeam_surveys.parquet`. El relieve se descomprime temporalmente dentro del directorio de trabajo. Los predictores históricos se crean sin pasar por la máscara GEBCO de 2026.

## Contrato de entrega

La única salida que se debe integrar es **`data/interim/ocean_v2/export/`**. Esperar al código de salida cero. La compilación se prepara en un directorio temporal hermano y se publica tras validar los modelos y las tablas. Durante una ejecución aún puede estar visible la versión anterior. Un ensayo no puede reemplazar una salida de fase 1B.

Antes de copiar, exigir en `ocean/MANIFEST.json` los valores `input_mode="phase1b"` y `ocean_backend_ready=true`. Comprobar que ambos Parquet de entrada siguen coincidiendo con `inputs_sha256`. Los nombres de `files` son relativos a `export/` e incluyen las huellas SHA-256, tamaños, filas y columnas de los archivos publicados, excepto el propio manifiesto. Mantener la atribución de las fuentes originales del catálogo junto al manifiesto. El ajuste conjunto mezcla regímenes de licencia. Filtrar contadores por licencia no reentrena el modelo sobre el subconjunto estricto.

| Ruta relativa | Uso |
|---|---|
| `core/ocean_r{2,3,4,5}.parquet` | Clave `h3` hexadecimal de texto. Campos ligeros v1, contribuciones y contadores nuevos. |
| `core/observed_reference_r4.parquet` | Recuentos y predicciones de validación espacial. Unión uno a uno con r4 por `h3`. |
| `ocean/ocean_h3_r{2,3,4}_lgcp.parquet`, `ocean/ocean_h3_r5_coastal_lgcp.parquet` | Clave `h3_index`, centros H3, área, covariables, cuantiles y términos explicativos. |
| `ocean/site_era_models_h3_r2.parquet` | Cinco ajustes regionales del inventario de sitios, incluidas las posiciones aproximadas. |
| `ocean/ocean_era_models_h3_r4.parquet` | Ajustes de anclas hidrográficas por época y de anclas con indicios PPW. Las estimaciones sin soporte quedan nulas. |
| `ocean/causes.parquet` | Tabla larga de recuentos `n` por `resolution`, `h3`, `population`, `era`, `cause_primary`, `ppw_risk_proxy`, licencia del ancla y elegibilidad estricta de la entidad. Filtrar resolución y población antes de sumar. |
| `ocean/lgcp_coefficients.parquet`, `ocean/scenarios.json` | Coeficientes, conteos de entrenamiento, soporte y cuantiles agregados. |
| `ocean/populations.json` | Conciliación por fuente, pérdidas de cobertura, sucesos, documentos y sitios. Incluye los no ubicables. |
| `ocean/validation_summary.json` | Métricas fuera de muestra por pliegue y globales, distancias y calibración. |
| `ocean/temporal.json`, `ocean/hindcast_{2015,2020}.parquet` | Pruebas temporales y puntuaciones reconstruidas sobre un dominio histórico independiente. |
| `ocean/weights/` | Estados numéricos del ajuste reproducible. Las consultas estáticas no requieren inferencia. |

### Reglas de lectura

1. Las resoluciones 2 y 3 agregan los hijos r4 admitidos. La resolución 5 usa la celda nativa costera, la batimetría local y el efecto espacial de su padre. El dominio es parcial. No sumar resoluciones. El centro H3 es una referencia gráfica.
2. `observed_count` cuenta una sola ancla hidrográfica oficial elegible por entidad. `observed_density` y `true_risk_lambda` usan unidades por 1.000 km² de agua. La segunda es una intensidad latente bajo supuestos. `uncertainty` es la amplitud q95 menos q05 de esa intensidad. `detect_prob` depende del prior y las covariables de observación. `blindspot_score` es el percentil 0–100 dentro de la resolución del q05 del recuento latente pendiente. No indica probabilidad de hallazgo, riesgo para la navegación ni inventario real.
3. `hazard_feature` y `effort_feature` identifican el término fijo estandarizado de mayor valor absoluto en el logaritmo de intensidad y el logit de detección. Sus contribuciones conservan el signo. En r2 y r3 se promedia cada término por superficie antes de escoger el mayor.
4. `n_sites` incluye `n_hydro`, `n_other_exact_site` y `n_approximate_site`. `n_events` reúne `n_documentary` y `n_historical_event`. Los marcadores `n_named_location` y `n_chart_polygon` son subconjuntos. `n_hulk` queda separado. Una posición aproximada o de archivo solo informa sobre documentación. Los puntos sin celda admisible no se mueven a la costa. `n_obs_raw` cuenta los registros hidrográficos elegibles asociados a anclas hidrográficas y `n_obs_strict` cuenta las anclas cuyo grupo entero cumple el filtro estricto.
5. `n_era_*` cuenta anclas hidrográficas. `n_sites_*` y `n_events_*` cuentan las dos poblaciones descriptivas. Las épocas son `antiquity` hasta 500, `sail` de 501 a 1849, `steam_industrial` de 1850 a 1913, `wwi_wwii` de 1914 a 1945 y `modern` de 1946 a 2026. `unknown` conserva cronologías ausentes o ambiguas. Son cortes editoriales por año de pérdida. No implican tecnología ni causa.
6. `n_ppw` recoge las anclas con un indicio explícito admitido o el proxy de tonelaje y propulsión. `n_oil` es el subconjunto de indicios de carga, petrolero o combustible. `unknown` no excluye contaminación. En r4 la composición descriptiva de épocas se calibra al total de cada época con un resto sin fecha. PPW se calibra aparte y se solapa con las épocas. Sus medias quedan bajo el techo del total hidrográfico de la celda. Los intervalos condicionan en la composición estimada sin propagar su error. Las predicciones sin soporte son nulas. En r2 se normaliza cada época al total de sitios de esa época. El diagnóstico bruto y la traza de optimización se resumen en `scenarios.json`. Los resultados de prueba no se recalibran con los totales de evaluación.
7. Para comparar modelos utilizar `*_expected_oof` y `*_presence_oof` en r4. Los prefijos son `naive` para XGBoost de entorno, `both` para XGBoost con esfuerzo, `bayes` para el conteo bayesiano con presencia calibrada y `lgcp` para el recuento observado del proceso adelgazado. `*_fitted` usa todas las anclas y no sirve como evaluación. No unir los mapas históricos por posición de fila.

El estado del bloque espacial se refiere solo a sus artefactos. El integrador decide `product_backend_ready` para el producto completo. La certificación `academic_human_gold_certified` continúa en `pending_human_review`.
