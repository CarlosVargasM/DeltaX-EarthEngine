"""Une las cuatro hojas de la foto aérea de 2023 del Parque Natural Metropolitano a 0,3 metros por píxel. Smithsonian ForestGEO, DOI 10.60635/C3F593, CC BY 4.0.
Uso: pnm_hojas.py <carpeta con las cuatro hojas .tif> <hojas.npy> -> fuentes/hojas_pnm.json. Comprueba la huella de cada hoja contra el registro de DeltaX-EarthEngine. Fuera de la foto queda transparente."""
import hashlib,json,subprocess,sys,numpy as np,rasterio
from pathlib import Path
from rasterio.enums import Resampling
E=Path(sys.argv[1]); M=json.loads(subprocess.run(['git','-C','/home/user/deltax-earthengine','show','origin/main:data/orthophotos/panama/pnm-2023-manifest.json'],capture_output=True,check=True).stdout)
N=1667; A=np.zeros((4,2*N,2*N),'uint8')
for t in M['tiles']:
    f=E/t['name'].removeprefix('_PAN_2023_'); assert hashlib.sha256(f.read_bytes()).hexdigest()==t['sha256'],f
    with rasterio.open(f) as d:
        q=d.read(out_shape=(4,N,N),resampling=Resampling.average); q[3]=np.where((q[3]>127)&(q[:3].sum(0)>0),255,0)
        i=N if d.bounds.left>659900 else 0; j=0 if d.bounds.bottom>994400 else N; A[:,j:j+N,i:i+N]=q
y,x=np.where(A[3]); b=[int(x.min()),int(y.min()),int(x.max())+1,int(y.max())+1]; np.save(sys.argv[2],A[:,b[1]:b[3],b[0]:b[2]]); r=500/N
from pyproj import Transformer
R=Path(__file__).resolve().parents[1]; T=Transformer.from_crs(4326,32617,always_xy=True); x0,y1=659500+b[0]*r,995000-b[1]*r; P=json.loads((R/'fuentes/copas_foto.json').read_text())['p']; C=[]
for lo,la,*_ in P: u,v=T.transform(lo,la); C.append([round((u-x0)/r),round((y1-v)/r)])
o={'fuente':'Smithsonian ForestGEO','licencia':'CC BY 4.0','doi':'10.60635/C3F593','fecha':'2023-05','archivo':'pnm_hojas_2023.webp','metros_por_pixel':round(r,5),'px':[b[2]-b[0],b[3]-b[1]],'esquina_utm17n':[round(x0,2),round(y1,2)],'ha':round(len(x)*r*r/1e4,1),'copas_px':C}
(R/'fuentes/hojas_pnm.json').write_text(json.dumps(o,ensure_ascii=False,separators=(',',':'))); print({k:v for k,v in o.items() if k!='copas_px'},sum(A[3,b[1]+v,b[0]+u]>0 for u,v in C),len(C))
