"""Resume las corridas de viento_completo.py por parcela de San Carlos Dos (SV-05), ponderando por superficie, y las comprueba.
Comprobaciones: la ventana original contra el resultado del repositorio (fuentes/viento_sc.json), la malla de 100 m contra la de 50 m, el margen y los bordes entre ventanas vecinas.
Uso: viento_parcelas.py <carpeta de corridas> -> fuentes/viento_parcelas.json y salida/viento_san_carlos_dos.csv"""
import base64,json,math,sys
from pathlib import Path
import numpy as np,shapely
from pyproj import Transformer
from maestro import parcelas
R=Path(__file__).resolve().parents[1]; W=Path(sys.argv[1]); X0,Y1=362455.95254518715,1530805.7521506397; L=16000; N=160; B=lambda a:base64.b64encode(a.astype('uint8').tobytes()).decode()
T=Transformer.from_crs(4326,32616,always_xy=True)
FM,CM=parcelas('SV-05'); POL=[shapely.transform(shapely.geometry.shape(f['geometry']),lambda a:np.column_stack(T.transform(a[:,0],a[:,1]))) for f in FM]; V=json.loads((W/'ventanas.json').read_text())
I=[]  # parcela, ventana, fila, columna, superficie
for k,p in enumerate(POL):
    x0,y0,x1,y1=p.bounds; i0,i1=int((x0-X0)//100),int((x1-X0)//100); j0,j1=int((Y1-y1)//100),int((Y1-y0)//100)
    for j in range(j0,j1+1):
        for i in range(i0,i1+1):
            s=p.intersection(shapely.box(X0+100*i,Y1-100*j-100,X0+100*i+100,Y1-100*j)).area
            if s>0: I.append((k,f'{i//N}_{j//N}',j%N,i%N,s))
AR=np.array([q[4] for q in I]); KP=np.array([q[0] for q in I]); tot=np.bincount(KP,AR); falta=sum(p.area for p in POL)-AR.sum(); assert abs(falta)<1
AE=np.array([f['properties']['computed_area_ha'] for f in FM])*1e4; AR=AR*(AE/tot)[KP]; tot=np.bincount(KP,AR); assert abs(tot.sum()/1e4-CM['union_area_ha'])<.01   # superficie geodésica del maestro, no la plana de la proyección
for n in V: V[n]['ha']=round(float(sum(a for a,q in zip(AR,I) if q[1]==n))/1e4,1)
def lee(n,caso,h):
    f=W/f'r-{n}-{caso}-{h}.npz'; return np.load(f)['uv'] if f.exists() else None
def caso(c,h):
    Z={n:lee(n,c,h) for n in V}
    if any(z is None for z in Z.values()): return None
    assert all(z.shape==(2,N,N) for z in Z.values()); uv=np.array([Z[n][:,j,i] for _,n,j,i,_ in I]); ok=np.isfinite(uv).all(1); return Z,uv,ok
def resumen(uv,ok):
    s=np.hypot(uv[:,0],uv[:,1]); w=AR*ok; o=np.argsort(s[ok]); ac=np.cumsum(AR[ok][o])/AR[ok].sum(); q=lambda p:float(s[ok][o][np.searchsorted(ac,p)]); return [round(float((s[ok]*AR[ok]).sum()/w.sum()),2),round(q(.05),2),round(q(.95),2),round(float(s[ok].max()),2),round(float(w.sum())/1e4,1)]
K=['trees_200','trees_100','trees_50','brush_100','grass_100']; H=sorted({f.stem.split('-')[-1] for f in W.glob('r-*-trees_100-*.npz') if 'original' not in f.stem}); o={'fecha':'2025-12-01','hora_utc':'14','paso':100,'n':N,'epsg':32616,'casos':{},'horas':{}}
for c in K:
    q=caso(c,'14')
    if q: o['casos'][c]=resumen(q[1],q[2])
for h in H:
    q=caso('trees_100',h)
    if q:
        w=sum(v['ha'] for v in V.values()); o['horas'][h]=resumen(q[1],q[2])+[round(sum(v['regional'][h][0]*v['ha'] for v in V.values())/w,2)]
Z,uv,ok=caso('trees_100','14'); w=AR*ok; U=np.bincount(KP,np.where(ok,uv[:,0],0)*w)/np.bincount(KP,w); Q=np.bincount(KP,np.where(ok,uv[:,1],0)*w)/np.bincount(KP,w); S=np.bincount(KP,np.where(ok,np.hypot(uv[:,0],uv[:,1]),0)*w)/np.bincount(KP,w); DG=(np.degrees(np.arctan2(-U,-Q))+360)%360; cub=np.bincount(KP,w)/tot
o['cobertura']={'ha':round(float(w.sum())/1e4,1),'de':round(float(AR.sum())/1e4,1),'parcelas':int((cub>.999).sum()),'total':len(POL),'antes_ha':12.4,'antes_parcelas':19}; o['ventanas']={n:{'ha':v['ha'],'regional':v['regional']['14']} for n,v in V.items()}
e=json.loads((R/'fuentes/viento_sc.json').read_text()); rep=np.frombuffer(base64.b64decode(e['v']),'uint8').reshape(N,N)/10; C={}
f=W/'r-original-trees_50-14.npz'
if f.exists(): s=np.hypot(*np.load(f)['uv']); k=np.isfinite(s); C['repositorio']=[round(float(np.sqrt(np.mean((s[k]-rep[k])**2))),3),round(float(s[k].mean()),2),round(float(rep[k].mean()),2)]
mm=np.hypot(*Z['0_0']); k=np.isfinite(mm); C['margen']=round(float(np.sqrt(np.mean((mm-np.hypot(*np.load(W/'r-original-trees_100-14.npz')['uv']))[k&np.isfinite(np.load(W/'r-original-trees_100-14.npz')['uv'][0])]**2))),3)
q=caso('trees_50','14')
if q: s1,s2=np.hypot(*uv.T),np.hypot(*q[1].T); k=ok&q[2]; C['malla']=round(float(np.sqrt((AR[k]*(s1[k]-s2[k])**2).sum()/AR[k].sum())),3)
bo,inn=[],[]
for n in V:
    i,j=map(int,n.split('_')); s=np.hypot(*Z[n]); inn+=[np.abs(np.diff(s,axis=1)).ravel(),np.abs(np.diff(s,axis=0)).ravel()]
    for v,A,Bq in((f'{i+1}_{j}',s[:,-1],lambda t:t[:,0]),(f'{i}_{j+1}',s[-1],lambda t:t[0])):
        if v in Z: bo.append([n,v,float(np.nanmean(np.abs(A-Bq(np.hypot(*Z[v])))))])
C['borde']=[round(float(np.mean([b[2] for b in bo])),2),round(float(max(b[2] for b in bo)),2),round(float(np.nanmean(np.concatenate(inn))),2)]; o['control']=C
# mapa de fondo a 400 m: media del viento de cada bloque de 4 x 4 cuadros
ix=[list(map(int,n.split('_'))) for n in V]; o['fondo']={'paso':400,'v':{n:[ix[t][0],ix[t][1],B(np.nan_to_num(np.round(np.nanmean(np.hypot(*Z[n]).reshape(40,4,40,4),axis=(1,3))*20),nan=0).clip(0,255)),B((np.nan_to_num((np.degrees(np.arctan2(-np.nanmean(Z[n][0].reshape(40,4,40,4),axis=(1,3)),-np.nanmean(Z[n][1].reshape(40,4,40,4),axis=(1,3))))+360)%360)/2))] for t,n in enumerate(V)}}
ce=[p.centroid for p in POL]; o['p']=[[round((q.x-X0)/100),round((Y1-q.y)/100),round(float(s),2),round(float(z)),round(t/1e4,2)] for q,s,z,t in zip(ce,S,DG,tot)]
(R/'fuentes/viento_parcelas.json').write_text(json.dumps(o,separators=(',',':')))
I4=Transformer.from_crs(32616,4326,always_xy=True)
with open(R.parent/'salida/viento_san_carlos_dos.csv','w') as f:
    f.write('parcela,candidate_id,longitud,latitud,superficie_ha,tipo_de_dato,viento_simulado_m_s,viene_de_grados,fecha_hora_utc,cuadro_m\n')
    for k,(q,s,z,t) in enumerate(zip(ce,S,DG,tot)): x,y=I4.transform(q.x,q.y); f.write(f'{k+1},{FM[k]["properties"]["candidate_id"]},{x:.5f},{y:.5f},{t/1e4:.3f},simulacion,{s:.2f},{z:.0f},2025-12-01T14:00Z,100\n')
print({k:v for k,v in o.items() if k not in('fondo','p')})
