@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Instala Python 3.12 para Windows antes de continuar.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
if not defined GEE_PROJECT_ID (
  set /p GEE_PROJECT_ID=Proyecto Google Cloud autorizado para Earth Engine: 
)
if not defined GEE_PROJECT_ID goto error
echo Si no tienes ADC configurado, ejecuta gcloud auth application-default login.
".venv\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.headless false
exit /b %errorlevel%
:error
echo No se pudo iniciar. Consulta docs\publicacion.md.
pause
exit /b 1
