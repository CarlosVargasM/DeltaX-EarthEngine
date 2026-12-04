import streamlit as st
# Each existing page sets its own page configuration.
pages=[st.Page("catalog_app.py",title="Catálogo y análisis",default=True),st.Page("terrain_app.py",title="Relieve y LiDAR")]
st.navigation(pages).run()
