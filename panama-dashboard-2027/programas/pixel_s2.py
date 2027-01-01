"""Valor de cada píxel de Sentinel-2 por fecha, en cualquier punto y período desde 2020. Lee solo ese trozo de la imagen original en el acervo público (AWS); no guarda imágenes.
Uso: pixel_s2.py LATITUD LONGITUD 2024-01-01 2024-03-31 salida.csv [lado_en_pixeles]   Índices con las fórmulas de DeltaX-MRV, a 10 m (20 m en NDRE, NDMI y NBR)."""
import sys,re,csv,math,os; from concurrent.futures import ThreadPoolExecutor; from datetime import date
import numpy as np,requests,rasterio; from rasterio.windows import Window; from rasterio.warp import transform
os.environ.update(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',GDAL_HTTP_MAX_RETRY='4'); B='https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com'; B0='https://sentinel-cogs.s3.us-west-2.amazonaws.com'; bu=lambda p:B0 if p.startswith('sentinel-s2-l2a-cogs/') else B; S=requests.Session()
def tesela(la,lo):
    import json; from pathlib import Path   # tesela MGRS por su zona y franja, buscando entre las que contienen el punto
    f=Path(__file__).resolve().parent.parent/'fuentes/teselas_s2.json'; return sorted({z for v in json.loads(f.read_text()).values() for z in v if z[:2]==f'{int((lo+180)//6)+1:02d}'})
def lista(p):
    r=S.get(bu(p),params={'list-type':'2','prefix':p,'delimiter':'/'},timeout=60); r.raise_for_status(); return re.findall(r'<CommonPrefixes><Prefix>([^<]+)',r.text)
def una(p,la,lo,k):
    n=p.rstrip('/').split('/')[-1]; q=S.get(f'{bu(p)}/{p}{n}.json',timeout=60).json(); V={}; of=lambda a:0 if q['properties'].get('earthsearch:boa_offset_applied') and p.startswith('sentinel-s2') else q['assets'][a].get('raster:bands',[{}])[0].get('offset',0)   # no se resta dos veces
    for b,a in dict(B02='blue',B03='green',B04='red',B05='rededge1',B08='nir',B11='swir16',B12='swir22',SCL='scl').items():
        with rasterio.open(f'{bu(p)}/{p}{b}.tif') as d:
            x,y=transform('EPSG:4326',d.crs,[lo],[la]); r,c=d.index(x[0],y[0]); f=int(round(d.res[0]/10)); h=k//2
            if not(0<=r<d.height and 0<=c<d.width): return []
            if b=='B02': T=d.transform
            if b=='B02': rc=(r-h,c-h)
            if b=='B08': I,J=np.arange(k)+rc[0],np.arange(k)+rc[1]; i0,j0=rc[0]//2*2,rc[1]//2*2; n20=d.read(1,window=Window(j0,i0,k+3,k+3),boundless=True,fill_value=0).astype(float)[np.ix_(I//2*2+1-i0,J//2*2+1-j0)]; n20=np.where(n20>0,n20*1e-4+of(a),np.nan)   # a 20 m DeltaX-MRV toma el píxel vecino del infrarrojo
            i0,j0=rc[0]//f,rc[1]//f; I,J=(rc[0]+np.arange(k))//f-i0,(rc[1]+np.arange(k))//f-j0; z=d.read(1,window=Window(j0,i0,int(J[-1])+1,int(I[-1])+1),boundless=True,fill_value=0).astype(float)[np.ix_(I,J)]
            V[b]=z if b=='SCL' else np.where(z>0,z*1e-4+of(a),np.nan)
    e=lambda a,b:(a-b)/(a+b); b,r,n=V['B02'],V['B04'],V['B08']; I=dict(NDVI=e(n,r),EVI=2.5*(n-r)/(n+6*r-7.5*b+1),SAVI=1.5*(n-r)/(n+r+.5),NDRE=e(n20,V['B05']),NDMI=e(n20,V['B11']),NBR=e(n20,V['B12'])); o=[]
    for i in range(k):
        for j in range(k): x,y=T*(rc[1]+j+.5,rc[0]+i+.5); s=int(V['SCL'][i,j]); o.append([q['properties']['datetime'][:19],n_(p),round(x),round(y),s,int(s in(4,5,6,7)),*[None if not np.isfinite(v[i,j]) else round(float(v[i,j]),4) for v in I.values()]])
    return o
n_=lambda p:p.rstrip('/').split('/')[-1]
def pide(la,lo,ini,fin,k=1):
    a,z=date.fromisoformat(ini),date.fromisoformat(fin); assert a>=date(2020,1,1),'DeltaX trabaja desde el 1 de enero de 2020'; M=sorted({(y,m) for y in range(a.year,z.year+1) for m in range(1,13) if (a.year,a.month)<=(y,m)<=(z.year,z.month)})
    with ThreadPoolExecutor(12) as e:
        C=[[p for q in e.map(lambda u:lista(f'{c}/{int(u[0][:2])}/{u[0][2]}/{u[0][3:]}/{u[1][0]}/{u[1][1]}/'),[(t,m) for t in tesela(la,lo) for m in M]) for p in q] for c in('sentinel-2-c1-l2a','sentinel-s2-l2a-cogs')]
        f=lambda p:re.search(r'_(\d{8})[T_]',p)[1]; cl=lambda p:(p.rstrip('/').split('/')[-1][:3],re.search(r'_T?(\d\d[A-Z]{3})_',p)[1],f(p)); ya={cl(p) for p in C[0]}; P=[p for p in C[0]+[p for p in C[1] if cl(p) not in ya] if ini.replace('-','')<=f(p)<=fin.replace('-','')]   # la colección anterior solo completa los días que faltan en la actual
        return sorted(x for q in e.map(lambda p:una(p,la,lo,k),P) for x in q)
if __name__=='__main__':
    la,lo=float(sys.argv[1]),float(sys.argv[2]); F=pide(la,lo,sys.argv[3],sys.argv[4],int(sys.argv[6]) if len(sys.argv)>6 else 1)
    with open(sys.argv[5],'x',newline='') as f: w=csv.writer(f); w.writerow('fecha_utc,imagen,este_utm,norte_utm,clase_escena,sin_nube,NDVI,EVI,SAVI,NDRE,NDMI,NBR'.split(',')); w.writerows(F)
    print(len(F),'filas')
