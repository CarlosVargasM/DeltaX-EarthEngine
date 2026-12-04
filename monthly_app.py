import os,json
from datetime import date
import streamlit as st
from engine.query import initialize
from engine.monthly import counts
st.title("Disponibilidad mensual")
st.caption("Consulta general de colecciones públicas. Una escena que intersecta el área no garantiza píxeles válidos.")
with st.form("monthly"):
    dataset=st.text_input("Identificador de colección",value="COPERNICUS/S2_SR_HARMONIZED")
    cols=st.columns(4)
    bounds=[c.number_input(label,value=None,format="%.6f") for c,label in zip(cols,["Oeste","Sur","Este","Norte"])]
    start=st.date_input("Inicio",value=date.today().replace(month=1,day=1))
    end=st.date_input("Fin",value=date.today())
    submit=st.form_submit_button("Consultar disponibilidad")
if submit:
    st.session_state.pop("monthly_counts",None)
    try:
        if any(v is None for v in bounds):raise ValueError("Faltan coordenadas")
        with st.spinner("Consultando Earth Engine…"):
            st.session_state["monthly_counts"]=counts(initialize(os.environ.get("GEE_PROJECT_ID")),dataset,bounds,start.isoformat(),end.isoformat())
    except Exception:
        st.error("No se completó la consulta; verifica región, período, colección y acceso.")
if "monthly_counts" in st.session_state:
    import pandas as pd
    frame=pd.DataFrame(st.session_state["monthly_counts"])
    st.dataframe(frame,hide_index=True)
    if not frame.empty:
        st.bar_chart(frame,x="month",y="scenes")
        st.download_button("Descargar CSV",frame.to_csv(index=False),file_name="monthly-scenes.csv",mime="text/csv")
