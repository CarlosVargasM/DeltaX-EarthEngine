"""Extract already stored GitHub artifact with a range-backed ZIP reader.
Handles ZIP64 and stored entries with data descriptors; never exposes the signed URL.
"""
import io, os, re, sys, zipfile, shutil
from pathlib import Path
import requests

class RemoteZip(io.RawIOBase):
    def __init__(self,get_url):
        super().__init__()
        self.get_url=get_url;self.url=get_url();self.s=requests.Session();self.pos=0;self.cache=b'';self.cache_at=0
        r=self.s.get(self.url,headers={'Range':'bytes=0-0','Accept-Encoding':'identity'},stream=True,timeout=(30,120))
        try:
            if r.status_code!=206:raise RuntimeError('Artifact storage does not provide HTTP byte ranges: '+str(r.status_code))
            self.length=int(r.headers['Content-Range'].rsplit('/',1)[1])
        finally:r.close()
    def readable(self):return True
    def seekable(self):return True
    def tell(self):return self.pos
    def seek(self,offset,whence=0):
        p=offset if whence==0 else self.pos+offset if whence==1 else self.length+offset
        if p<0:raise OSError('Negative seek')
        self.pos=p;return p
    def read(self,n=-1):
        if self.pos>=self.length:return b''
        n=self.length-self.pos if n<0 else min(n,self.length-self.pos)
        if not n:return b''
        out=bytearray()
        while len(out)<n:
            if not(self.cache_at<=self.pos<self.cache_at+len(self.cache)):
                start=self.pos
                stop=min(self.length-1,start+max(8*1024*1024,n-len(out))-1)
                try:
                    headers={'Range':f'bytes={start}-{stop}','Accept-Encoding':'identity'}
                    r=self.s.get(self.url,headers=headers,timeout=(30,180))
                    if r.status_code in (401,403):
                        r.close();self.url=self.get_url()
                        r=self.s.get(self.url,headers=headers,timeout=(30,180))
                    if r.status_code!=206 or len(r.content)!=stop-start+1:raise RuntimeError('Unexpected artifact range response '+str(r.status_code))
                    self.cache=r.content; self.cache_at=start
                except requests.RequestException as e:
                    raise RuntimeError('Artifact range request failed: '+type(e).__name__) from None
            index=self.pos-self.cache_at
            part=self.cache[index:index+(n-len(out))]
            if not part:raise IOError('Empty range')
            out.extend(part);self.pos+=len(part)
        return bytes(out)
    def close(self):
        if not self.closed:self.s.close()
        super().close()

if __name__=='__main__':
    repo=os.environ['GITHUB_REPOSITORY'];artifact=int(os.environ['ARTIFACT'])
    api=f'https://api.github.com/repos/{repo}/actions/artifacts/{artifact}/zip'
    def get_url():
        r=requests.get(api,headers={'Authorization':'Bearer '+os.environ['GH_TOKEN'],'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'},allow_redirects=False,timeout=30)
        if r.status_code not in (301,302,303,307,308) or 'Location' not in r.headers:raise RuntimeError('Artifact redirect failed: '+str(r.status_code))
        return r.headers['Location']
    with RemoteZip(get_url) as remote,zipfile.ZipFile(remote) as archive:
        members=archive.infolist()
        first=os.environ.get('FRAME_START');last=os.environ.get('FRAME_END')
        bounds=None
        if first is not None or last is not None:
            assert first is not None and last is not None
            first,last=int(first),int(last)
            assert 0<=first<last
            # Exact t[i] pairs with the preceding state (frame 0 requires 1).
            # Retain a one-state overlap; never truncate the registered data.
            bounds=(max(0,first-1),max(2,last))
        selected=0
        for member in sorted(members,key=lambda f:f.header_offset):
            relative=Path(member.filename)
            match=re.fullmatch('frame_([0-9]+)[.]f64[.]gz',relative.name)
            if bounds and match:
                idx=int(match.group(1))
                if not bounds[0]<=idx<bounds[1]:continue
                selected+=1
            assert not relative.is_absolute() and '..' not in relative.parts
            dst=Path('saved')/relative
            if member.is_dir():dst.mkdir(parents=True,exist_ok=True);continue
            dst.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(member) as src,dst.open('wb') as out:shutil.copyfileobj(src,out,4*1024*1024)
            print('ZIP_MEMBER_VERIFIED',member.filename,member.file_size,flush=True)
        if bounds:
            assert selected==bounds[1]-bounds[0], (selected,bounds)
            print('SAVED_FRAME_RANGE_VERIFIED',bounds,selected,flush=True)
