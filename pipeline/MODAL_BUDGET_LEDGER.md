# Control de gasto de Modal

Perfil `alejandrotreny100`. Límite total de 35 USD. Los trabajos GPU requieren que el gasto y la nueva reserva juntos no superen 32 USD.

Gasto conciliado de 0.00297023 USD, reservas de 0.00 USD y saldo disponible de 34.99702977 USD.

| Trabajo | Recurso | Límite s | Estimación USD | Reserva USD | Real USD | Saldo USD |
|---|---|---:|---:|---:|---:|---:|
| wreck-atlas-blue-pilot | CPU | 150 | 0.003 | 0.25 | 0.00 | 35.00 |
| wreck-atlas-blue-pilot-east | CPU | 150 | 0.005 | 0.25 | 0.00 | 35.00 |
| wreck-atlas-blue-pilot-useast | CPU | 150 | 0.005 | 0.25 | 0.00005702 | 34.99994298 |
| wreck-atlas-blue-inventory-useast | CPU | 900 | 0.030 | 0.50 | 0.00291321 | 34.99702977 |

wreck-atlas-blue-pilot consumió 0 segundos de aplicación. Rechazado antes de iniciar el contenedor.

wreck-atlas-blue-pilot-east consumió 0 segundos de aplicación. Rechazado antes de iniciar el contenedor.

wreck-atlas-blue-pilot-useast consumió 5 segundos de aplicación. 64 tablas verificadas con SHA-256 en us-east.

wreck-atlas-blue-inventory-useast consumió 86 segundos de aplicación. 10.803 tablas adicionales verificadas con SHA-256 en us-east.

## Plan máximo por concepto

Piloto de 0,90 USD, extracción de 8 USD, entrenamiento de 15 USD, inferencia de 6 USD y contingencia de 2,10 USD. Quedan 3 USD de margen sin asignar. El procesamiento local no consume esta partida.

El libro registra una reserva a la vez. El techo debe incluir tiempo de arranque, construcción de imágenes, CPU, memoria, almacenamiento, transferencias y reintentos. Si no se puede acotar el coste de un trabajo, se ejecuta localmente. Antes del siguiente trabajo se exige conciliación con facturación atribuible del proveedor. Este control opera en el proyecto y no modifica la cuenta compartida.
