"""Local catalog interface; no credentials or satellite downloads required."""
import json
import os
from datetime import date
from engine.query import initialize, search, validate
import streamlit as st
from engine.catalog import providers, datasets, describe

st.set_page_config(page_title="DeltaX EarthEngine | Catálogo", layout="wide")
st.title("DeltaX EarthEngine")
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
                try:
                    if any(x is None for x in bounds):
                        raise ValueError("Completa las cuatro coordenadas")
                    validate(data["id"], bounds, start.isoformat(), end.isoformat(), limit)
                    with st.spinner("Consultando observaciones reales…"):
                        result = search(initialize(os.environ.get("GEE_PROJECT_ID")), data["id"], bounds, start.isoformat(), end.isoformat(), limit)
                    st.metric("Observaciones que intersectan el área", result["total"])
                    st.caption(result["note"])
                    if result["truncated"]:
                        st.warning("Listado parcial por el límite seleccionado.")
                    st.dataframe(result["observations"], hide_index=True)
                    st.download_button("Descargar observaciones", json.dumps(result, ensure_ascii=False, indent=2), file_name="observations.json")
                except Exception as exc:
                    st.error("Consulta no completada. Revisa las coordenadas, las fechas y la autorización del servidor.")
        else:
            st.caption("La consulta por fecha y territorio está habilitada inicialmente para colecciones de imágenes.")
except Exception as exc:
    st.error(f"No se pudo completar la consulta oficial: {exc}")
    st.caption("No se sustituye información faltante por datos simulados.")
