"""Read WGS84 GeoJSON envelopes for the existing rectangular queries."""

import json
import math


def _geometry(document):
    if not isinstance(document, dict):
        raise ValueError("Se esperaba un objeto GeoJSON.")
    if "crs" in document:
        raise ValueError("Exporta el GeoJSON en WGS84 sin una proyección personalizada.")
    kind = document.get("type")
    if kind == "FeatureCollection":
        features = document.get("features")
        if not isinstance(features, list) or any(
            not isinstance(feature, dict) or feature.get("type") != "Feature" for feature in features
        ):
            raise ValueError("Colección de entidades GeoJSON inválida.")
        for feature in features:
            yield from _geometry(feature)
    elif kind == "Feature":
        geometry = document.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") not in ("Polygon", "MultiPolygon"):
            raise ValueError("Cada entidad debe contener un polígono.")
        yield from _geometry(geometry)
    elif kind in ("Polygon", "MultiPolygon"):
        coordinates = document.get("coordinates")
        polygons = [coordinates] if kind == "Polygon" else coordinates
        if not isinstance(polygons, list) or not polygons:
            raise ValueError("No se encontraron polígonos.")
        for polygon in polygons:
            if not isinstance(polygon, list) or not polygon:
                raise ValueError("Polígono GeoJSON inválido.")
            for ring in polygon:
                if not isinstance(ring, list) or len(ring) < 4 or ring[0] != ring[-1]:
                    raise ValueError("Los anillos de los polígonos deben estar cerrados.")
                for position in ring:
                    if not isinstance(position, list) or len(position) < 2:
                        raise ValueError("Posición GeoJSON inválida.")
                    lon, lat = position[:2]
                    if (
                        type(lon) not in (int, float)
                        or type(lat) not in (int, float)
                        or not -180 <= lon <= 180
                        or not -90 <= lat <= 90
                    ):
                        raise ValueError("Coordenadas fuera del intervalo WGS84.")
                    yield lon, lat
    else:
        raise ValueError("Usa Polygon, MultiPolygon o una colección de polígonos.")


def geojson_bounds(content):
    if len(content) > 5_000_000:
        raise ValueError("El GeoJSON supera 5 MB.")
    try:
        document = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
        raise ValueError("No se pudo leer el GeoJSON.") from error
    west = south = math.inf
    east = north = -math.inf
    for lon, lat in _geometry(document):
        west, south = min(west, lon), min(south, lat)
        east, north = max(east, lon), max(north, lat)
    if not west < east or not south < north or east - west >= 180:
        raise ValueError("La extensión del GeoJSON está vacía, es degenerada o cruza el antimeridiano.")
    return [west, south, east, north]
