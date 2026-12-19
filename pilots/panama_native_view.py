"""Replace only the visualization terrain in the verified dynamic CFD viewer."""
import argparse,json,re
from pathlib import Path
import numpy as np
from pyproj import Transformer
from panama_native_terrain import reconstruct
from panama_cfd_dynamic import export

def build_view(archived,sources,out,stream=False,frame_source=None):
    meta=json.loads((archived/'source_provenance.json').read_text())
    mesh=reconstruct(sources,meta)
    export(archived,out,stream=stream,frame_source=frame_source)
    html=out.read_text()
    marker='<script id="data" type="application/json">'
    start=html.index(marker)+len(marker);stop=html.index('</script>',start)
    data=json.loads(html[start:stop]);data['native']=mesh
    dx=float(data['dx'])
    east,north=np.meshgrid(meta['origin_easting']+(np.arange(data['nx'])+.5)*dx,meta['origin_northing']+(np.arange(data['ny'])+.5)*dx)
    lon,lat=Transformer.from_crs(meta['crs'],'EPSG:4326',always_xy=True).transform(east.ravel(),north.ravel())
    assert np.isfinite(lon).all() and np.isfinite(lat).all()
    data['geo']={'lat':lat.tolist(),'lon':lon.tolist(),'crs':meta['crs'],'elevationOffsetM':meta['elevation_offset_m'],'terrainHeightDatum':'source DEM; not assumed WGS84 ellipsoidal'}
    html=html[:start]+json.dumps(data,separators=(',',':'),allow_nan=False).replace('<','\\u003c')+html[stop:]
    def replace(start,end,new):
        nonlocal html
        i=html.index(start);j=html.index(end,i)
        html=html[:i]+new+'\n'+html[j:]
    replace('function terrain(f){','function visible(p){',Path(__file__).with_name('panama_native_render.js').read_text())
    html=html.replace('scale=Math.min(W*.68,H*.67)/span*zoom;', 'fitNative();')
    html=html.replace('terrain(f);if($("wind")','terrain(f);if($("wind")')
    html=html.replace('pitch=.63','pitch=.43').replace('yaw=-.58','yaw=-1.05')
    html=html.replace('Agua histórica</label>','Agua WorldCover</label>')
    html=html.replace('const points=p.trail.concat([p]);','const points=p.trail.concat([p]).filter(v=>{const h=nativeHeight(v.x,v.y);return h!==null&&v.z>=h-.2});')
    html=html.replace('const q=project(p.x,p.y,p.z);ctx.globalAlpha=.95','const h=nativeHeight(p.x,p.y);if(h===null||p.z<h-.2)continue;const q=project(p.x,p.y,p.z);ctx.globalAlpha=.95')
    html=html.replace('H*.53+panY','H*.53+panY+nativeCenterY')
    html=html.replace('W/2+panX','W/2+panX+nativeCenterX')
    html=html.replace('let t=0,playing=true','let t=0,playing=true')
    html=html.replace('id="reset">Restablecer vista</button>','id="reset">Restablecer vista</button><button id="fullscreen">Pantalla completa</button>')
    html=html.replace('id="error"></small>','id="error"></small><small id="relief"></small><label><input id="contour" type="checkbox" checked> Curvas de nivel</label><label><input id="edge" type="checkbox" checked> Perímetro</label>')
    html=html.replace('startReplay();','initNative();startReplay();')
    html=html.replace('function draw(f){','function draw(f){window.cfdReplaySnapshot={data:D,frame:f,time:t};')
    html=html.replace('id="fullscreen">Pantalla completa</button>','id="fullscreen">Pantalla completa</button><button id="cfd-ar-open">RA / Cámara</button>')
    ar_geometry=Path(__file__).with_name('meteorology_ar_geometry.mjs').read_text()
    ar_adapter=Path(__file__).with_name('panama_cfd_ar.mjs').read_text()
    assert '</script>' not in ar_geometry and '</script>' not in ar_adapter
    html=html.replace('</body></html>','<script type="module">'+ar_geometry+'\n'+ar_adapter+'</script></body></html>')
    html=html.replace('first:wind[0]?', 'nativeVertices:D.native.vertices.length,nativeFaces:D.native.faces.length,relief:D.native.summary.relief_m,verticalScale:1,first:wind[0]?')
    html=html.replace('Campos CFD archivados. Reproducción cíclica de 30 s, interpolación temporal y advección de partículas; agua con amplificación visual de velocidad indicada, lluvia a 5 m/s del modelo. No es pronóstico ni realidad aumentada.', 'Relieve DEM nativo, escala vertical 1:1; clases WorldCover observadas, no fotografía ni árboles individuales. Campos CFD según la resolución indicada en la leyenda; DEM original conservado, sin atribuir precisión topográfica adicional. Velocidad del agua sin amplificación adicional; lluvia a 5 m/s como hipótesis del modelo.')
    html=html.replace('const waterFactor=D.maxWater>0?Math.max(1,Math.min(100000, .35/D.maxWater)):1;', 'const waterFactor=1;')
    out.write_text(html)
    out.with_suffix('.relief.json').write_text(json.dumps(mesh['summary'],indent=2))
    print('NATIVE_VIEW_OK',out.stat().st_size,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--archived',type=Path,required=True);p.add_argument('--sources',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--stream',action='store_true');a=p.parse_args()
    build_view(a.archived,a.sources,a.out,a.stream)

if __name__=='__main__':main()
