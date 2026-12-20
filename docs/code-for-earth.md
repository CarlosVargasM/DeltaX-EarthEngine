# Code for Earth: GeoBridge
Adaptador opcional de descubrimiento, sin descarga de imágenes ni datos. MIT; dependencia PyPI 0.1.16 (alfa); API contrastada con código GitHub, ejecución local con doble de prueba y ejecución real en GitHub Actions con la rueda PyPI 0.1.16 verificada por SHA-256; 44 resultados para temperature en C3S. [Evidencia CI](https://github.com/CarlosVargasM/DeltaX-EarthEngine/actions/runs/50645475138).

`python -m unittest test_copernicus_discovery -v`

`python -m pip install -r requirements-geobridge.txt`

`python -m engine.copernicus_discovery temperature --service c3s`

No modifica MRV, EarthEngine STAC, calendario ni credenciales. [Evaluación histórica central](https://github.com/CarlosVargasM/DeltaX-ClimateIntelligence/blob/main/docs/code-for-earth-2019-2026.md).
