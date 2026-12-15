"""Native-resolution territorial mesh from archived numeric observations.
Every valid DEM and WorldCover sample retained; no acquisition or CFD rerun."""
import json, hashlib
from pathlib import Path
import numpy as np
from scipy.spatial import Delaunay, cKDTree
from shapely.geometry import shape
from shapely.ops import transform
from shapely import contains_xy
from pyproj import Transformer
import panama_cfd_view as source

def read_native(path,tid,band):
    source.TID=tid
    with source.open_db(path) as c:
        rows=source.records(c,band)
        geom=shape(json.loads(c.execute('SELECT geometry FROM territory WHERE id=?',(tid,)).fetchone()[0]))
    assert rows, (tid,band)
    points=source.points(rows)
    assert np.isfinite(points).all()
    return points,geom

def reconstruct(root,meta):
    tid=meta['territory']
    dem=root/'dem/panama-dem_copernicus.sqlite'
    wc=root/'worldcover/panama-worldcover.sqlite'
    p,g=read_native(dem,tid,'DEM')
    cover,_=read_native(wc,tid,'Map')
    g=transform(Transformer.from_crs('EPSG:4326',source.CRS,always_xy=True).transform,g)
    origin=np.array([meta['origin_easting'],meta['origin_northing']])
    # Preserve all measurements in provenance arrays; exact duplicate coordinates
    # are consolidated for triangulation only, with an explicit count.
    xy,first,inv=np.unique(p[:,:2],axis=0,return_index=True,return_inverse=True)
    z=p[first,2]
    if np.max(np.abs(p[:,2]-z[inv]))>0.01:
        raise ValueError('Conflicting overlapping DEM observations')
    local=xy-origin
    assert len(local)>=3
    tri=Delaunay(local)
    faces=tri.simplices
    corners=local[faces]
    lengths=np.linalg.norm(corners-np.roll(corners,1,axis=1),axis=2)
    spacing=float(np.median(cKDTree(local).query(local,k=2)[0][:,1]))
    # Avoid stitching across missing data and concave boundaries.
    centers=corners.mean(axis=1)+origin
    keep=(lengths.max(axis=1)<=spacing*2.2)&contains_xy(g,centers[:,0],centers[:,1])
    faces=faces[keep]
    assert len(faces)>0
    rel=z-meta['elevation_offset_m']
    # Shade true DEM triangles; 10 m land-cover cells retain original centers.
    mesh=np.c_[local,rel]
    cxy=cover[:,:2]-origin
    simplex=tri.find_simplex(cxy)
    valid=simplex>=0
    vindex=np.flatnonzero(valid)
    valid[vindex]=keep[simplex[vindex]]
    vindex=np.flatnonzero(valid)
    # Linear interpolation for display of land-cover samples on the DEM surface.
    s=simplex[vindex]
    b=np.einsum('ijk,ik->ij',tri.transform[s,:2,:],cxy[vindex]-tri.transform[s,2,:])
    b=np.c_[b,1-b.sum(axis=1)]
    cz=np.einsum('ij,ij->i',rel[tri.simplices[s]],b)
    # Normals orient upward, all coordinates stay in metres, no vertical multiplier.
    v=mesh[faces]
    normals=np.cross(v[:,1]-v[:,0],v[:,2]-v[:,0])
    normals*=np.where(normals[:,2]<0,-1,1)[:,None]
    normals/=np.maximum(np.linalg.norm(normals,axis=1)[:,None],1e-12)
    lookup=cKDTree(cxy)
    _,nearest=lookup.query(mesh[faces].mean(axis=1)[:,:2])
    colors=cover[nearest,2].astype(int)
    # Full source samples included, even outside triangulable area.
    boundaries=[]
    for poly in (g.geoms if g.geom_type=='MultiPolygon' else [g]):
        for ring in [poly.exterior,*poly.interiors]:
            q=np.asarray(ring.coords)-origin
            _,i=cKDTree(local).query(q)
            boundaries.append(np.c_[q,rel[i]+.8].round(5).tolist())
    summary=dict(territory=tid,dem_samples=len(p),dem_vertices=len(xy),duplicate_coordinates=len(p)-len(xy),dem_native_spacing_m=spacing,dem_min_m=float(p[:,2].min()),dem_max_m=float(p[:,2].max()),relief_m=float(np.ptp(p[:,2])),triangles=len(faces),worldcover_samples=len(cover),worldcover_draped=len(vindex),worldcover_not_draped=len(cover)-len(vindex),vertical_scale=1,source_hashes={str(i.name):hashlib.sha256(i.read_bytes()).hexdigest() for i in (dem,wc)})
    # This checks preserved elevations before any rendering, not physical CFD accuracy.
    assert np.allclose(mesh[:,2]+meta['elevation_offset_m'],z,rtol=0,atol=1e-9)
    print('NATIVE_RELIEF',json.dumps(summary),flush=True)
    return dict(vertices=mesh.round(5).tolist(),faces=faces.tolist(),normals=normals.round(6).tolist(),classes=colors.tolist(),cover=np.c_[cxy[vindex],cz,cover[vindex,2]].round(5).tolist(),all_dem=np.c_[p[:,:2]-origin,p[:,2]].round(5).tolist(),all_cover=np.c_[cxy,cover[:,2]].round(5).tolist(),boundaries=boundaries,summary=summary)
