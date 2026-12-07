"""Shared area inputs for Earth Engine pages."""

import streamlit as st

from engine.territory import geojson_bounds


def area_inputs():
    geometry = st.file_uploader(
        "Área de interés GeoJSON (opcional)",
        type=["geojson", "json"],
        help="Si se adjunta un archivo, se consulta su rectángulo envolvente WGS84.",
    )
    columns = st.columns(4)
    manual = [
        column.number_input(label, value=None, format="%.6f")
        for column, label in zip(columns, ("Oeste", "Sur", "Este", "Norte"))
    ]
    return geometry, manual


def confirm_area(geometry, manual):
    if geometry is None:
        if any(value is None for value in manual):
            raise ValueError("Completa las cuatro coordenadas o adjunta un GeoJSON.")
        return manual
    bounds = geojson_bounds(geometry.getvalue())
    st.caption("Rectángulo de consulta WGS84 · " + ", ".join(f"{value:.6f}" for value in bounds))
    return bounds
