# DeltaX-EarthEngine — alcance inicial
Google Earth Engine es el proveedor central de datos y procesamiento; no se crean conexiones independientes a agencias. El acceso autenticado desde main se verificó en la ejecución 47375861990.

## Inventario y no duplicación
Referencias revisadas: [interfaz MRV](https://github.com/CarlosVargasM/DeltaX-MRV/blob/mrv-superficies-territoriales/index.html), [motor](https://github.com/CarlosVargasM/DeltaX-MRV/blob/mrv-superficies-territoriales/engine/mrv.js), [README](https://github.com/CarlosVargasM/DeltaX-MRV/blob/mrv-superficies-territoriales/README.md).
- MRV ya ofrece mapa, coordenadas, superficies, búsqueda Sentinel-2, importación de históricos e índices. No se replica este panel.
- MRV incluye módulos de cultivos, biomasa, GEDI, controles y fórmulas; su existencia no acredita validación científica ni integración de todos los componentes.
- EarthEngine añade descubrimiento general de conjuntos de datos (imágenes, colecciones, tablas), bandas, fechas, extensión, proveedores y condiciones de uso.
- Posteriormente: consultas generales por región y período, visualización de capas, operaciones configurables y exportación. MRV conserva sus metodologías específicas.

## Fuente
Catálogo STAC oficial: https://storage.googleapis.com/earthengine-stac/catalog/catalog.json
Documentación: https://developers.google.com/earth-engine/faq
La extensión declarada no demuestra presencia de observaciones en un punto ni calidad de píxeles. No descargar todo el archivo satelital. No publicar credenciales, datos de fincas ni fórmulas propias. No modificar DeltaX-MRV. Verificar modalidad de uso GEE y licencias antes de operación comercial.
