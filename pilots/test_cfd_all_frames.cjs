const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1280,height:850}});
  page.setDefaultTimeout(0);
  page.on('pageerror',e=>console.error('CFD_PAGE_ERROR',e.message));
  await page.goto(process.argv[2]);
  await page.waitForFunction(()=>window.cfdState?.().error||window.cfdReplaySnapshot?.data.frames&&window.cfdState?.().ready);
  assert.equal(await page.evaluate(()=>cfdState().error),null);
  if(await page.evaluate(()=>cfdState().playing))await page.locator('#play').click();
  const times=await page.evaluate(()=>window.cfdReplaySnapshot.data.frames.map(f=>f.t));
  const wanted=Number(fs.readFileSync(process.argv[3],'utf8'));
  assert.equal(times.length,wanted);
  for(let index=0;index<times.length;index++){
   const t=times[index];
   const before=await page.evaluate(()=>cfdState().count);
   await page.locator('#seek').evaluate((el,t)=>{el.step='any';el.value=String(t);el.dispatchEvent(new Event('input',{bubbles:true}))},t);
   await page.waitForFunction(({t,index,before})=>cfdState().error||cfdState().count>before&&cfdState().frameIndex===index&&window.cfdReplaySnapshot.time===t,{t,index,before});
   const state=await page.evaluate(()=>cfdState());
   assert.equal(state.error,null);assert.equal(state.frameIndex,index);assert.equal(state.time,t);
   console.log('CFD_RENDERED_ARCHIVED_STATE',index+1,wanted,t);
   fs.appendFileSync('frame-evidence.jsonl',JSON.stringify({index,time_s:t,drawCount:state.count})+'\n');
  }
  console.log('ALL_FRAMES_RENDERED',wanted);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
