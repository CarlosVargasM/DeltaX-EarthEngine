const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']});
 try{
  const context=await browser.newContext({permissions:['geolocation','camera'],viewport:{width:900,height:700}});
  const page=await context.newPage(),errors=[];
  page.on('pageerror',e=>{errors.push(e.message);console.error('AR_PAGE_ERROR',e.message)});page.setDefaultTimeout(0);
  // Give the headless sensor a deterministic permission response if one is
  // required. The actual browser event and the production listener are tested.
  await page.addInitScript(()=>{const api=window.DeviceOrientationEvent;if(api&&typeof api.requestPermission==='function')Object.defineProperty(api,'requestPermission',{configurable:true,value:async()=> 'granted'})});
  await page.goto(process.argv[2]);
  await page.waitForFunction(()=>window.cfdState?.().error||window.cfdReplaySnapshot?.data.geo&&window.cfdState?.().ready,null,{timeout:0});
  assert.equal(await page.evaluate(()=>cfdState().error),null);
  if(await page.evaluate(()=>cfdState().playing))await page.locator('#play').click();
  console.log('CFD_AR_TEST_READY');
  const location=await page.evaluate(()=>{
   const D=window.cfdReplaySnapshot.data,i=D.inside.findIndex(x=>x===1);
   if(i<0)throw Error('No in-domain CFD cell');
   return {latitude:D.geo.lat[i],longitude:D.geo.lon[i],accuracy:1};
  });
  await context.setGeolocation(location);
  await page.locator('#cfd-ar-open').click();console.log('CFD_AR_TEST_CAMERA_OPEN');
  await page.waitForFunction(()=>window.cfdState?.().error||document.querySelector('#cfd-ar-info')?.textContent.includes('Celda más próxima'));assert.equal(await page.evaluate(()=>cfdState().error),null);console.log('CFD_AR_TEST_GPS_OK');
  await page.waitForFunction(()=>['installed','denied'].includes(document.querySelector('#cfd-ar')?.dataset.orientationListener),null,{timeout:120000});
  assert.equal(await page.locator('#cfd-ar').getAttribute('data-orientation-listener'),'installed');
  const compass=await page.evaluate(()=>{const e=new Event('deviceorientationabsolute');Object.defineProperties(e,{absolute:{value:true},alpha:{value:90},beta:{value:90},gamma:{value:0}});window.dispatchEvent(e);return {heading:document.querySelector('#cfd-ar').dataset.heading,label:document.querySelector('#cfd-ar-heading')?.textContent}});
  assert.equal(compass.heading,'270');assert(compass.label.includes('270°'));console.log('CFD_AR_TEST_COMPASS_OK',JSON.stringify(compass));
  await page.waitForFunction(()=>document.querySelector('#cfd-ar')?.dataset.cameraStatus==='unavailable'||document.getElementById('cfd-ar-video')?.srcObject?.getVideoTracks().some(t=>t.readyState==='live'),null,{timeout:120000});
  assert.equal(await page.locator('#cfd-ar').getAttribute('data-camera-status'),'stream');
  console.log('CFD_AR_TEST_VIDEO_OK');
  const s=await page.evaluate(()=>({info:document.querySelector('#cfd-ar-info').textContent,note:document.querySelector('#cfd-ar-note').textContent,geo:window.cfdReplaySnapshot.data.geo.crs,stream:document.getElementById('cfd-ar-video').srcObject.getTracks().map(t=>t.readyState)}));
  assert(s.info.includes('Viento CFD')&&s.info.includes('Lluvia CFD')&&s.info.includes('Agua CFD'));assert(s.note.includes('no anclaje óptico'));assert(s.stream.every(x=>x==='live'));assert.equal(s.geo,'EPSG:32617');
  await page.locator('#cfd-ar-lang').click();await page.waitForFunction(()=>document.querySelector('#cfd-ar-info').textContent.includes('Nearest cell'));
  await page.evaluate(()=>{window.testARTracks=document.getElementById('cfd-ar-video').srcObject.getTracks()});
  await page.locator('#cfd-ar-close').click();
  assert(await page.locator('#cfd-ar').isHidden());assert(await page.evaluate(()=>window.testARTracks.every(t=>t.readyState==='ended')));
  assert.deepEqual(errors,[]);
  console.log('CFD_AR_BROWSER_OK',JSON.stringify({coordinates:true,syntheticCamera:true,syntheticCompass:true,windWaterRain:true,language:true,cameraCleanup:true,opticalAnchoring:false}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
