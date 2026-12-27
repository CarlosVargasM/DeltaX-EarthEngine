# Puente geoespacial EarthEngine — 27-12-2026

Rama aislada basada en `02ef64d432fefc418aec1e788b04ae986503146a`. MRV conserva su motor y SQL; EarthEngine conserva los suyos. No se altera GEE, consultas existentes, maestro, cuotas, workflows, ni bases. Los centrales no estaban accesibles; no se hizo adquisición productiva ni se añadió ninguna observación a SQL. 

`engine/geospatial_source_bridge.py` carga únicamente un checkout MRV local explícito, con hashes del conjunto de módulos revisados, y reutiliza su descubrimiento Earth Search Sentinel-2, lectores numéricos nativos STAC/COG (MPC Landsat y Copernicus GLO-30), HDF5 GEDI/ICESat/NISAR, inventario SQL y demás fuentes candidatas. No importa código de una URL ni crea una base alternativa. La revisión de MRV debe incluir los archivos de su rama de integración, no solo el main. Si cambia algún módulo, se requiere revisar y renovar el manifiesto. No fija países ni geometrías; el master se pasa explícitamente y sus huellas se comprueban.

```sh
python engine/geospatial_source_bridge.py --mrv-root /ruta/MRV-revisado --master-root /ruta/maestro-MRV --territory all --source s2_earthsearch --catalog-only
DELTAX_MRV_REVIEWED_CHECKOUT=/ruta/MRV-revisado python -m unittest discover -s tests -p test_geospatial_source_bridge.py -v
```

El bridge no introduce escritores productivos. El entorno virtual debe disponer de las dependencias opcionales MRV (requirements-geospatial.txt). La prueba real consultó el catálogo en PA-BIOMUSEO-01 y obtuvo un ID SAFE de Sentinel-2, documentado en `geospatial-bridge-evidence.jsonl`; no repitió la lectura numérica del mismo COG. Las 4 pruebas unitarias pasan (ver `geospatial-bridge-tests.log`).

Consultar el informe equivalente de MRV `docs/geospatial-integration-20261227.md` y su evidencia de 2076 valores reales de cinco activos, más búsquedas y pruebas. No confundir metadatos con observaciones. La siguiente etapa es comprobar ambas bases completas, resolver deduplicación por identidades nativas, validar calidad/versiones y adaptar almacenamiento y consumo independientes. Ninguna tarea diaria modificada.
