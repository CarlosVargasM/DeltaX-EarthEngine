# Consulta general de colecciones de imágenes
Se utiliza el identificador público seleccionado del catálogo GEE, un rectángulo WGS84, fechas inclusivas y límite de resultados. La API usa filterBounds y filterDate. Se muestran identificadores, fechas UTC, bandas y nubosidad de escena si existe. Intersección de huella no implica píxeles válidos. No se inventan datos faltantes. No se aplican fórmulas ambientales.

Ejemplo local (requiere credenciales ADC autorizadas y GEE_PROJECT_ID en el entorno):
```
python -m pip install -r requirements-query.txt
python -m engine.query --dataset COPERNICUS/S2_SR_HARMONIZED --bounds -89.21 13.69 -89.19 13.71 --start 2026-11-01 --end 2026-11-30
```
La federación GitHub actual autoriza exclusivamente main; no se modifica dicha condición. Las pruebas de la rama usan mocks explícitos, no acreditan ejecución autenticada. No publicar coordenadas de fincas privadas, credenciales ni resultados sensibles. Antes de operar comercialmente verificar modalidad de uso.
Fuentes: https://developers.google.com/earth-engine/guides/ic_filtering y https://developers.google.com/earth-engine/guides/auth
