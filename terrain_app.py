"""Independent local 3D viewer for authorized Earth Engine users."""
import os
from datetime import date
import streamlit as st
import plotly.graph_objects as go
from engine.query import initialize
from engine.terrain import terrain, lidar

st.set_page_config(page_title="DeltaX EarthEngine | 3D",layout="wide")
st.title("DeltaX EarthEngine · Visualización 3D")
st.caption("Relieve SRTM y observaciones LiDAR GEDI independientes")
with st.form("terrain"):
    cols=st.columns(4)
    bounds=[c.number_input(label,value=None,format="%.6f") for c,label in zip(cols,["Oeste","Sur","Este","Norte"])]
    n=st.slider("Muestras por lado",8,40,25)
    start=st.date_input("Inicio GEDI",date(2025,1,1))
    end=st.date_input("Fin GEDI",date(2025,12,31))
    mode=st.radio("Datos",["Relieve","LiDAR"],horizontal=True)
    run=st.form_submit_button("Consultar Google Earth Engine")
if run:
    st.session_state.pop("result_3d",None)
    try:
        if any(v is None for v in bounds):
            raise ValueError("Completa las coordenadas")
        ee=initialize(os.environ.get("GEE_PROJECT_ID"))
        result=terrain(ee,bounds,n) if mode=="Relieve" else lidar(ee,bounds,start.isoformat(),end.isoformat())
        st.session_state["result_3d"]=(mode,result)
    except Exception:
        st.error("Consulta no completada. Verifica región, fechas y autorización.")
if "result_3d" in st.session_state:
    mode,r=st.session_state["result_3d"]
    if mode=="Relieve":
        st.caption("SRTM, año 2000, resolución nominal 30 m; rejilla de visualización. No representa la altura actual de cada árbol.")
        st.metric("Muestras disponibles",f'{r["valid"]}/{r["total"]}')
        if r["valid"]:
            fig=go.Figure(go.Surface(x=r["lon"],y=r["lat"],z=r["z_m"],connectgaps=False,colorscale="Earth",colorbar={"title":"m"}))
            fig.update_layout(scene={"xaxis_title":"Longitud","yaxis_title":"Latitud","zaxis_title":"Elevación (m)","aspectmode":"manual","aspectratio":{"x":1,"y":1,"z":0.5}})
            st.plotly_chart(fig,use_container_width=True)
        else:
            st.warning("Sin elevaciones disponibles")
    else:
        st.caption("GEDI RH98: altura relativa del retorno LiDAR, no altitud absoluta ni altura certificada de árboles.")
        st.write(r["scene"] or "Sin mes disponible")
        st.metric("Celdas LiDAR muestreadas",len(r["points"]))
        if r["points"]:
            p=r["points"]
            fig=go.Figure(go.Scatter3d(x=[a["lon"] for a in p],y=[a["lat"] for a in p],z=[a["rh98_m"] for a in p],mode="markers",marker={"size":4,"color":[a["rh98_m"] for a in p],"colorscale":"Viridis","colorbar":{"title":"RH98 m"}}))
            fig.update_layout(scene={"xaxis_title":"Longitud","yaxis_title":"Latitud","zaxis_title":"Altura relativa RH98 (m)"})
            st.plotly_chart(fig,use_container_width=True)
        else:
            st.warning("Sin observaciones válidas recuperadas; no se rellenan huecos.")
        st.caption(r["note"])
    st.caption("Escala vertical visual ajustada; no representa necesariamente una relación física 1:1.")
