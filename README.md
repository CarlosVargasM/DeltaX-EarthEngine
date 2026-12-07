# DeltaX-EarthEngine
Independent satellite data acquisition, geospatial processing and Earth observation engine.

Los formularios de observaciones, disponibilidad mensual y relieve aceptan un GeoJSON WGS84 con polígonos, por ejemplo los límites de una parcela. El archivo toma precedencia sobre las cuatro coordenadas y se consulta su rectángulo envolvente. La autorización de Earth Engine sigue siendo necesaria para recuperar observaciones.
