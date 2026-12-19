# CHMv2 Panamá — archivo central permanente

Meta/WRI CHMv2, CC BY 4.0, fuente pública: https://registry.opendata.aws/dataforgood-fb-forestsv2/. Tesela nativa `0322211321`. Se conserva sin remuestreo ni redondeo adicional cada registro de altura y validez de los tres polígonos operacionales PA-PNM-01, PA-ANCON-01 y PA-BIOMUSEO-01. Los límites legales no están certificados. Fecha de adquisición no disponible.

Esta partición SQL es una copia lógica sin pérdidas del SQLite numérico ya recuperado; no se volvió a solicitar información al proveedor. La representación comprimida preserva las claves de píxel, valores, máscara, geometría, metadatos y registro de progreso. No contiene el resto de la tesela global; el artefacto GeoTIFF original permanece en el archivo de la recuperación histórica.

Consumidores: obtener esta carpeta y `scripts/chmv2_panama_archive.py` de la rama principal de EarthEngine, y ejecutar:

```sh
python scripts/chmv2_panama_archive.py restore data/chmv2/panama /ruta/canopy-panama.sqlite
```

Se verifica SHA-256 por parte, del archivo comprimido y de todas las filas lógicas reconstruidas, integridad SQLite y cobertura por polígono. El SQLite reconstruido es compatible con los motores existentes de TreeIntelligence. No hay dependencia de ejecuciones ni artefactos temporales.
