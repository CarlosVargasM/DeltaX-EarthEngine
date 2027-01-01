"""Indicadores nuevos que salen del láser recuperado: estructura del bosque y de la sombra, biomasa con su margen, suelo real bajo las copas y error de GLO-30.
Uso: laser_indicadores.py   Lee salida/datos_recuperados y el modelo GLO-30 público (AWS). Escribe fuentes/laser_indicadores.json y salida/datos_recuperados/laser/indicadores_*.csv.gz
GEDI mide puntos de 25 m, no toda la parcela: cada promedio lleva su margen, calculado por pasada (los puntos de una misma pasada no son independientes)."""
import os,json,math; from pathlib import Path; import numpy as np,pandas as pd,rasterio
os.environ.update(AWS_NO_SIGN_REQUEST='YES',GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',GDAL_HTTP_MAX_RETRY='4')
R=Path(__file__).resolve().parent.parent; D=R.parent/'salida/datos_recuperados/laser'; g=pd.read_csv(D/'gedi_huellas.csv.gz',dtype={'disparo':str}); a=pd.read_csv(D/'icesat2_tramos_100m.csv.gz'); s2=pd.read_csv(D/'icesat2_tramos_20m.csv.gz')
q=g[g.cumple_calidad.astype(bool)&(g.rh_098<60)].copy(); print(len(g),len(q))
def glo(df):
    z=np.full(len(df),np.nan)
    for (la,lo),i in df.groupby([np.floor(df.latitud),np.floor(df.longitud)]).groups.items():
        n=f'Copernicus_DSM_COG_10_N{int(la):02d}_00_W{int(-lo):03d}_00_DEM'; k=df.index.get_indexer(i)
        with rasterio.open(f'/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif') as r: z[k]=[v[0] for v in r.sample(zip(df.longitud.iloc[k],df.latitud.iloc[k]))]
    return z
q['glo30']=glo(q); a['glo30']=glo(a); a=a[a.altura_vegetacion_m.notna()|a.suelo_m.notna()].copy()
q['bajo5']=q.pai_000m-q.pai_005m; q['sobre5']=q.pai_005m; q['luz']=np.exp(-.5*q.sobre5); q['capas']=(q.bajo5>=.3).astype(int)+((q.pai_005m-q.pai_010m)>=.3)+((q.pai_010m-q.pai_020m)>=.3)+(q.pai_020m>=.3)
q['sombra_y_arbusto']=(q.bajo5>=.3)&q.sobre5.between(.3,3)&q.cobertura.between(.15,.75); q['co2']=q.biomasa_t_ha*.47*44/12; q['pasada']=q.archivo_nasa
def media(d,c):
    """Media y error por pasada (muestreo por conglomerados, estimador de razón)."""
    v=d[d[c].notna()]
    if len(v)<3: return None
    G=v.groupby('pasada')[c].agg(['sum','count']); n,m=len(G),v[c].mean()
    e=math.sqrt(n/(n-1)*((G['sum']-m*G['count'])**2).sum())/len(v) if n>1 else None
    return [round(float(m),3),None if e is None else round(float(1.96*e),3),len(v),n]
K=dict(altura_m='rh_098',cobertura='cobertura',hojas_total='pai',hojas_bajo_5m='bajo5',hojas_sobre_5m='sobre5',luz_bajo_sombra='luz',diversidad_de_alturas='fhd',capas='capas',biomasa_t_ha='biomasa_t_ha',co2_en_madera_t_ha='co2')
T={}; CL=[0,2,5,10,20,99]; N=['menos de 2 m','2 a 5 m','5 a 10 m','10 a 20 m','más de 20 m']
for t,d in q.groupby('territorio'):
    h=np.histogram(d.rh_098,CL)[0]; o={k:media(d,c) for k,c in K.items()}; o['clases_altura_pct']=dict(zip(N,(h/h.sum()*100).round(1).tolist())); v=d[d.pai.notna()]; o['sombra_y_arbusto_pct']=round(float(v.sombra_y_arbusto.mean()*100),1) if len(v) else None
    o['altura_maxima_m']=round(float(d.rh_098.max()),1); o['variacion_altura_m']=round(float(d.rh_098.std()),1) if len(d)>2 else None; H=float(np.percentile(d.rh_098,75)); o['rugosidad_para_viento']=dict(altura_dosel=round(H,1),desplazamiento_m=round(.67*H,1),z0_m=round(.1*H,2))
    if o['hojas_total']: o['agua_que_retiene_el_dosel_mm']=round(.2*o['hojas_total'][0],2)
    # cambio con el tiempo: pendiente por año con remuestreo de pasadas
    d=d.assign(x=pd.to_datetime(d.fecha).dt.year+pd.to_datetime(d.fecha).dt.dayofyear/365.25); P=list(d.groupby('pasada'))
    if len(d)>=40 and len(P)>=8 and d.x.max()-d.x.min()>=3:
        rg=np.random.default_rng(7); M=[z for _,z in P]; B=[]
        for _ in range(500):
            z=pd.concat([M[i] for i in rg.integers(0,len(M),len(M))]); B.append(np.polyfit(z.x,z.rh_098,1)[0]) if z.x.nunique()>1 else 0
        lo,hi=np.percentile(B,[.25,99.75]); o['cambio_altura_m_por_año']=[round(float(np.polyfit(d.x,d.rh_098,1)[0]),2),round(float(lo),2),round(float(hi),2),'distinto de cero' if lo*hi>0 else 'no se distingue de cero']
    T[t]=o
# GLO-30 frente al suelo láser: cuánto sube el modelo de terreno por las copas
g1=pd.DataFrame(dict(t=q.territorio,f='GEDI',d=q.glo30-q.suelo_m,h=q.rh_098,c=q.cobertura)); a1=pd.DataFrame(dict(t=a.territorio,f='ICESat-2',d=a.glo30-a.suelo_m,h=a.altura_vegetacion_m,c=np.nan))[a.sin_nubes_ni_dispersion.astype(bool)&(a.fotones_suelo>=10)]
A=pd.concat([g1,a1]); A=A[(A.d.abs()<40)&A.h.notna()&(A.h<60)]; e=lambda d:dict(n=len(d),mediana=round(float(d.d.median()),2),nmad=round(float(1.4826*(d.d-d.d.median()).abs().median()),2),rmse=round(float(np.sqrt((d.d**2).mean())),2))
GL={f:{'todos':e(d),**{n:e(d[(d.h>=x)&(d.h<y)]) for x,y,n in zip(CL,CL[1:],N) if ((d.h>=x)&(d.h<y)).sum()>=20}} for f,d in A.groupby('f')}
# corrección: una recta por altura de la vegetación, probada en territorios que no vio
from sklearn.model_selection import GroupKFold
Z=A[A.f=='ICESat-2']; pr=np.zeros(len(Z))
for i,j in GroupKFold(5).split(Z,groups=Z.t):
    w=np.linalg.lstsq(np.c_[np.ones(len(i)),np.clip(Z.h.iloc[i],0,30)],Z.d.iloc[i].clip(-15,15),rcond=None)[0]; pr[j]=w[0]+w[1]*np.clip(Z.h.iloc[j],0,30)
w=np.linalg.lstsq(np.c_[np.ones(len(Z)),np.clip(Z.h,0,30)],Z.d.clip(-15,15),rcond=None)[0]; GL['correccion']=dict(a=round(float(w[0]),3),b_por_metro=round(float(w[1]),3),error_antes=e(Z),error_despues_en_territorios_no_vistos=e(Z.assign(d=Z.d-pr)))
out=dict(consulta='2027-01-01',nota='Cada valor: media, margen del 95 %, puntos, pasadas. Medición láser en puntos; el promedio del territorio es una estimación.',t=T,glo30=GL); (R/'fuentes/laser_indicadores.json').write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')))
F=[[t,k,*(o[k] or [None]*4)] for t,o in T.items() for k in K]; pd.DataFrame(F,columns=['territorio','indicador','media','margen_95','puntos','pasadas']).to_csv(D/'indicadores_territorio.csv.gz',index=False,compression=dict(method='gzip',mtime=0))
q[['territorio','fecha','disparo','latitud','longitud','rh_098','cobertura','bajo5','sobre5','luz','capas','sombra_y_arbusto','glo30','suelo_m']].rename(columns=dict(rh_098='altura_m',bajo5='hojas_bajo_5m',sobre5='hojas_sobre_5m',luz='luz_bajo_sombra',glo30='glo30_m')).round(4).to_csv(D/'indicadores_por_punto.csv.gz',index=False,compression=dict(method='gzip',mtime=0))
for t,o in T.items(): print(t,o['altura_m'],o['cobertura'],o['biomasa_t_ha'],o['co2_en_madera_t_ha'] and o['co2_en_madera_t_ha'][:2],o['sombra_y_arbusto_pct'],o.get('cambio_altura_m_por_año'))
print(json.dumps(GL,ensure_ascii=False,indent=0)[:2600])
