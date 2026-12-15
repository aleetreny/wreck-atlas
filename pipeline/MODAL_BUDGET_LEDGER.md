# Control de gasto de Modal

Perfil `alejandrotreny100`. Límite total de 35 USD. Los trabajos GPU requieren que el gasto y la nueva reserva juntos no superen 32 USD.

Gasto conciliado de 0.00 USD, reservas de 0.00 USD y saldo disponible de 35.00 USD.

| Trabajo | Recurso | Límite s | Estimación USD | Reserva USD | Real USD | Saldo USD |
|---|---|---:|---:|---:|---:|---:|

Sin trabajos de cómputo en Modal.

## Plan máximo por concepto

Piloto de 0,90 USD, extracción de 8 USD, entrenamiento de 15 USD, inferencia de 6 USD y contingencia de 2,10 USD. Quedan 3 USD de margen sin asignar. El procesamiento local no consume esta partida.

El libro registra una reserva a la vez. El techo debe incluir tiempo de arranque, construcción de imágenes, CPU, memoria, almacenamiento, transferencias y reintentos. Si no se puede acotar el coste de un trabajo, se ejecuta localmente. Antes del siguiente trabajo se exige conciliación con facturación atribuible del proveedor. Este control opera en el proyecto y no modifica la cuenta compartida.
