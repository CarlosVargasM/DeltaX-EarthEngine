"""Lee los datos recuperados y los entrega en la forma que ya aceptan los motores de DeltaX. No cambia ningún motor ni base existente.
Solo usa Python; la tabla de fotones necesita además pyarrow. Ejemplos:
  python leer.py tablas                                  qué hay, con filas y columnas
  python leer.py earthengine CARPETA_NUEVA               archivos SQLite nuevos con el esquema láser de DeltaX-EarthEngine.
                                                         Para usarlos: DELTAX_EE_LIDAR_SQL_DIR=CARPETA_NUEVA y /api/satellite/lidar
  python leer.py mrv SALIDA.json                         tramos ATL08 con las claves de atl08-geosegments.json de DeltaX-MRV
  python leer.py xyz SV-15 2020-12-20 gt3l SALIDA.csv    fotones en metros UTM (x,y,z) para «Nube XYZ» de DeltaX-Territory3D
  python leer.py puntos SV-05 SALIDA.json                puntos con las claves de engine/terrain.py de DeltaX-EarthEngine: lon, lat, rh98_m, scene
Desde otro programa: from leer import filas; for f in filas('laser/gedi_huellas'): ..."""
import base64,csv,gzip,hashlib,json,math,sqlite3,sys
from urllib.request import urlopen
from collections import defaultdict
from pathlib import Path
B=Path(__file__).resolve().parents[1]/'datos/cientificos'
MAESTRO='https://raw.githubusercontent.com/CarlosVargasM/DeltaX-MRV/main/engine/DeltaX-Master-Geometries.json'
def valor(v):
    if v=='': return None
    try: return int(v) if v.lstrip('-').isdigit() and len(v)<12 else float(v)
    except ValueError: return v
TEXTO={'disparo','territorio','fecha','haz','tramo','archivo_nasa','lectura','producto'}
def filas(tabla,territorio=None):
    """Una fila por vez, como diccionario. El hueco es None; el cero es un cero medido."""
    p=B/(tabla.split('/')[-1]+'.csv'); abre=open if p.exists() else gzip.open
    with abre(p if p.exists() else str(p)+'.gz','rt',encoding='utf-8',newline='') as h:
        for f in csv.DictReader(h):
            if territorio in(None,f.get('territorio')): yield {k:(v or None) if k in TEXTO else valor(v) for k,v in f.items()}
def nuevo(p):
    p=Path(p)
    if p.exists(): raise SystemExit(f'{p} ya existe: no se reemplaza nada.')
    p.parent.mkdir(parents=True,exist_ok=True); return p
ESQUEMA="""CREATE TABLE scope(id TEXT PRIMARY KEY, geometry TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL);
CREATE TABLE granule(product TEXT,id TEXT,start TEXT,end TEXT,status TEXT NOT NULL,detail TEXT,PRIMARY KEY(product,id));
CREATE TABLE source_file(product TEXT,granule TEXT,file TEXT,sha256 TEXT,bytes INTEGER,metadata TEXT,PRIMARY KEY(product,granule,file));
CREATE TABLE native_field(product TEXT,granule TEXT,file TEXT,beam TEXT,path TEXT,dtype TEXT,shape TEXT,attributes TEXT,PRIMARY KEY(product,granule,file,beam,path));
CREATE TABLE sample(product TEXT,granule TEXT,file TEXT,beam TEXT,native_index INTEGER,subindex INTEGER,territory TEXT,lat REAL,lon REAL,delta_time REAL,payload TEXT NOT NULL,PRIMARY KEY(product,granule,file,beam,native_index,subindex,territory));
CREATE TABLE search_window(product TEXT,start TEXT,end TEXT,candidates INTEGER,status TEXT NOT NULL,PRIMARY KEY(product,start,end));
CREATE INDEX sample_territory ON sample(territory,product);"""
def territorios():
    """Contornos exactos del maestro de DeltaX-MRV, leídos en el momento y sin copiarlos."""
    o={}; q=json.loads(urlopen(MAESTRO,timeout=120).read())
    for t,c in {**q['cooperatives'],**q['additional_sites']}.items():
        if 'geometry' in c: o[t]=dict(contorno=c['geometry'],sha256=hashlib.sha256(json.dumps(c['geometry'],sort_keys=True).encode()).hexdigest()); continue   # sitios de Panamá
        b=gzip.decompress(base64.b64decode(c['geometry_gzip']))
        if hashlib.sha256(b).hexdigest()!=c['sha256']: raise ValueError('SHA-256 distinto: '+t)
        P=[]
        for f in json.loads(b)['features']: g=f['geometry']; P+=[g['coordinates']] if g['type']=='Polygon' else g['coordinates']
        o[t]=dict(contorno=dict(type='MultiPolygon',coordinates=P),sha256=c['sha256'])
    return o
def earthengine(carpeta):
    """Archivos nuevos: los de DeltaX-EarthEngine no se tocan. sha256 queda vacío porque de cada archivo se leyó solo una parte."""
    C=Path(carpeta); C.mkdir(parents=True,exist_ok=True); m=territorios(); P=[f for f in filas('laser/pasadas_leidas')]; n={}
    def abre(nombre,prod):
        d=sqlite3.connect(nuevo(C/nombre)); d.executescript(ESQUEMA); d.executemany('INSERT INTO scope VALUES(?,?,?)',[(t,json.dumps(v['contorno']),v['sha256']) for t,v in m.items()])
        for p in P:
            if p['producto'] in prod: q=prod[p['producto']]; d.execute('INSERT INTO granule VALUES(?,?,?,?,?,?)',(q,p['archivo_nasa'],p['inicio_utc'],p['inicio_utc'],'processed','lectura parcial: solo las parcelas')); d.execute('INSERT INTO source_file VALUES(?,?,?,?,?,?)',(q,p['archivo_nasa'],p['archivo_nasa'],None,int((p['archivo_MB'] or 0)*1e6),'{"lectura":"parcial"}'))
        return d
    d=abre('recuperado-additional-lidar.sqlite',{'GEDI02_A':'GEDI02_A','GEDI02_B':'GEDI02_B','ATL03':'ATL03'}); b_={p['archivo_nasa'].split('_')[2]:p['archivo_nasa'] for p in P if p['producto']=='GEDI02_B'}
    for f in filas('laser/gedi_huellas'):
        if not f['archivo_nasa']: continue   # esas huellas ya están en DeltaX-EarthEngine
        k=(f['haz'],f['fila_original'],-1,f['territorio'],f['latitud'],f['longitud'],None); a=dict(shot_number=f['disparo'],rh=[f[f'rh_{i:03d}'] for i in range(101)],quality_flag=f['quality_flag'],degrade_flag=f['degrade_flag'],sensitivity=f['sensibilidad'],solar_elevation=f['altura_del_sol'],elev_lowestmode=f['suelo_m'],elev_highestreturn=f['primer_eco_m'],digital_elevation_model=f['modelo_terreno_m'],lat_lowestmode=f['latitud'],lon_lowestmode=f['longitud'])
        d.execute('INSERT INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)',('GEDI02_A',f['archivo_nasa'],f['archivo_nasa'],*k,json.dumps(a))); n['GEDI02_A']=n.get('GEDI02_A',0)+1; g=b_.get(f['archivo_nasa'].split('_')[2])
        if f['l2b_quality_flag'] is not None and g:
            z=lambda p:[f[f'{p}_{5*i:03d}m'] for i in range(30)]; d.execute('INSERT INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)',('GEDI02_B',g,g,*k,json.dumps(dict(shot_number=f['disparo'],cover=f['cobertura'],pai=f['pai'],fhd_normal=f['fhd'],omega=f['omega'],l2b_quality_flag=f['l2b_quality_flag'],cover_z=z('cobertura'),pai_z=z('pai'),pavd_z=z('pavd'))))); n['GEDI02_B']=n.get('GEDI02_B',0)+1
    try: import pyarrow.parquet as pq
    except ImportError: pq=None; print('Sin pyarrow: se omiten los fotones.')
    if pq:
        i=defaultdict(int)
        for lote in pq.ParquetFile(B/'icesat2_fotones.parquet').iter_batches():
            for f in lote.to_pylist(): g=f['archivo_nasa']; k=(g,f['haz'],f['territorio']); i[k]+=1; d.execute('INSERT INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)',('ATL03',g,g,f['haz'],i[k],-1,f['territorio'],f['latitud'],f['longitud'],None,json.dumps(dict(h_ph=round(f['altura_elipsoide_m'],2),lat_ph=f['latitud'],lon_ph=f['longitud'],signal_conf_ph=[f['confianza']])))); n['ATL03']=n.get('ATL03',0)+1
    d.commit(); d.close(); d=abre('recuperado-ATL08_V7.sqlite',{'ATL08':'ATL08_V7'}); H={f['tramo']:f for f in filas('laser/icesat2_tramos_100m')}
    for f in filas('laser/icesat2_tramos_20m'):
        h=H[f['tramo']]; g=h['archivo_nasa']
        if g: d.execute('INSERT INTO sample VALUES(?,?,?,?,?,?,?,?,?,?,?)',('ATL08_V7',g,g,f['haz'],h['fila_original'],f['orden'],f['territorio'],f['latitud'],f['longitud'],None,json.dumps({'canopy/h_canopy_20m':f['altura_vegetacion_m'],'terrain/h_te_best_fit_20m':f['suelo_m'],'layer_flag':h['layer_flag'],'msw_flag':h['msw_flag'],'canopy/can_quality_score':h['nota_copa'],'terrain/te_quality_score':h['nota_suelo'],'canopy/h_canopy_uncertainty':h['altura_incertidumbre_m'],'cumple_calidad':f['cumple_calidad']}))); n['ATL08_V7']=n.get('ATL08_V7',0)+1
    d.commit(); d.close(); print(n); return n
def mrv(salida):
    H={f['tramo']:f for f in filas('laser/icesat2_tramos_100m')}; L=[]
    for f in filas('laser/icesat2_tramos_20m'):
        h=H[f['tramo']]; L.append(dict(file=h['archivo_nasa'],beam=f['haz'],parent_index=h['fila_original'],geosegment_index=f['orden'],lat=f['latitud'],lon=f['longitud'],territory=f['territorio'],height_m=f['altura_vegetacion_m'],parent_100m={'layer_flag':h['layer_flag'],'msw_flag':h['msw_flag'],'canopy/can_quality_score':h['nota_copa'],'terrain/te_quality_score':h['nota_suelo'],'canopy/h_canopy_uncertainty':h['altura_incertidumbre_m'],'night_flag':h['noche'],'canopy/n_ca_photons':h['fotones_copa'],'terrain/n_te_photons':h['fotones_suelo']},status='preliminary_candidate' if f['cumple_calidad'] else 'excluded',verified_height_m=None,verified_biomass_t=None))
    nuevo(salida).write_text(json.dumps(dict(product='ATL08 V7',native_along_track_m=20,rows=L),ensure_ascii=False),encoding='utf-8'); print(len(L),'tramos'); return L
def utm(lat,lon):
    """WGS84 a UTM norte, serie de Krüger; error menor que un milímetro dentro de la zona."""
    z=int((lon+180)//6)+1; a,f=6378137.,1/298.257223563; n=f/(2-f); A=a/(1+n)*(1+n*n/4+n**4/64); al=(n/2-2*n*n/3+5*n**3/16,13*n*n/48-3*n**3/5,61*n**3/240); p,l=math.radians(lat),math.radians(lon-(z*6-183)); s=2*math.sqrt(n)/(1+n); t=math.sinh(math.atanh(math.sin(p))-s*math.atanh(s*math.sin(p))); x=math.atan2(t,math.cos(l)); y=math.atanh(math.sin(l)/math.sqrt(1+t*t))
    return z,500000+.9996*A*(y+sum(c*math.cos(2*(j+1)*x)*math.sinh(2*(j+1)*y) for j,c in enumerate(al))),.9996*A*(x+sum(c*math.sin(2*(j+1)*x)*math.cosh(2*(j+1)*y) for j,c in enumerate(al)))
def xyz(territorio,fecha,haz,salida):
    import pyarrow.parquet as pq
    L=pq.read_table(B/'icesat2_fotones.parquet',filters=[('territorio','=',territorio),('fecha','=',fecha),('haz','=',haz),('confianza','>=',3)]).to_pylist(); nuevo(salida).write_text('x,y,z\n'+'\n'.join('%.2f,%.2f,%.2f'%(*utm(f['latitud'],f['longitud'])[1:],f['altura_elipsoide_m']) for f in L)+'\n'); print(len(L),'fotones'); return len(L)
def puntos(territorio,salida=None):
    L=[dict(lon=f['longitud'],lat=f['latitud'],rh98_m=f['rh_098'],scene=f['archivo_nasa'] or f['lectura']) for f in filas('laser/gedi_huellas',territorio) if f['cumple_calidad']]
    if salida: nuevo(salida).write_text(json.dumps(L),encoding='utf-8'); print(len(L),'puntos')
    return L
def tablas():
    for k,v in json.loads((B/'metadatos.json').read_text(encoding='utf-8'))['tablas'].items(): print(f"{k}: {v['filas']} filas. {v['titulo']}. {v['licencia']}")
if __name__=='__main__':
    F={'tablas':tablas,'earthengine':earthengine,'mrv':mrv,'xyz':xyz,'puntos':puntos}
    if len(sys.argv)<2 or sys.argv[1] not in F: raise SystemExit(__doc__)
    F[sys.argv[1]](*sys.argv[2:])
