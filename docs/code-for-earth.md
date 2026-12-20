# Code for Earth: GeoBridge
Adaptador opcional de descubrimiento, sin descarga de imágenes ni datos. MIT; dependencia PyPI 0.1.16 (alfa); API contrastada con código GitHub, ejecución local con doble de prueba y ejecución real en GitHub Actions con la rueda PyPI 0.1.16 verificada por SHA-256; 44 resultados para temperature en C3S. [Evidencia CI](https://github.com/CarlosVargasM/DeltaX-EarthEngine/actions/runs/50645475138).

`python -m unittest test_copernicus_discovery -v`

`python -m pip install -r requirements-geobridge.txt`

`python -m engine.copernicus_discovery temperature --service c3s`

No modifica MRV, EarthEngine STAC, calendario ni credenciales. [Evaluación histórica central](https://github.com/CarlosVargasM/DeltaX-ClimateIntelligence/blob/main/docs/code-for-earth-2019-2026.md).

## Code for Earth: Atlantis (agregación original, exclusivamente numérica)

[Atlantis 0.1.0rc2](https://pypi.org/project/opageo-atlantis/0.1.0rc2/), Apache-2.0, paquete preliminar fijado por SHA-256; se instala la rueda original sin dependencias de raster. Atribución: Ioannis Kalfas, Stelios Lagaras, Code for Earth ECMWF; datasets VIIRS/NOAA, MODIS/NASA y GFM/Copernicus. La función original `atlantis.layers.aggregation.aggregate_layer(..., "nanmean")` se ejecuta sobre observaciones numéricas autorizadas, sin imágenes, GDAL, acceso a credenciales ni descarga de archivos de observación.

```bash
python -m pip install numpy==2.2.6 loguru==0.7.3
python -m pip install --no-deps --only-binary=:all: --require-hashes -r requirements-atlantis.txt
python -m unittest test_atlantis_numeric -v
python -m engine.atlantis_numeric tests/fixtures/atlantis-numeric.json resultado.json
```

Entrada: contexto, sensor único, fracción explícita, fechas únicas ordenadas (máximo 90 días de ventana), celdas no solapadas ya recortadas, área de intersección conocida, un valor 0–1 o null por fecha. En modo frecuencia, una bandera binaria válida por fecha; no se promedian cocientes GFM preagregados con denominadores diferentes. Salida JSON importable en el [visor central](https://carlosvargasm.github.io/DeltaX-ClimateIntelligence/hazard-screening.html?project=EarthEngine&method=flood). Solo una fecha con fracción espacial explícita y verdaderamente recortada permite calcular hectáreas. La media temporal no es superficie inundada en un evento; una frecuencia de detección tampoco. Los datos faltantes se mantienen como null. Los datos sintéticos no son mediciones de Panamá ni de otros territorios. No se ejecuta el pipeline completo de obtención/reproyección de imágenes Atlantis; no se afirma cobertura territorial.

## ClimateSET: consulta de catálogo oficial

`python -m engine.climateset_catalogue` consulta únicamente las colecciones STAC públicas y paginadas del [CDS API documentado](https://cds.climate.copernicus.eu/api/catalogue/v1/docs), sin credenciales ni imágenes. Coincidencias se registran como candidatas, no como conjunto de datos autorizado ni integración validada. La falta de coincidencia se distingue de error de conexión o catálogo incompleto. Acción manual disponible en GitHub Actions, sin añadir una tarea periódica o descarga. El identificador y especificaciones técnicas deben confirmarse antes de conectar una adquisición. [Estado comunicado por ECMWF](https://forum.ecmwf.int/t/climateset-a-new-c3s-tool-for-climate-hazard-screening/15738).
