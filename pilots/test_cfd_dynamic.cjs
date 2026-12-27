const {chromium}=require('playwright');
const {pathToFileURL}=require('url');
const assert=require('assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
try{const page=await browser.newPage({viewport:{width:1280,height:850}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
page.setDefaultTimeout(0);
const report=setInterval(async()=>{try{console.log('REPLAY_TEST_PROGRESS',JSON.stringify(await page.evaluate(()=>window.cfdState?.()))) }catch(e){console.log('REPLAY_TEST_PROGRESS_UNAVAILABLE',e.message)}},30000);report.unref();
page.on('crash',()=>console.error('REPLAY_PAGE_CRASH'));
console.log('REPLAY_TEST_OPEN');await page.goto(/^https?:/.test(process.argv[2])?process.argv[2]:pathToFileURL(require('path').resolve(process.argv[2])).href);await page.waitForFunction(()=>window.cfdState&&(cfdState().error||cfdState().ready&&cfdState().count>10));assert.equal(await page.evaluate(()=>cfdState().error),null);
// East must stay clockwise from north; otherwise the territory is a mirror image.
assert(await page.evaluate(()=>{const o=project(0,0,0),e=project(1,0,0),n=project(0,1,0);return (n[0]-o[0])*(e[1]-o[1])-(n[1]-o[1])*(e[0]-o[0])>0}),'mirrored territory');
const a=await page.evaluate(()=>cfdState());console.log('REPLAY_TEST_READY',JSON.stringify(a));await page.waitForFunction(n=>cfdState().error||cfdState().advances>n+100,a.advances);assert.equal(await page.evaluate(()=>cfdState().error),null);const b=await page.evaluate(()=>cfdState());
assert(b.wind>0&&b.advances>a.advances);assert.notDeepEqual(a.first,b.first);
await page.locator('#play').click();const p=await page.evaluate(()=>cfdState());await page.waitForTimeout(250);const q=await page.evaluate(()=>cfdState());assert.equal(q.time,p.time);assert.equal(q.advances,p.advances);
await page.mouse.move(630,400);await page.mouse.down();await page.mouse.move(755,440,{steps:10});await page.mouse.up();assert.notEqual((await page.evaluate(()=>cfdState())).yaw,p.yaw);
await page.mouse.wheel(0,-250);await page.waitForFunction(z=>cfdState().error||cfdState().zoom>z,p.zoom);assert.equal(await page.evaluate(()=>cfdState().error),null);await page.locator('#wind').uncheck();assert.equal(await page.locator('#wind').isChecked(),false);await page.locator('#wind').check();
await page.locator('#seek').evaluate(el=>{el.value=15;el.dispatchEvent(new Event('input',{bubbles:true}))});assert.equal((await page.evaluate(()=>cfdState())).time,15);await page.locator('#play').click();
clearInterval(report);assert.deepEqual(errors,[]);console.log('BROWSER_OK',JSON.stringify({advected:b.advances-a.advances,wind:b.wind,water:b.water,rain:b.rain,rotation:true,zoom:true,pause:true,seek:true,layers:true}));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
