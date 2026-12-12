import json,os
import streamlit as st
from engine.query import initialize
from engine.territorial_bundle import bundle
st.title("Capas territoriales por polígono")
st.caption("Catálogo GEE: reutiliza IDs de colección, escena y bandas del explorador existente. No sustituye MRV.")
st.link_button("Catálogo oficial", "https://developers.google.com/earth-engine/datasets")
aoi=st.file_uploader("Polígono GeoJSON",type=["geojson","json"])
config=st.file_uploader("Configuración JSON de capas",type=["json"])
st.code('[{"dataset":"COPERNICUS/S2_SR_HARMONIZED","image_id":"ID completo de escena","metadata_url":"URL STAC oficial del catálogo","bands":["B4","B3","B2"],"scale":10,"display_min":0,"display_max":3000}]',language="json")
st.caption("Ejemplo de estructura, no escena ni rango prescrito. Define escala y rango de visualización según la fuente.")
if st.button("Procesar capas",disabled=not(aoi and config)):
    st.session_state.pop("territorial_bundle",None)
    try:
        output,report=bundle(initialize(os.environ.get("GEE_PROJECT_ID")),json.load(aoi),json.load(config))
        st.session_state["territorial_bundle"]=(output,report)
    except Exception as e:st.error(str(e))
if "territorial_bundle" in st.session_state:
    output,report=st.session_state["territorial_bundle"]
    st.json(report)
    st.download_button("ZIP: GeoTIFF, PNG, PGW, PRJ y estadísticas",output,"territorial.zip","application/zip")
