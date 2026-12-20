"""Upgrade existing replay HTML without changing model data or renderer.
Adds exact archived-frame navigation and avoids unnecessary paused redraws.
"""
from pathlib import Path
import sys

def upgrade(html):
    def replace(old,new):
        nonlocal html
        assert html.count(old)==1, f'Ambiguous or missing replay marker: {old[:100]}'
        html=html.replace(old,new,1)
    replace('<input id="seek" type="range" min="0" step=".05" value="0"',
            '<button id="prev-frame" type="button" aria-label="Estado anterior">‹</button><button id="next-frame" type="button" aria-label="Estado siguiente">›</button><input id="seek" type="range" min="0" step="any" value="0"')
    replace('let frameIndex=0;const visitedFrames=new Set();',
            '''const params=new URLSearchParams(location.search);
let frameIndex=0;
const requested=params.get("frame");
if(requested!==null&&/^\\d+$/.test(requested)){
 const i=Number(requested);if(Number.isSafeInteger(i)&&i<D.frames.length){frameIndex=i;t=D.frames[i].t;playing=false}
}
if(params.get("paused")==="1")playing=false;
$("play").textContent=playing?"Pausar":"Reproducir";
const visitedFrames=new Set();''')
    replace('let replayReady=false,replayError=null,seekEpoch=0,resetParticles=false;',
            '''let replayReady=false,replayError=null,seekEpoch=0,resetParticles=false,lastDrawKey="",pendingSeek=null;
function renderKey(){return JSON.stringify([t,frameIndex,W,H,yaw,pitch,zoom,panX,panY,...[...document.querySelectorAll("aside input,aside select")].map(e=>e.type==="checkbox"?e.checked:e.value)])}
function afterDraw(){lastDrawKey=renderKey();if(t===D.frames[frameIndex].t)visitedFrames.add(frameIndex);count++;if(pendingSeek&&pendingSeek.index===frameIndex&&pendingSeek.time===t){const p=pendingSeek;pendingSeek=null;p.resolve({index:frameIndex,time:t,count,visitedFrames:visitedFrames.size})}}
function exactFrame(i){
 if(!replayReady)return Promise.reject(Error("CFD viewer is not ready"));
 if(!Number.isSafeInteger(i)||i<0||i>=D.frames.length)return Promise.reject(Error("Invalid archived frame index"));
 if(pendingSeek){pendingSeek.reject(Error("Superseded archived-frame request"));pendingSeek=null}
 playing=false;$("play").textContent="Reproducir";frameIndex=i;t=D.frames[i].t;seekEpoch++;resetParticles=true;
 return new Promise((resolve,reject)=>{pendingSeek={index:i,time:t,resolve,reject}})
}
window.cfdStepTo=exactFrame;
function requestFrame(i){if(i<0||i>=D.frames.length)return;exactFrame(i).catch(e=>{if(!String(e).includes("Superseded"))playbackFailure(e)})}
$("prev-frame").onclick=()=>requestFrame(frameIndex-1);
$("next-frame").onclick=()=>requestFrame(frameIndex+1);''')
    replace('function playbackFailure(error){replayError=String(error);playing=false;$("error").textContent=replayError;console.error(error)}',
            'function playbackFailure(error){replayError=String(error);playing=false;if(pendingSeek){pendingSeek.reject(error);pendingSeek=null}$("error").textContent=replayError;console.error(error)}')
    replace('const selected=t;\n  await ensurePair(selected);',
            'const selected=t;\n  if(!playing&&!resetParticles&&lastDrawKey===renderKey()){requestAnimationFrame(tick);return}\n  await ensurePair(selected);')
    replace('draw(f);if(t===D.frames[frameIndex].t)visitedFrames.add(frameIndex);count++;',
            'draw(f);afterDraw();')
    replace('try{await ensurePair(t);init();replayReady=true;requestAnimationFrame(tick)}catch(e){playbackFailure(e)}',
            'try{await ensurePair(t);init();draw(pair(t));afterDraw();replayReady=true;requestAnimationFrame(tick)}catch(e){playbackFailure(e)}')
    # Legacy non-streamed viewers keep the equivalent exact seek and dirty redraw.
    replace('function tick(now){if(D.streamed){streamTick(now);return}let delta=',
            'function tick(now){if(D.streamed){streamTick(now);return}if(!playing&&!resetParticles&&lastDrawKey===renderKey()){last=now;requestAnimationFrame(tick);return}if(resetParticles){init();resetParticles=false}let delta=')
    replace('draw(pair(t));if(t===D.frames[frameIndex].t)visitedFrames.add(frameIndex);count++;requestAnimationFrame(tick)',
            'draw(pair(t));afterDraw();requestAnimationFrame(tick)')
    replace('$("seek").oninput=e=>{t=Number(e.target.value);',
            '$("seek").oninput=e=>{if(pendingSeek){pendingSeek.reject(Error("Superseded archived-frame request"));pendingSeek=null}t=Number(e.target.value);')
    return html

if __name__=='__main__':
    path=Path(sys.argv[1]);path.write_text(upgrade(path.read_text()))
