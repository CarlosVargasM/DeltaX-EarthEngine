# EarthEngine: fuentes, método y límites

## Existencias de biomasa y CO₂ almacenado por territorio
- **Territorios:** todos los del maestro de DeltaX-MRV (`DeltaX-Master-Cooperatives.json` y `DeltaX-Master-Geometries.json`). Ninguna superficie, coordenada ni lista de territorios está escrita en el programa. Cada serie guarda la huella SHA-256 de la geometría usada; la página avisa cuando el maestro cambia después del cálculo.
- **Imágenes:** Copernicus Sentinel-2 L2A Colección 1, archivo público Earth Search, píxel de 10 m.
- **Modelo SQL056 v2:** biomasa aérea (t/ha) = (NDVI − 0,2) × 80; carbono = 0,47 × biomasa; CO₂ almacenado = carbono × 44/12.
- **Selección:** clases SCL 4 y 5, NDVI no negativo y al menos 70 % de cobertura válida. En cada grupo de parcelas cercanas se usa la última escena del mes que cumple; las parcelas de un territorio pueden tener fechas distintas dentro del mes.
- **Variación mensual:** solo sobre la superficie válida común a los dos meses. Las toneladas de meses con distinta cobertura no se restan.
- **Programa:** [`engine/territorial_stock.py`](https://github.com/CarlosVargasM/DeltaX-EarthEngine/blob/main/engine/territorial_stock.py). Comprobación independiente en Google Earth Engine: [`pilots/gee_territory_check.py`](https://github.com/CarlosVargasM/DeltaX-EarthEngine/blob/main/pilots/gee_territory_check.py).

## Estimaciones independientes
- **Mapa anual de la ESA** (CCI Biomass v7.0, unos 100 m): biomasa leñosa de 2015 a 2024 en los 28 territorios, con su desviación. Lo calcula DeltaX-MRV en `data/esa-biomass/territories.json`.
- **LiDAR aéreo**: altura del dosel del Parque Natural Metropolitano (26-05-2023) convertida en biomasa con una ecuación publicada para bosque tropical de Costa Rica ([Taylor y otros, 2015](https://doi.org/10.1371/journal.pone.0126748)), en `data/lidar-biomass/territories.json` de DeltaX-MRV.
- **Láser GEDI de la NASA** (L4A versión 2.1, puntos de unos 25 m de 2019 a 2025; la versión 3 no se usa porque [la NASA avisó de un error](https://forum.earthdata.nasa.gov/viewtopic.php?t=8261) en los bosques de la región que incluye Centroamérica): mediana y media de los puntos medidos dentro de cada territorio, en `data/gedi-biomass/territories.json` de DeltaX-MRV. Describe los puntos que cruzó el láser, no todo el territorio. Una sola pasada puede traer valores extremos (hasta 1.106 t/ha en El Sunza), por eso se da también la mediana.
- **Resultado del contraste**: en el bosque de Panamá el modelo por NDVI da unas 42 t/ha (mayo de 2023), el LiDAR 99 ± 36 y la ESA 138 ± 105 en la misma superficie medida; GEDI da una mediana de 122 en 41 puntos de todo el parque. En las cooperativas el modelo suele quedar por encima de la ESA. El modelo por NDVI se satura en bosque y confunde follaje de cultivo con madera.

### Qué datos de campo necesita cada estimación
| Resultado | ¿Exige medición de campo? | Alternativa utilizada |
|---|---|---|
| Existencia de biomasa y CO₂ por territorio | No | Mapa ESA, modelo por NDVI, LiDAR con ecuación publicada |
| Altura de árboles | No | LiDAR aéreo, CHMv2, ICESat-2 ATL08 y GEDI donde existan pasadas |
| Propiedades del suelo | No | SoilGrids, con intervalo del 90 % |
| Cambio anual de biomasa | No para estimarlo | Diferencia entre mapas anuales; solo se afirma si supera su incertidumbre |
| Calibración local del modelo | Sí | Inventario de parcelas; mientras no exista se publica la incertidumbre |
| Créditos de carbono verificados | Sí | La exige la norma elegida (Verra, Gold Standard) |

## Límites
- Es una estimación exploratoria de existencias. El modelo es lineal, depende solo del NDVI y no tiene calibración local con parcelas de campo.
- Una variación del NDVI puede deberse a la estación, la humedad, la cosecha o la nubosidad residual. No es captura ni emisión de CO₂, y no es un crédito de carbono.
- Los polígonos cooperativos son parcelas agrícolas candidatas (FTW 2025), aprobadas como ámbito de trabajo; no son límites legales.
- Un mes sin escena válida queda sin dato. No se rellena ni se interpola.

## Catálogo
[Google Earth Engine](https://developers.google.com/earth-engine/datasets/). La presencia de un conjunto en el catálogo no garantiza píxeles válidos en un territorio.
