import streamlit as st
st.set_page_config(page_title="DeltaX EarthEngine",layout="wide")
pages=[st.Page("catalog_app.py",title="Catálogo y análisis",default=True),st.Page("monthly_app.py",title="Disponibilidad mensual"),st.Page("terrain_app.py",title="Relieve y LiDAR"),st.Page("territorial_app.py",title="Capas territoriales")]
st.navigation(pages).run()
