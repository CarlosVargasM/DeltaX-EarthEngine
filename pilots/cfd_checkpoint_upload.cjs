// Run the existing physical solver and archive its full NPZ states as soon as they are ready.
const fs = require('fs');
const path = require('path');
const {spawn} = require('child_process');
const {DefaultArtifactClient} = require('@actions/artifact');
const artifact = new DefaultArtifactClient();
module.exports = async function () {
  const out=path.resolve('recovery'), ready=path.resolve('ready');
  fs.mkdirSync(ready,{recursive:true});
  const prefix='CFD-10m-'+process.env.SITE+'-dz'+process.env.DZ+'-attempt'+process.env.GITHUB_RUN_ATTEMPT;
  const child=spawn('python',['-u','pilots/panama_cfd_recovery.py','--root','baseline','--territory',process.env.SITE,'--dz',process.env.DZ,'--out',out,'--ready',ready],{stdio:'inherit'});
  let done=false,code=null,childError=null;
  child.on('error',e=>{childError=e;done=true});
  child.on('exit',c=>{code=c;done=true});
  let part=0, uploaded=0;
  const interval=()=>new Promise(r=>setTimeout(r,500));
  const remaining=()=>fs.readdirSync(ready).filter(s=>/^\d+\.json$/.test(s)).sort();
  try {
    while (!done || remaining().length) {
      const pending=remaining();
      if (pending.length>=4 || (done&&pending.length)) {
        const group=pending.slice(0,4);
        const records=group.map(n=>JSON.parse(fs.readFileSync(path.join(ready,n),'utf8')));
        const files=records.map(r=>r.file);
        if(files.some(f=>!f.startsWith(out+path.sep)||!fs.existsSync(f)))throw Error('missing local snapshot');
        const name=prefix+'-part-'+String(part).padStart(5,'0');
        const ledger=path.join(out,'checkpoint-index',String(part).padStart(5,'0')+'.json');
        fs.mkdirSync(path.dirname(ledger),{recursive:true});
        fs.writeFileSync(ledger,JSON.stringify(records.map(({file,...r})=>({...r,path:path.relative(out,file)})),null,2));
        const upload=[...files,ledger];
        if(part===0)upload.push(path.join(out,'source_provenance.json'),path.join(out,'archived_layers.npz'));
        const resp=await artifact.uploadArtifact(name,upload,out,{compressionLevel:0});
        if(!resp.id)throw Error('artifact not confirmed: '+name);
        // Successful remote finalization is required before deleting a local snapshot.
        for(let i=0;i<files.length;i++){fs.unlinkSync(files[i]);fs.unlinkSync(path.join(ready,group[i]))}
        uploaded+=files.length;part++;
        console.log('CFD_DURABLE_CHUNK',name,resp.id,'frames',uploaded);
      } else await interval();
    }
    if(childError)throw childError;
    if(code!==0)throw Error('CFD solver exit code '+code+'; '+uploaded+' states retained');
    const manifests=fs.readdirSync(path.join(out,'runs')).map(r=>path.join(out,'runs',r,'manifest.json')).filter(fs.existsSync);
    if(manifests.length!==1)throw Error('Missing final numerical manifest');
    const m=JSON.parse(fs.readFileSync(manifests[0],'utf8'));
    if(uploaded!==m.diagnostics.steps+1)throw Error('Incomplete durable snapshots: '+uploaded);
    console.log('CFD_DURABLE_COMPLETE',uploaded,m.run_id);
  }catch(e){if(!done)child.kill('SIGTERM');throw e}
};
