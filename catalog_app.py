"""Local catalog interface; no credentials or satellite downloads required."""
import json
import os
from datetime import date
from engine.query import initialize, search as search_images, validate
from engine.preview import render
from engine.statistics import summarize
from engine.geotiff import export as export_tiff
import streamlit as st
from engine.catalog import providers, datasets, describe

st.set_page_config(page_title="DeltaX EarthEngine | Catálogo", layout="wide")
st.title("DeltaX EarthEngine")
st.caption("Accede al módulo 3D desde el menú de navegación.")
st.caption("Explorador general de datos de Google Earth Engine")
st.info("La cobertura y las fechas del catálogo no garantizan observaciones válidas en un territorio. No se calculan indicadores ambientales en este módulo.")

@st.cache_data(ttl=3600, show_spinner=False)
def source_list():
    return providers()

@st.cache_data(ttl=3600, show_spinner=False)
def collection_list(source):
    return datasets(source)

@st.cache_data(ttl=3600, show_spinner=False)
def metadata(url):
    return describe(url)

try:
    source = st.selectbox("Grupo del catálogo", [name for name, _ in source_list()], index=None, placeholder="Selecciona un grupo")
    if source is None:
        st.stop()
    with st.spinner("Consultando metadatos oficiales…"):
        rows = collection_list(source)
    search = st.text_input("Buscar por nombre, identificador o tipo").casefold()
    types = sorted(set(r["type"] for r in rows))
    selected_types = st.multiselect("Tipo de datos", types, default=types)
    filtered = [r for r in rows if r["type"] in selected_types and search in json.dumps(r, ensure_ascii=False).casefold()]
    st.metric("Conjuntos encontrados", len(filtered))
    st.dataframe([{k:v for k,v in r.items() if k != "metadata_url"} for r in filtered], hide_index=True, use_container_width=True)
    choice = st.selectbox("Consultar detalle", filtered, format_func=lambda r: r["id"], index=None)
    if choice:
        data = metadata(choice["metadata_url"])
        st.subheader(data["title"] or data["id"])
        st.code(data["id"], language=None)
        st.write(data["description"] or "Sin descripción declarada")
        st.write("Tipo:", data["type"])
        st.write("Extensión espacial y temporal:")
        st.json(data["extent"] or {})
        st.write("Proveedores y condiciones de uso:")
        st.json(data["providers"] or [])
        st.write(data["license"] or "Licencia no declarada")
        st.write(data["terms"] or "Consultar condiciones originales")
        if data["bands"]:
            st.subheader("Bandas y propiedades")
            st.dataframe(data["bands"], hide_index=True, use_container_width=True)
        else:
            st.caption("Sin bandas declaradas en este registro; puede ser un conjunto vectorial.")
        st.link_button("Metadatos originales", data["metadata_url"])
        st.download_button("Descargar ficha JSON", json.dumps(data, ensure_ascii=False, indent=2), file_name="dataset-metadata.json", mime="application/json")
        if data["type"] == "image_collection":
            st.subheader("Consulta de observaciones reales")
            with st.form("territory_query"):
                st.caption("Rectángulo WGS84; introduce las cuatro coordenadas. No representa por sí mismo una finca.")
                cols = st.columns(4)
                bounds = [col.number_input(label, value=None, format="%.6f") for col,label in zip(cols,["Oeste","Sur","Este","Norte"])]
                dates = st.columns(2)
                start = dates[0].date_input("Inicio", value=date.today().replace(day=1))
                end = dates[1].date_input("Fin", value=date.today())
                limit = st.number_input("Máximo de observaciones", min_value=1, max_value=100, value=50)
                submitted = st.form_submit_button("Consultar Google Earth Engine")
            if submitted:
                st.session_state.pop("territory_result", None)
                st.session_state.pop("preview_result", None)
                st.session_state.pop("band_stats", None)
                st.session_state.pop("tiff_result", None)
                try:
                    if any(x is None for x in bounds):
                        raise ValueError("Completa las cuatro coordenadas")
                    validate(data["id"], bounds, start.isoformat(), end.isoformat(), limit)
                    with st.spinner("Consultando observaciones reales…"):
                        result = search_images(initialize(os.environ.get("GEE_PROJECT_ID")), data["id"], bounds, start.isoformat(), end.isoformat(), limit)
                    st.session_state["territory_result"] = result
                except Exception:
                    st.error("Consulta no completada. Revisa las coordenadas, las fechas y la autorización del servidor.")
            result = st.session_state.get("territory_result")
            if result and result["dataset"] == data["id"]:
                st.metric("Observaciones que intersectan el área", result["total"])
                st.caption(result["note"])
                if result["truncated"]:
                    st.warning("Listado parcial por el límite seleccionado.")
                st.dataframe(result["observations"], hide_index=True)
                st.download_button("Descargar observaciones", json.dumps(result, ensure_ascii=False, indent=2), file_name="observations.json")
                available = [r for r in result["observations"] if r["id"] and r["id"].startswith(data["id"]+"/") and r["bands"]]
                if available:
                    st.subheader("Vista previa satelital")
                    scene = st.selectbox("Escena", available, format_func=lambda r: r["id"])
                    natural = ["B4","B3","B2"] if all(b in scene["bands"] for b in ["B4","B3","B2"]) else [scene["bands"][0]]
                    with st.form("preview_"+scene["id"]):
                        selected = st.multiselect("Una banda (gris) o tres (RGB en el orden seleccionado)", scene["bands"], default=natural, max_selections=3)
                        low = st.number_input("Mínimo visual", value=0.0)
                        high = st.number_input("Máximo visual", value=3000.0 if data["id"]=="COPERNICUS/S2_SR_HARMONIZED" else 1.0)
                        st.caption("Ajuste visual, no umbral científico ni medición.")
                        preview = st.form_submit_button("Generar imagen real")
                    key = (scene["id"], tuple(result["bounds_wgs84"]), tuple(selected),low,high)
                    if preview:
                        st.session_state.pop("preview_result",None)
                        try:
                            with st.spinner("Renderizando con Earth Engine…"):
                                png = render(initialize(os.environ.get("GEE_PROJECT_ID")),data["id"],scene["id"],result["bounds_wgs84"],selected,low,high)
                            st.session_state["preview_result"] = (key,png)
                        except Exception:
                            st.error("No se pudo renderizar. Revisa las bandas, los valores visuales y la autorización.")
                    stored = st.session_state.get("preview_result")
                    if stored and stored[0]==key:
                        st.image(stored[1],caption=scene["id"])
                        st.download_button("Descargar PNG",stored[1],file_name="satellite-preview.png",mime="image/png")
                    st.subheader("Estadísticas descriptivas de bandas")
                    with st.form("statistics_"+scene["id"]):
                        stats_bands = st.multiselect("Bandas para analizar", scene["bands"], default=[scene["bands"][0]], max_selections=10)
                        scale = st.number_input("Escala de análisis (metros)", min_value=1, max_value=100000, value=30)
                        st.caption("Valores almacenados y máscara nativa del producto; no son indicadores ambientales.")
                        run_stats = st.form_submit_button("Calcular estadísticas")
                    stat_key = (scene["id"],tuple(result["bounds_wgs84"]),tuple(stats_bands),scale)
                    if run_stats:
                        st.session_state.pop("band_stats",None)
                        try:
                            with st.spinner("Calculando con Google Earth Engine…"):
                                summary = summarize(initialize(os.environ.get("GEE_PROJECT_ID")),data["id"],scene["id"],result["bounds_wgs84"],stats_bands,scale)
                            st.session_state["band_stats"] = (stat_key,summary)
                        except Exception:
                            st.error("No se completó el análisis. Revisa bandas, permisos, escala y límite de píxeles.")
                    saved = st.session_state.get("band_stats")
                    if saved and saved[0] == stat_key:
                        st.dataframe(saved[1]["statistics"],hide_index=True)
                        st.caption(saved[1]["note"])
                        st.download_button("Descargar estadísticas JSON",json.dumps(saved[1],ensure_ascii=False,indent=2),file_name="band-statistics.json")
                    st.subheader("Exportación georreferenciada")
                    with st.form("geotiff_"+scene["id"]):
                        export_bands = st.multiselect("Bandas GeoTIFF",scene["bands"],default=[scene["bands"][0]],max_selections=8)
                        export_scale = st.number_input("Resolución de exportación (m)",min_value=1,max_value=100000,value=30)
                        st.caption("CRS métrico seleccionado automáticamente; descarga pequeña, no garantiza cuadrícula nativa.")
                        run_export = st.form_submit_button("Preparar GeoTIFF")
                    export_key = (scene["id"],tuple(result["bounds_wgs84"]),tuple(export_bands),export_scale)
                    if run_export:
                        st.session_state.pop("tiff_result",None)
                        try:
                            with st.spinner("Descargando datos georreferenciados…"):
                                tiff = export_tiff(initialize(os.environ.get("GEE_PROJECT_ID")),data["id"],scene["id"],result["bounds_wgs84"],export_bands,export_scale)
                            st.session_state["tiff_result"]=(export_key,tiff)
                        except Exception:
                            st.error("Exportación no completada. Revisa escala, bandas, tamaño y permisos.")
                    stored_tiff=st.session_state.get("tiff_result")
                    if stored_tiff and stored_tiff[0]==export_key:
                        st.download_button("Descargar GeoTIFF",stored_tiff[1],file_name="satellite-data.tif",mime="image/tiff")
        else:
            st.caption("La consulta por fecha y territorio está habilitada inicialmente para colecciones de imágenes.")
except Exception as exc:
    st.error(f"No se pudo completar la consulta oficial: {exc}")
    st.caption("No se sustituye información faltante por datos simulados.")
