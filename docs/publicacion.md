# DeltaX EarthEngine — interfaz v1
Punto de entrada: app.py (Streamlit). Catálogo oficial, consulta de escenas, disponibilidad mensual, visualización PNG, estadísticas de bandas, exportación GeoTIFF y relieve/LiDAR. El piloto independiente San Carlos Dos confirmó adquisición y cálculo con GEE; no implica certificación del modelo ni integración con DeltaX-MRV.

## Uso local autorizado
1. Clonar este repositorio y entrar a su carpeta.
2. Instalar Python 3.12 y Google Cloud CLI. Ejecutar python -m pip install -r requirements.txt.
3. En un entorno autorizado, ejecutar gcloud auth application-default login con acceso a Earth Engine y definir GEE_PROJECT_ID con el proyecto habilitado para el usuario.
4. Ejecutar python -m streamlit run app.py; abrir http://127.0.0.1:8501.
No almacenar tokens ni credenciales en GitHub. No compartir el puerto públicamente.

## Publicación remota
GitHub Pages no ejecuta un servidor Python. Se requiere alojamiento con backend, autorización GEE en tiempo de ejecución, acceso restringido, límites de recursos y confirmación de modalidad/licencias y costes. La identidad federada de GitHub Actions solo autoriza ejecuciones de GitHub; no proporciona credenciales a un servidor externo. No activar facturación, crear claves permanentes ni exponer el backend sin aprobación. La publicación del código en main no equivale a desplegar la aplicación en internet.
