# DeltaX — geometrías FTW y registro de coordenadas
## Mejora v1.2 — 12 de diciembre de 2026
El motor canónico reside en DeltaX-MRV. El procedimiento evalúa combinaciones de parcelas completas de Fields of the World 2e (2025), con 76 radios de 100 m a 50 km y tolerancia de superficie del 1 %, verificando el área por unión geométrica LAEA. Conserva los resultados dentro de tolerancia y las versiones anteriores. La ejecución 49039917424 obtuvo 24/25 dentro del 1 %; Mazatepeque permanece fuera y hay 16 pares con parcelas compartidas. Son geometrías candidatas: no acreditan propiedad, delimitación ni exclusividad.
## Contrato de lectura común
- [Maestro de cooperativas](https://github.com/CarlosVargasM/DeltaX-MRV/blob/main/engine/DeltaX-Master-Cooperatives.json): ID, superficie registrada y coordenadas originales `reference`. El campo `coordinate_references` incorpora una referencia adicional FTW identificada por `ftw_candidate_geometry_reference_only`. No sustituye la coordenada de origen.
- [Maestro de geometrías](https://github.com/CarlosVargasM/DeltaX-MRV/blob/main/engine/DeltaX-Master-Geometries.json): vincular por ID, verificar SHA-256 del GeoJSON tras Base64/GZIP; distinguir `within_tolerance` de la validez geométrica. No sumar áreas compartidas como territorio único.
- [Motor y SQL](https://github.com/CarlosVargasM/DeltaX-MRV/blob/main/docs/ftw-master-geometries.md): metodología, parámetros, registro de coordenadas y respaldos centralizados. No se deben mantener copias independientes de los maestros.
- [Evidencia de optimización](https://github.com/CarlosVargasM/DeltaX-MRV/actions/runs/49039917424).
Esta documentación no modifica el motor local ni autoriza el cálculo de carbono sobre geometrías candidatas.
