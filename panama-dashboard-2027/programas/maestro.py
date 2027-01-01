"""Contornos exactos de las parcelas de monitoreo, leídos del maestro público de DeltaX-MRV sin cambiarlo. El tablero dibuja una versión simplificada; las superficies se calculan con esta."""
import base64,gzip,hashlib,json
from pathlib import Path
M=Path(__file__).resolve().parents[2]/'repos/_contenido/DeltaX-MRV/engine/DeltaX-Master-Geometries.json'
def parcelas(i):
    c=json.loads(M.read_text())['cooperatives'][i]; b=gzip.decompress(base64.b64decode(c['geometry_gzip'])); assert hashlib.sha256(b).hexdigest()==c['sha256']
    F=json.loads(b)['features']; assert len(F)==c['parcel_count']; return F,c
