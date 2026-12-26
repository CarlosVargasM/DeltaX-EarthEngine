# DeltaX-CFD — protocolo de verificación y validación
## Referencias institucionales
- NASA Glenn, NPARC CFD V&V: https://www.grc.nasa.gov/www/wind/valid/tutorial/tutorial.html
- NASA, proceso de análisis: https://www.grc.nasa.gov/www/wind/valid/tutorial/process.html
- NASA, convergencia espacial: https://www.grc.nasa.gov/www/wind/valid/tutorial/spatconv.html
- NASA, validación experimental: https://www.grc.nasa.gov/www/wind/valid/tutorial/valassess
- USDA Forest Service, WindNinja: https://research.fs.usda.gov/firelab/products/dataandtools/windninja
- USDA código CLI: https://github.com/firelab/windninja/blob/master/src/ninja/cli.cpp
- OpenFOAM: https://doc.openfoam.com/2312/
## Alcance y protocolo
Cualquier cooperativa del maestro de DeltaX-MRV. La ventana de cálculo de 16 x 16 km se centra en su punto de referencia y no representa su superficie.
1. Conservar entradas originales y huellas SHA256; documentar CRS, resolución, UTC, altura de referencia, rugosidad, modelo y versión.
2. Ejecutar WindNinja de manera independiente, sin ajustar sus resultados a DeltaX. Primera ejecución: 2025-12-01 14 UTC, viento NASA POWER archivado. Vegetación homogénea trees/brush/grass son escenarios de sensibilidad, no clasificación real.
3. Comparar mallas 200/100/50 m en el mismo DSM de 100 m; refinamiento no agrega detalle de relieve. Evaluar magnitudes y diferencias vectoriales en dominio común. No declarar convergencia/GCI sin demostrar régimen asintótico y consistencia de las cantidades comparadas.
4. Separar error numérico, sensibilidad de entradas e incertidumbre física. Los residuos internos no demuestran exactitud física. Comparación con DeltaX original de media de capa es descriptiva; no es comparación equivalente a 10 m sobre vegetación. DeltaX V2 no se incluye mientras no esté archivado de forma reproducible.
5. Obtener cobertura vegetal, alturas, rugosidad y edificios con fuentes y fechas verificables. No inventar valores ni adoptar umbrales agrícolas sin respaldo.
6. Usar OpenFOAM/RANS cuando se necesite modelar capa límite, separación de flujo y turbulencia, con condiciones documentadas; comparar independientemente a alturas y coordenadas comunes.
7. Validar con anemómetros/estaciones independientes, altura de medición conocida, periodos y representatividad. Informar sesgo, RMSE vectorial, error circular de dirección, cobertura y condiciones de calma. Definir criterios de aceptación con respaldo y acuerdo antes de emitir alertas.
## Criterios actuales de ejecución
Salida exitosa, versión registrada, insumos trazables, mallas georreferenciadas, datos finitos y comparación sobre celdas comunes. Son controles de integridad, no umbrales científicos de aceptación. No se declara validado el territorio ni se emiten alertas.
