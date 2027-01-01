"""Recorta la foto aérea de la hectárea con especies del Parque Natural Metropolitano. Smithsonian ForestGEO, DOI 10.60635/C3F593, CC BY 4.0.
Uso: pnm_foto.py <carpeta con 660000_994000.tif y 660000_994500.tif> <foto.npy>. Después: python3 -c "from PIL import Image;import numpy as n;Image.fromarray(n.load('foto.npy').transpose(1,2,0)).save('recursos/pnm_hectarea_2023.webp',quality=68,method=6)"
Única transformación: reducir de 0,06 a 0,2 metros por píxel, promediando."""
import sys,numpy as np,rasterio
from pathlib import Path
from rasterio.windows import from_bounds
from rasterio.enums import Resampling
x0,y0,x1,y1=660090,994465,660255,994640; r=.2; W,H=round((x1-x0)/r),round((y1-y0)/r); M=np.zeros((3,H,W),'uint8')
for t,a,b in(('660000_994000',994465,994500),('660000_994500',994500,994640)):
    with rasterio.open(Path(sys.argv[1])/(t+'.tif')) as d:
        h=round((b-a)/r); q=d.read([1,2,3],window=from_bounds(x0,max(a,d.bounds.bottom),x1,min(b,d.bounds.top),d.transform),out_shape=(3,h,W),resampling=Resampling.average); print(t,d.crs,d.bounds,(q.sum(0)==0).mean()); j=round((y1-b)/r); M[:,j:j+h]=q
np.save(sys.argv[2],M)
