from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import subprocess,re,hashlib,os,json,time,tempfile
BASE="https://smithsonian.dataone.org/datasets/ALS_Panama_2023/05_Parque_Natural_Metropolitano/08_Orthophoto/Tiles/TIFF/"
NAMES=[f"_PAN_2023_{x}_{y}.tif" for x,y in [(659500,994000),(659500,994500),(660000,994000),(660000,994500)]]
ROOT=Path("pnm-orthophotos"); ROOT.mkdir(exist_ok=True)
def head(name):
    h=subprocess.check_output(["curl","-fsSI","--max-time","20",BASE+name],text=True)
    size=int(re.findall(r"(?im)^content-length:\s*(\d+)",h)[-1]); etag=re.findall(r"(?im)^etag:\s*([^\r\n]+)",h)[-1]
    print(name,size,etag,flush=True);return name,size,etag
def fetch(item):
    name,size,etag,start,end=item
    p=ROOT/(name+f".chunk-{start:012d}")
    if p.exists() and p.stat().st_size==end-start+1: return name,start
    for n in range(3):
        with tempfile.NamedTemporaryFile() as h:
            r=subprocess.run(["curl","-fsS","--max-time","35","-D",h.name,"-H",f"If-Match: {etag}","-r",f"{start}-{end}",BASE+name,"-o",str(p)],capture_output=True,text=True)
            headers=Path(h.name).read_text()
            if r.returncode==0 and re.search(rf"(?im)^content-range:\s*bytes {start}-{end}/{size}\s*$",headers) and etag in headers and p.stat().st_size==end-start+1:
                return name,start
        p.unlink(missing_ok=True)
        time.sleep(n+1)
    raise RuntimeError(f"{name} {start}-{end}: {r.stderr}, {headers[-600:]}")
with ThreadPoolExecutor(max_workers=4) as ex: heads=list(ex.map(head,NAMES))
block=4*1024**2
tasks=[(name,size,etag,s,min(s+block,size)-1) for name,size,etag in heads for s in range(0,size,block)]
print("segments:",len(tasks),flush=True)
with ThreadPoolExecutor(max_workers=8) as ex:
    futures=[ex.submit(fetch,t) for t in tasks]
    for i,f in enumerate(as_completed(futures),1):
        f.result()
        if i%5==0 or i==len(tasks): print(f"segments validated: {i}/{len(tasks)}",flush=True)
out=[]
for name,size,etag in heads:
    sha=hashlib.sha256()
    with (ROOT/name).open("wb") as dst:
        for s in range(0,size,block):
            p=ROOT/(name+f".chunk-{s:012d}"); b=p.read_bytes(); dst.write(b);sha.update(b)
    assert (ROOT/name).stat().st_size==size
    out.append(dict(name=name,url=BASE+name,bytes=size,etag=etag,sha256=sha.hexdigest()))
    for s in range(0,size,block): (ROOT/(name+f".chunk-{s:012d}")).unlink()
    print(out[-1],flush=True)
(ROOT/"download-manifest.json").write_text(json.dumps(out,indent=2))
