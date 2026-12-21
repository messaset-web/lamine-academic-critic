(()=>{"use strict";
const toggle=document.getElementById("soundToggle");
if(!toggle||toggle.dataset.ready==="1")return;
toggle.dataset.ready="1";
let enabled=true,ctx=null,last=0;
try{enabled=localStorage.getItem("lamine-ui-sounds")!=="off"}catch(e){}
function paint(){toggle.textContent=enabled?"🔊 صوت الواجهة":"🔇 الصوت متوقف";toggle.setAttribute("aria-pressed",String(enabled));toggle.title=enabled?"إيقاف أصوات الواجهة":"تشغيل أصوات الواجهة"}
function drop(){
 if(!enabled)return;
 const now=Date.now();if(now-last<65)return;last=now;
 try{
  const AC=window.AudioContext||window.webkitAudioContext;if(!AC)return;
  if(!ctx)ctx=new AC();if(ctx.state==="suspended")ctx.resume();
  const t=ctx.currentTime;
  const osc=ctx.createOscillator(),gain=ctx.createGain(),tone=ctx.createOscillator(),toneGain=ctx.createGain();
  osc.type="sine";osc.frequency.setValueAtTime(1180,t);osc.frequency.exponentialRampToValueAtTime(470,t+.105);
  gain.gain.setValueAtTime(.0001,t);gain.gain.exponentialRampToValueAtTime(.105,t+.008);gain.gain.exponentialRampToValueAtTime(.0001,t+.19);
  tone.type="sine";tone.frequency.setValueAtTime(1860,t+.012);tone.frequency.exponentialRampToValueAtTime(920,t+.075);
  toneGain.gain.setValueAtTime(.0001,t);toneGain.gain.exponentialRampToValueAtTime(.022,t+.012);toneGain.gain.exponentialRampToValueAtTime(.0001,t+.105);
  osc.connect(gain).connect(ctx.destination);tone.connect(toneGain).connect(ctx.destination);
  osc.start(t);osc.stop(t+.2);tone.start(t);tone.stop(t+.12);
 }catch(e){}
}
toggle.addEventListener("click",e=>{e.stopPropagation();enabled=!enabled;try{localStorage.setItem("lamine-ui-sounds",enabled?"on":"off")}catch(err){}paint();if(enabled)drop()});
document.addEventListener("pointerdown",e=>{if(e.target.closest("#soundToggle"))return;if(e.target.closest("button,select,input,textarea,summary,[role='button'],a[href]"))drop()},true);
document.addEventListener("click",e=>{if(e.detail===0&&e.target.closest("button,select,input,textarea,summary,[role='button'],a[href]")&&!e.target.closest("#soundToggle"))drop()},true);
paint();
})();