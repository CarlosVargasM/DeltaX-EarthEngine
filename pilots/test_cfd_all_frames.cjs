const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:850}});
  page.setDefaultTimeout(0);
  const errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error('CFD_PAGE_ERROR',e.message)});
  const wanted=Number(fs.readFileSync(process.argv[3],'utf8'));
  const start=Number(process.argv[4]??0),end=Number(process.argv[5]??wanted);
  assert(Number.isSafeInteger(start)&&Number.isSafeInteger(end)&&0<=start&&start<end&&end<=wanted);
  const url=new URL(process.argv[2]);url.searchParams.set('frame',String(start));url.searchParams.set('paused','1');
  console.log('CFD_SHARD_START',start,end,wanted);
  await page.goto(url.toString());
  await page.waitForFunction(()=>window.cfdState?.().error||window.cfdReplaySnapshot?.data.frames&&window.cfdState?.().ready,null,{polling:500});
  const initial=await page.evaluate(()=>cfdState());assert.equal(initial.error,null);assert.equal(initial.playing,false);
  const times=await page.evaluate(()=>window.cfdReplaySnapshot.data.frames.map(f=>f.t));assert.equal(times.length,wanted);
  let previous=initial.count;
  for(let index=start;index<end;index++){
   console.log('CFD_DRAW_BEGIN',index,times[index]);
   const result=await page.evaluate(i=>window.cfdStepTo(i),index);
   assert.equal(result.index,index);assert.equal(result.time,times[index]);assert(result.count>previous);previous=result.count;
   const state=await page.evaluate(()=>({state:cfdState(),drawnTime:window.cfdReplaySnapshot.time,canvasWidth:document.getElementById('view').width,canvasHeight:document.getElementById('view').height}));
   assert.equal(state.state.error,null);assert.equal(state.state.frameIndex,index);assert.equal(state.drawnTime,times[index]);assert(state.canvasWidth>0&&state.canvasHeight>0);assert.equal(state.state.playing,false);
   console.log('CFD_RENDERED_ARCHIVED_STATE',index+1,wanted,times[index]);
   fs.appendFileSync('frame-evidence.jsonl',JSON.stringify({index,time_s:times[index],drawCount:result.count})+'\n');
  }
  assert.deepEqual(errors,[]);
  console.log('CFD_SHARD_COMPLETE',start,end,wanted);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
