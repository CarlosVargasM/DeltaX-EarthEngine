"""Lee de NASA solo las huellas y tramos que caen en los territorios del maestro, por partes de cada archivo.
Uso: python -I nasa_laser.py <carpeta con candidatos.json, G.pkl y ya_en_deltax.json> <producto> <salida.jsonl> <tope en MB> [procesos] [n]
La clave NASA la añade el proxy del entorno; este programa no la ve. No baja archivos completos. Se puede reanudar.
Se detiene al llegar al tope. Omite las pasadas que DeltaX ya tiene. GEDI L2B usa las filas que encontró L2A y no vuelve a buscar."""
import sys,os,json,time
from pathlib import Path
B=Path(sys.argv[1]); sys.path[:0]=[str(Path(__file__).resolve().parent)]
import pickle,h5py,numpy as np; from multiprocessing import Pool; from shapely import intersects_xy; from nasa_tramos import R
G=pickle.load(open(B/"G.pkl","rb"))   # contornos del maestro, hechos en esta misma carpeta
M=.0008
def lim(a): x=np.asarray(a,float); x[~np.isfinite(x)|(abs(x)>=1e20)]=np.nan; return x
def dentro(la,lo,T):
    o={}
    for t in T:
        b=G[t].bounds; k=np.where((la>=b[1]-M)&(la<=b[3]+M)&(lo>=b[0]-M)&(lo<=b[2]+M))[0]
        if len(k):
            k=k[intersects_xy(G[t],lo[k],la[k])]
            if len(k): o[t]=k
    return o
def franja(la,T):   # filas cuya latitud cae en alguno de los territorios pedidos
    a=min(G[t].bounds[1] for t in T)-M; b=max(G[t].bounds[3] for t in T)+M; k=np.where((la>=a)&(la<=b))[0]
    return (int(k[0]),int(k[-1])+1) if len(k) else None
def filas(g,n,i,z): return lim(g[n][z[0]:z[1]])[i-z[0]] if n in g else None
j=lambda v:None if v is None else [None if x!=x else round(float(x),5) for x in np.ravel(v)]
V={'GEDI02_A':dict(la='lat_lowestmode',lo='lon_lowestmode',v=['shot_number','delta_time','rh','quality_flag','degrade_flag','surface_flag','sensitivity','elev_lowestmode','elev_highestreturn','digital_elevation_model','solar_elevation','num_detectedmodes','selected_algorithm','land_cover_data/leaf_off_flag','land_cover_data/urban_proportion']),
'GEDI02_B':dict(la='geolocation/lat_lowestmode',lo='geolocation/lon_lowestmode',v=['shot_number','cover','pai','fhd_normal','rh100','omega','pgap_theta','l2b_quality_flag','algorithmrun_flag','geolocation/degrade_flag','sensitivity','cover_z','pai_z','pavd_z']),
'ATL08':dict(la='land_segments/latitude',lo='land_segments/longitude',v=['land_segments/'+k for k in('segment_id_beg','delta_time','canopy/h_canopy','canopy/h_mean_canopy','canopy/h_max_canopy','canopy/h_canopy_uncertainty','canopy/canopy_h_metrics','canopy/canopy_openness','canopy/n_ca_photons','canopy/n_toc_photons','canopy/h_canopy_20m','canopy/subset_can_flag','canopy/can_quality_score','terrain/h_te_best_fit','terrain/h_te_best_fit_20m','terrain/subset_te_flag','terrain/h_te_uncertainty','terrain/n_te_photons','terrain/te_quality_score','terrain/terrain_slope','latitude_20m','longitude_20m','night_flag','cloud_flag_atm','msw_flag','layer_flag','segment_landcover','segment_watermask','segment_snowcover','urban_flag','dem_h')])}
def lee(g,K,k):   # variables de las filas k, leídas en un solo bloque
    w=(int(k[0]),int(k[-1])+1); D={n.split('/')[-1]:g[n][w[0]:w[1]][k-w[0]] for n in [K['la'],K['lo']]+K['v'] if n in g}; la,lo=D.pop(K['la'].split('/')[-1]),D.pop(K['lo'].split('/')[-1]); o=[]
    for m,i in enumerate(k):
        q={}
        for n,v in D.items():
            x=v[m]
            if n=='shot_number': q[n]=str(int(x)); continue
            y=lim(x); q[n]=j(y) if np.ndim(y) else None if not np.isfinite(y) else round(float(y),5)
        o.append([int(i),round(float(la[m]),6),round(float(lo[m]),6),q])
    return o
def atl03(f,T):
    o={}
    for b in [k for k in f if k.startswith('gt')]:
        if 'heights' not in f[b]: continue
        s=f[b]['geolocation']; la,lo=lim(s['reference_photon_lat'][:]),lim(s['reference_photon_lon'][:]); z=dentro(la,lo,T)
        if not z: continue
        c=s['segment_ph_cnt'][:]; ini=np.r_[0,np.cumsum(c)]; h=f[b]['heights']
        for t,k in z.items():
            a,e=int(ini[max(0,k[0]-2)]),int(ini[min(len(c),k[-1]+3)])
            if e<=a: continue
            x,y=h['lat_ph'][a:e],h['lon_ph'][a:e]; d=intersects_xy(G[t],y,x); o.setdefault(t,[]).append([b,int(d.sum()),j(x[d]),j(y[d]),j(h['h_ph'][a:e][d]),h['signal_conf_ph'][a:e][d][:,0].tolist()])
    return o
def uno(c):
    t0=time.time()
    try:
        r=R(c['u'][0],1<<18); f=h5py.File(r,'r',rdcc_nbytes=1<<26); T=[t for t in c['i'] if t in G]
        if c['s']=='ATL03': o=atl03(f,T)
        elif 'filas' in c:   # ya se sabe qué filas caen dentro
            K=V[c['s']]; o={}
            for t,h in c['filas'].items():
                for b in sorted({x[0] for x in h}):
                    e=sorted((x[1],x[2],x[3]) for x in h if x[0]==b); L=lee(f[b],K,np.array([x[0] for x in e]))
                    assert all(abs(x[1]-y[1])<2e-4 and abs(x[2]-y[2])<2e-4 for x,y in zip(L,e)),'las filas no coinciden'
                    o.setdefault(t,[]).extend([[b]+x for x in L])
        else:
            K=V[c['s']]; o={}
            for b in [k for k in f if k.startswith(('BEAM','gt'))]:
                g=f[b]
                if K['la'] not in g: continue
                la=lim(g[K['la']][:]); z=franja(la,T)
                if not z: continue
                lo=np.full(len(la),np.nan); lo[z[0]:z[1]]=lim(g[K['lo']][z[0]:z[1]])
                # ATL08: el tramo de 100 m cuenta si su centro o alguno de sus cinco tramos de 20 m cae dentro
                if c['s']=='ATL08':
                    a20,o20=lim(g['land_segments/latitude_20m'][z[0]:z[1]]),lim(g['land_segments/longitude_20m'][z[0]:z[1]]); q={}
                    for t in T:
                        k=np.where(np.any(intersects_xy(G[t],np.nan_to_num(o20),np.nan_to_num(a20)),axis=1)|intersects_xy(G[t],np.nan_to_num(lo[z[0]:z[1]]),np.nan_to_num(la[z[0]:z[1]])))[0]
                        if len(k): q[t]=k+z[0]
                else: q=dentro(la,lo,T)
                for t,k in q.items(): o.setdefault(t,[]).extend([[b]+x for x in lee(g,K,k)])
        return dict(n=c['n'],s=c['s'],t=c['t'],mb=round(r.n/1e6,2),leido=round(r.t/1e6,3),q=r.q,seg=round(time.time()-t0,1),d=o)
    except Exception as e: return dict(n=c['n'],s=c['s'],t=c['t'],err=f'{type(e).__name__}: {e}'[:180],seg=round(time.time()-t0,1))
if __name__=='__main__':
    p,sal,tope=sys.argv[2],Path(sys.argv[3]),float(sys.argv[4]); np_=int(sys.argv[5]) if len(sys.argv)>5 else 6; n=int(sys.argv[6]) if len(sys.argv)>6 else 0
    X=json.load(open(B/'ya_en_deltax.json')); C=sorted([c for g,c in json.load(open(B/'candidatos.json')).items() if c['s']==p and c['t']>='2020-01-01' and g not in X[p]],key=lambda c:c['t'])
    le=lambda f:[json.loads(l) for l in open(f)] if Path(f).exists() else []
    H=[o for o in le(sal) if 'err' not in o]; ya={o['n'] for o in H}; tot=sum(o.get('leido',0) for o in H); C=[c for c in C if c['n'] not in ya]
    with open(sal,'a') as w:
        if p=='GEDI02_B':   # filas de la pasada L2A hermana: misma órbita, mismo tramo
            F={tuple(o['n'].split('_')[2:6]):{t:[x[:4] for x in h] for t,h in o['d'].items()} for o in le(sal.with_name('GEDI02_A.jsonl')) if 'err' not in o}; D=[]
            for c in C:
                f=F.get(tuple(c['n'].split('_')[2:6]))
                if f is None: D.append(c)
                elif f: D.append(c|{'filas':f})
                else: w.write(json.dumps(dict(n=c['n'],s=p,t=c['t'],leido=0,por='L2A sin huellas dentro',d={}))+'\n')
            C=D
        else:   # muestra ya leída: se aprovechan sus filas
            F={o['n']:o for o in le(B/f'muestra_{p}.jsonl')}; D=[]
            for c in C:
                m=F.get(c['n'])
                if m is None: D.append(c)
                elif p=='ATL03' or not m['d']: w.write(json.dumps(m|{'leido':0,'por':'muestra del 1 de enero de 2027'})+'\n')
                else: D.append(c|{'filas':{t:[x[:4] for x in h] for t,h in m['d'].items()}})
            C=D
        w.flush(); C=C[:n] if n else C; t0=time.time(); print(p,'por leer',len(C),'ya',len(ya),round(tot),'MB',flush=True)
        with Pool(np_) as P:
            for k,o in enumerate(P.imap_unordered(uno,C),1):
                w.write(json.dumps(o)+'\n'); w.flush(); tot+=o.get('leido',0); print(k,len(C),o['n'][:40],o.get('err') or (o['mb'],o['leido'],o['q'],{t:len(v) for t,v in o['d'].items()}),o['seg'],round(tot),flush=True)
                if tot>tope: P.terminate(); print('TOPE',tope,'MB: se detiene',flush=True); break
    print('FIN',p,len(C),'MB leídos',round(tot,1),'s',round(time.time()-t0),flush=True)
