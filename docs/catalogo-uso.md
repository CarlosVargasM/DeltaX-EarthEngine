# Explorador del catálogo — ejecución local
Desde esta rama, con Python 3.12:
```sh
python -m pip install -r requirements-catalog.txt
python -m streamlit run catalog_app.py
```
Modo consola (sin dependencias externas):
```sh
python -m engine.catalog providers
python -m engine.catalog datasets COPERNICUS --search sentinel
python -m engine.catalog describe https://storage.googleapis.com/earthengine-stac/catalog/COPERNICUS/COPERNICUS_S2_SR_HARMONIZED.json
python -m unittest discover -s tests -v
```
El catálogo se consulta en vivo, por grupo seleccionado; se limita el recorrido a 2000 documentos y se reportan errores. Las pruebas unitarias usan fixtures sintéticos exclusivamente. No se ha desplegado un servidor web ni se publican datos de fincas. Esta interfaz no ejecuta aún consultas autenticadas de imágenes; esas consultas se incorporarán en la siguiente etapa. La conexión autenticada existente en main se conserva intacta.
