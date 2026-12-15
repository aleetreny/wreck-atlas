# Protocolo de evaluación ciega de GlobalWrecks

## Estado de las referencias

La evidencia automática incluye un enlace externo de registros irlandeses, concordancia entre lectores y una prueba de recuperación de campos oficiales australianos. Ninguna de las tres sustituye la doble lectura de un conjunto independiente de narrativas y pares. Los indicadores de revisión siguen ausentes hasta importar anotaciones humanas atribuibles.

## Congelación

Los paquetes se generan con `python -m pipeline.validation` en `data/interim/validation/`. Las copias con sufijo de huella fijan cada versión. Conservar los SHA-256 de `summary.json` y la versión de los datos. No modificar un paquete tras comenzar su revisión. Los 600 textos de desarrollo quedan excluidos por su huella. Los paquetes de evaluación no incluyen puntuaciones, decisiones de modelo, coordenadas o predicciones de clase.

1. `pairs.jsonl` contiene 1.000 pares, 250 por familia de fuentes, estratificados por distancia hasta 2 km. La familia `uk_us` contiene pares AWOIS–UKHO. Revisar al menos 300 pares en total, incluyendo 200 de esa familia. La estimación de recuperación obtenida con candidatos bloqueados es condicional. El control de Irlanda cuenta también las correspondencias oficiales omitidas por el bloqueo.
2. `narratives.jsonl` contiene 600 narrativas distintas, con 300 de UKHO, 200 de AWOIS, 50 de WIID y 50 de EMODnet Heritage. Conservar longitudes y fuentes al seleccionar cualquier subconjunto de al menos 300. El muestreo estratificado busca variedad y sus métricas sin ponderar no estiman automáticamente el rendimiento de todo el océano.
3. Dos personas leen sin ver el resultado del sistema. Conservar desacuerdos y resolverlos mediante adjudicación documentada. Excluir del oro humano las salidas automáticas y las copias del valor que se quiere evaluar. No difundir públicamente los paquetes o los comentarios de revisión.

## Formato de entrega

Un objeto JSON por línea, en UTF-8. A cada objeto le corresponden `sample_id` del paquete congelado, `review_type` igual a `human` y un `reviewer` atribuible, que puede ser un identificador seudónimo con custodia local de la correspondencia. Sin duplicados. Se admite un comentario de justificación.

- `pairs_review.jsonl` añade `match` como booleano. Usar verdadero si ambas fichas identifican el mismo naufragio. Distinguir barcos homónimos, partes de un mismo casco y pérdidas diferentes en el mismo sitio. La distancia sola no demuestra identidad. Usar nulo para un par no evaluable. Las abstenciones se contabilizan aparte.
- `narratives_review.jsonl` requiere las 15 claves siguientes, incluso si el valor es nulo. No inferir hechos por ausencia o a partir del nombre. Conservar las menciones inequívocas del último viaje. Una ruta comercial habitual, un puerto de matrícula o el lugar de construcción no identifican necesariamente los extremos.
  - `origin_port`, `destination_port`, `shipyard`, `build_city`, `owner` y `attacking_vessel` son nombres. Conservar ortografía y eliminar calificadores administrativos de puertos. Mantener compañías distintas del lugar.
  - `year_built`, `engine_hp` y `lives_lost` son enteros. Distinguir año de fabricación, pérdida y detección. Separar `engine_hp_unit` de la cifra. Una plantilla de tripulación no determina bajas. Cero requiere información explícita de supervivencia.
  - Para `propulsion_type`, `cause_primary`, `cause_secondary` y `cargo_category` usar las claves de los vocabularios `PROPULSION`, `CAUSES` y `CARGO` en [extract.py](../../pipeline/extract.py). Distinguir causa inmediata de consecuencia. Conservar una segunda causa solo cuando existe evidencia independiente.
  - `ppw_risk_proxy` acepta `oil_cargo_or_tanker`, `powered_gross_400_plus` o nulo. El segundo exige propulsión mecánica, año desde 1900 y tonelaje bruto documentado de al menos 400. El indicador no califica el estado medioambiental actual.

## Cálculo

Ejecutar nuevamente `python -m pipeline.validation` contra el mismo corte. El lector vincula por identificador de muestra y rechaza duplicados, claves ajenas o falta de atribución. Las métricas por campo usan igualdad exacta tras normalización de caja, espacios y enteros. Un valor equivocado añade un falso positivo y un falso negativo. La ausencia mutua no suma aciertos. Un denominador vacío produce nulo. El estado `sufficient_n` indica únicamente tamaño, pendiente del control de estratos, calidad y umbrales. El criterio es F1 ≥ 0,92 para deduplicación, ≥ 0,90 para causa, año y propulsión, y ≥ 0,85 para origen y destino. Conservar el informe de resultados y las limitaciones aunque no se alcancen las metas.
