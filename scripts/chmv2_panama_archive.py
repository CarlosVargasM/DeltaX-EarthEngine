"""Lossless native CHMv2 pixel archive. No network access or resampling."""
import argparse
import gzip
import hashlib
import json
import sqlite3
from pathlib import Path

IDS = {"PA-PNM-01", "PA-ANCON-01", "PA-BIOMUSEO-01"}
TABLES = {
    "scope": "CREATE TABLE scope(id TEXT PRIMARY KEY,geometry TEXT,source_sha256 TEXT)",
    "tile": "CREATE TABLE tile(key TEXT PRIMARY KEY,url TEXT,crs TEXT,affine TEXT)",
    "progress": "CREATE TABLE progress(site TEXT,tile TEXT,status TEXT,expected INTEGER,valid INTEGER,error TEXT,PRIMARY KEY(site,tile))",
}
HEIGHT = "CREATE TABLE height(site TEXT,tile TEXT,row INTEGER,col INTEGER,height_m INTEGER,valid INTEGER,PRIMARY KEY(site,tile,row,col))"
RUNS = "CREATE TABLE height_runs(site TEXT,tile TEXT,row INTEGER,col_start INTEGER,heights BLOB,PRIMARY KEY(site,tile,row,col_start))"
ORDER = "site,tile,row,col"
def hashfile(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
def connect(path):
    return sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True)
def verify(db):
    if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        raise ValueError("SQLite integrity failure")
    if {r[0] for r in db.execute("SELECT id FROM scope")} != IDS:
        raise ValueError("Scope IDs mismatch")
    p = list(db.execute("SELECT site,tile,status,expected,valid,error FROM progress ORDER BY site,tile"))
    if any(status != "done" or not expected or valid is None or not 0 < valid <= expected or error for _,_,status,expected,valid,error in p):
        raise ValueError("Incomplete pixel recovery")
    return p
def metadata(source, target):
    for t, ddl in TABLES.items():
        target.execute(ddl)
        rows = source.execute(f"SELECT * FROM {t}").fetchall()
        target.executemany(f"INSERT INTO {t} VALUES({','.join('?' for _ in rows[0])})", rows)
def logical_digest(db):
    """Hash ordered metadata and native height rows, independent of SQLite page layout."""
    h = hashlib.sha256()
    for table, order in (("scope","id"),("tile","key"),("progress","site,tile"),("height",ORDER)):
        for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}"):
            h.update(json.dumps(row, ensure_ascii=False, separators=(",",":")).encode() + b"\n")
    return h.hexdigest()
def validate_height(db):
    p = verify(db)
    if db.execute("SELECT count(*) FROM height WHERE valid NOT IN (0,1) OR (valid=1 AND (height_m IS NULL OR height_m<0 OR height_m>254)) OR (valid=0 AND height_m IS NOT NULL)").fetchone()[0]:
        raise ValueError("Invalid native height encoding")
    actual = list(db.execute("SELECT site,tile,count(*),sum(valid) FROM height GROUP BY site,tile ORDER BY site,tile"))
    if actual != [(s,t,e,v) for s,t,_,e,v,_ in p]:
        raise ValueError("Pixel counts do not match recovery")
    return [{"site":s,"tile":t,"expected":e,"valid":v} for s,t,e,v in actual]
def pack(src, out, source_zip_sha):
    source = connect(src)
    coverage = validate_height(source)
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    temp = out / "packed.sqlite"
    if temp.exists(): raise FileExistsError(temp)
    with sqlite3.connect(temp) as target:
        metadata(source,target)
        target.execute(RUNS)
        last=None; start=0; vals=bytearray()
        def flush():
            if last is not None:
                target.execute("INSERT INTO height_runs VALUES(?,?,?,?,?)", (*last,start,bytes(vals)))
        for s,t,r,c,v,valid in source.execute(f"SELECT * FROM height ORDER BY {ORDER}"):
            key=(s,t,r)
            if key!=last or c!=start+len(vals):
                flush(); last=key; start=c; vals=bytearray()
            vals.append(v if valid else 255)
        flush()
        target.commit()
        verify(target)
    tar=out/"native.sqlite.gz"
    with temp.open("rb") as f, tar.open("wb") as g:
        with gzip.GzipFile(fileobj=g,mode="wb",mtime=0,filename="") as z:
            for b in iter(lambda:f.read(1024*1024),b""): z.write(b)
    temp.unlink()
    manifest={"schema":1,"product":"Meta/WRI CHMv2","source":"https://registry.opendata.aws/dataforgood-fb-forestsv2/","license":"CC BY 4.0","acquisition_date":None,"scope":"Operational Panama monitoring polygons, not legal boundaries","encoding":"gzip SQLite height_runs; 255=invalid, original valid integer metres 0..254; each run starts at native column","archive_sha256":hashfile(tar),"original_sqlite_sha256":hashfile(src),"original_artifact_zip_sha256":source_zip_sha,"logical_sha256":logical_digest(source),"coverage":coverage,"parts":[]}
    with tar.open("rb") as f:
        for i,b in enumerate(iter(lambda:f.read(65536),b"")):
            name=f"native.sqlite.gz.part-{i:03d}"
            (out/name).write_bytes(b)
            manifest["parts"].append({"path":name,"sha256":hashlib.sha256(b).hexdigest(),"size":len(b)})
    tar.unlink()
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(json.dumps(manifest,indent=2))
def restore(directory, dest):
    directory=Path(directory); dest=Path(dest)
    manifest=json.loads((directory/"manifest.json").read_text())
    if manifest["schema"]!=1 or not manifest["parts"]: raise ValueError("Invalid manifest")
    data=bytearray()
    for part in manifest["parts"]:
        content=(directory/part["path"]).read_bytes()
        if len(content)!=part["size"] or hashlib.sha256(content).hexdigest()!=part["sha256"]:
            raise ValueError("Part checksum mismatch")
        data.extend(content)
    if hashlib.sha256(data).hexdigest()!=manifest["archive_sha256"]:
        raise ValueError("Archive checksum mismatch")
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists(): raise FileExistsError(dest)
    temp=dest.with_suffix(".packed.sqlite")
    temp.write_bytes(gzip.decompress(data))
    try:
        source=connect(temp); verify(source)
        with sqlite3.connect(dest) as target:
            metadata(source,target); target.execute(HEIGHT)
            for s,t,r,c,vals in source.execute("SELECT * FROM height_runs ORDER BY site,tile,row,col_start"):
                target.executemany("INSERT INTO height VALUES(?,?,?,?,?,?)",((s,t,r,c+i,None if v==255 else v,int(v!=255)) for i,v in enumerate(vals)))
            target.commit()
            if validate_height(target)!=manifest["coverage"] or logical_digest(target)!=manifest["logical_sha256"]:
                raise ValueError("Restored logical data differs from original")
        print("Verified",manifest["logical_sha256"],manifest["coverage"])
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        temp.unlink(missing_ok=True)
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="cmd",required=True)
    p=sub.add_parser("pack"); p.add_argument("source"); p.add_argument("directory"); p.add_argument("artifact_zip_sha256")
    p=sub.add_parser("restore");p.add_argument("directory"); p.add_argument("output")
    args=parser.parse_args()
    if args.cmd=="pack": pack(args.source,args.directory,args.artifact_zip_sha256)
    else: restore(args.directory,args.output)
