# Tablas científicas

**`gedi_huellas.csv.gz`** GEDI: una fila por punto de 25 metros dentro de una parcela del maestro.

- Tipo: medición por satélite. 5219 filas.
- Período: 2020-01-11 a 2025-06-29.
- Fuente: NASA GEDI L2A y L2B versión 2; biomasa, L4A versión 2.1 leída por DeltaX-MRV.
- Calidad: Marcas de calidad y degradación de la NASA, distancia al modelo de terreno de 30 m o menos; releída por una segunda vía.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Mensual. NASA_TOKEN ya configurado en DeltaX-EarthEngine y DeltaX-MRV. Mensual: lista de pasadas nuevas, lectura de los trozos sobre las parcelas y agregado de filas.

**`icesat2_tramos_100m.csv`** ICESat-2 ATL08: tramos de 100 metros que tocan una parcela.

- Tipo: medición por satélite. 2335 filas.
- Período: 2020-01-17 a 2026-09-01.
- Fuente: NASA ICESat-2 ATL08 versión 7.
- Calidad: Sin nubes ni dispersión, notas de la NASA, distancia al modelo de terreno de 30 m o menos.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Mensual.

**`icesat2_tramos_20m.csv`** ICESat-2 ATL08: tramos de 20 metros con el centro dentro de una parcela.

- Tipo: medición por satélite. 6892 filas.
- Período: 2020 a 2026.
- Fuente: NASA ICESat-2 ATL08 versión 7.
- Calidad: Reglas de DeltaX-MRV, 022_atl08_geosegments.sql.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Mensual.

**`icesat2_fotones.parquet`** ICESat-2 ATL03: fotones con señal dentro de las parcelas, confianza 2, 3 o 4.

- Tipo: medición por satélite. 232277 filas.
- Período: 2020 a 2026.
- Fuente: NASA ICESat-2 ATL03 versión 7.
- Calidad: Solo fotones de confianza 2 a 4; el tablero usa 3 y 4.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Mensual.

**`icesat2_lineas.csv`** ICESat-2 ATL03: cuántos fotones dejó cada haz.

- Tipo: medición por satélite. 1065 filas.
- Período: 2020-01-17 a 2026-09-10.
- Fuente: NASA ICESat-2 ATL03 versión 7.
- Calidad: Cuenta de fotones leídos y guardados por línea.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Mensual.

**`pasadas_leidas.csv`** Todas las pasadas consultadas, también las que no dejaron datos.

- Tipo: medición por satélite. 1013 filas.
- Período: 2020 a 2026.
- Fuente: NASA Earthdata.
- Calidad: Incluye las pasadas sin datos sobre las parcelas.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Mensual.

**`alturas_con_calidad.geojson`** Puntos y tramos que cumplen la calidad, para abrir en un mapa.

- Tipo: medición por satélite. 3166 filas.
- Período: 2020 a 2026.
- Fuente: las tablas anteriores.
- Calidad: Solo puntos y tramos que cumplen la calidad.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Con las tablas láser.

**`indicadores_territorio.csv`** Indicadores de estructura de la vegetación por territorio.

- Tipo: estimación. 260 filas.
- Período: 2020-01-11 a 2025-04-13.
- Fuente: GEDI L2A, L2B y L4A, puntos de calidad; modelos/laser_indicadores.py.
- Calidad: Solo puntos de calidad; margen del 95 % por pasada.
- Licencia: NASA Earthdata, datos abiertos con cita.
- Actualización: Con las tablas láser.

**`indicadores_por_punto.csv`** Los mismos indicadores en cada punto láser.

- Tipo: medición y cálculo. 1451 filas.
- Período: 2020-01-11 a 2025-04-13.
- Fuente: GEDI L2A y L2B; Copernicus GLO-30.
- Calidad: Solo puntos de calidad.
- Licencia: NASA Earthdata y Copernicus, con cita.
- Actualización: Con las tablas láser.

**`viento_parques.csv.gz`** Viento simulado en Cerro Ancón y el Parque Natural Metropolitano.

- Tipo: simulación. 80586 filas.
- Período: Simulación, sin fecha.
- Fuente: Simulación de DeltaX-EarthEngine, resultados 17307226752 y 17311713773. No es una medición.
- Calidad: Cambio entre mallas de 1,3 % y 0,5 % a 60 m; sin anemómetro.
- Licencia: DeltaX.
- Actualización: Al repetir la simulación.

**`lluvia_biomuseo.csv`** Lluvia continua simulada en el Biomuseo, al cabo de un minuto.

- Tipo: simulación. 1089 filas.
- Período: Un minuto simulado.
- Fuente: Motor de DeltaX-ClimateIntelligence sin cambios, sobre el escenario 17982525912 de DeltaX-EarthEngine, 30 de noviembre de 2026. No es una medición ni indica inundación.
- Calidad: Malla de 0,94 m. Cambio respecto de la malla anterior: lluvia 0,5 %, agua sobre el suelo 0,4 %; sin medición en el lugar.
- Licencia: DeltaX.
- Actualización: Al repetir la simulación.

## Cómo se usan

`consumo/leer_laser.py` entrega el láser en los formatos de `engine/terrain.py`, de las bases SQLite de láser, de DeltaX-MRV y de la nube XYZ de DeltaX-Territory3D.

## Alcance territorial

Cada fila describe las parcelas candidatas que el maestro asigna al territorio, no la finca ni su límite legal. Los bosques y demás usos del suelo se registran aparte, en los círculos de la Tarea 7.

Cada tabla está una sola vez en GitHub. `metadatos.json` trae las unidades de cada columna. Ninguna es una medición certificada en terreno.

## Historial del aviso

Esta sección es histórica. No describe la situación actual de ninguna cooperativa.

- **Cambio:** el 1 de enero de 2027 se reemplazó el aviso y se retiró la clasificación «en revisión».
- **Motivo:** la distancia, la altitud y las parcelas compartidas ya están declaradas en el maestro y no demuestran un error.
- **Aviso anterior:** «Cada fila describe las parcelas que el maestro asigna al territorio, no un límite confirmado de la cooperativa. En los territorios en revisión hay señales de que esas parcelas no corresponden a su finca: no use sus filas como dato de la cooperativa.»
- **Cooperativas que tenían esa clasificación:** SV-02, SV-04, SV-05, SV-06, SV-07, SV-08, SV-10, SV-17, SV-18, SV-20, SV-21, SV-23, SV-25.
- **Registro completo:** `DeltaX-MRV, panama-dashboard-2027/consumo/alcance_territorial.json`, campo `rectificacion`.
