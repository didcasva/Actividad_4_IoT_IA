#pragma once
#include <pgmspace.h>

static const char CAMERA_PAGE[] PROGMEM = R"PAGE(<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ruta Salud · Cámara</title>
<style>
:root{color-scheme:light;font-family:system-ui,-apple-system,Segoe UI,sans-serif;color:#18323c;background:#edf2f2}
*{box-sizing:border-box}body{margin:0}header{background:#153e46;color:#fff;padding:24px max(6vw,20px)}
.brand{font-size:13px;letter-spacing:.16em;text-transform:uppercase;color:#a9d8cd}h1{font-size:clamp(24px,4vw,34px);margin:8px 0 6px;letter-spacing:-.04em}
header p{color:#cae1de;font-size:14px;margin:0;line-height:1.6}main{max-width:1080px;margin:30px auto;padding:0 20px}
.top{display:flex;gap:12px;align-items:center;justify-content:space-between;margin-bottom:18px}.tag{font-size:12px;font-weight:650;color:#46646b}
.status{display:flex;gap:8px;align-items:center;font-size:13px}.dot{width:8px;height:8px;border-radius:100%;background:#a77a23}.online .dot{background:#19866c}.offline .dot{background:#bd4c40}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:22px}.panel{background:#fff;border:1px solid #d6e0df;border-radius:16px;overflow:hidden;box-shadow:0 4px 20px #193b4210}
.viewer{aspect-ratio:4/3;background:#122a32;display:grid;place-items:center;position:relative}.viewer img{width:100%;height:100%;object-fit:contain;display:none}.viewer svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.placeholder{padding:30px;text-align:center;color:#c2d5d8;font-size:14px;line-height:1.7}
.controls{padding:18px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}button,.download{font:inherit;font-size:14px;font-weight:650;border:0;border-radius:9px;padding:11px 16px;cursor:pointer;text-decoration:none;display:inline-block}
button{background:#166b60;color:#fff}button:disabled{opacity:.55;cursor:wait}.download{background:#e8efed;color:#254b48}.download[aria-disabled=true]{opacity:.45;pointer-events:none}
.auto{display:flex;gap:7px;align-items:center;font-size:13px;margin-left:auto;color:#49616a}.auto input{accent-color:#166b60;width:16px;height:16px}.caption{padding:0 18px 18px;color:#657a80;font-size:12px;min-height:34px}
aside{padding:22px}h2{font-size:15px;margin:0 0 20px}.detail{padding:13px 0;border-top:1px solid #edf1f0}.detail span{display:block;font-size:12px;color:#6a8086;margin-bottom:5px}.detail strong{font-size:15px;font-weight:600;overflow-wrap:anywhere}
.note{font-size:12px;color:#6a8086;line-height:1.7;margin-top:18px}.message{font-size:13px;line-height:1.6;margin:16px 0;min-height:22px;color:#536d75}.message.error{color:#a13c32}footer{color:#71848a;font-size:12px;padding:22px 0}
.analysis{padding:0 18px 18px}.analysis h2{margin:0 0 8px}.analysis p{font-size:13px;line-height:1.6}.analysis img{width:144px;height:144px;image-rendering:pixelated;border:1px solid #b9ceca;border-radius:8px;display:none}.model-status{color:#657a80}
button:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid #d39b30;outline-offset:4px}
@media(max-width:720px){.layout{grid-template-columns:1fr}.auto{margin-left:0;width:100%;padding-top:6px}main{margin-top:20px}aside{display:grid;grid-template-columns:1fr 1fr;gap:0 20px}aside h2,.note{grid-column:1/-1}}
</style></head>
<body>
<header><div class="brand">Ruta Salud / CAM01</div><h1>Una mirada a la unidad</h1><p>Consulta la cámara y guarda imágenes desde tu red local.</p></header>
<main>
<div class="top"><span class="tag">MONITOREO VISUAL</span><div class="status" id="connection" role="status"><i class="dot"></i><span id="connectionText">Conectando…</span></div></div>
<div class="layout">
<section class="panel" aria-label="Vista de la cámara">
<div class="viewer"><div class="placeholder" id="placeholder">La primera imagen aparecerá aquí.<br>También puedes solicitar una foto cuando la necesites.</div><img id="photo" alt="Última captura de la ESP32-CAM"><svg id="overlay" viewBox="0 0 1600 1200" aria-label="Detecciones sobre la imagen"></svg></div>
<div class="controls"><button id="capture">Tomar foto</button><button id="infer" disabled>Analizar ampolletas</button><a id="download" class="download" aria-disabled="true">Descargar foto</a><a id="original" class="download" aria-disabled="true" target="_blank" rel="noopener">Ver tamaño original</a><label class="auto"><input id="live" type="checkbox">Actualizar automáticamente</label></div>
<div class="caption" id="caption">Aún no hay una captura.</div>
<section class="analysis" aria-label="Análisis de ampolletas"><h2>Detector de ampolletas · demo R3</h2><p id="modelStatus" class="model-status">Consultando el modelo…</p><p>Coloca la ampolleta completa en el centro, con buena luz y la cámara inmóvil.</p><p id="result" role="status" aria-live="polite">Pulsa Analizar ampolletas para obtener una detección.</p><img id="modelInput" alt="Zona central en gris que recibe el detector"></section></section>
<aside class="panel"><h2>Estado de la cámara</h2>
<div class="detail"><span>Sensor</span><strong id="sensor">—</strong></div>
<div class="detail"><span>Resolución</span><strong id="resolution">—</strong></div>
<div class="detail"><span>Calidad</span><strong>JPEG de alta calidad</strong></div>
<div class="detail"><span>Señal Wi-Fi</span><strong id="signal">—</strong></div>
<div class="detail"><span>Fotos enviadas</span><strong id="count">—</strong></div>
<div class="detail"><span>Dirección local</span><strong id="address">—</strong></div>
<p class="note">El flash permanece apagado. Apunta la cámara a una escena iluminada.</p></aside>
</div><p id="message" class="message" role="status" aria-live="polite"></p>
<footer>Ruta Salud · Actividad 4 · Cámara conectada a la red local</footer>
</main>
<script>
const byId=id=>document.getElementById(id);
let busy=false, imageUrl=null, liveTimer=null, modelReady=false;
function message(text,error=false){byId('message').textContent=text;byId('message').classList.toggle('error',error);}
async function request(url,format='json',method='GET'){const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),format==='blob'||method==='POST'?65000:15000);try{const response=await fetch(url,{method,cache:'no-store',signal:controller.signal});if(!response.ok)throw new Error(await response.text());return format==='blob'?await response.blob():await response.json();}finally{clearTimeout(timer);}}
async function updateStatus(){
  try{const s=await request('/status');
    byId('connection').className='status '+(s.camera_ready&&s.wifi_connected?'online':'offline');
    byId('connectionText').textContent=s.camera_ready?'Cámara disponible':'Error de cámara';
    byId('sensor').textContent=s.sensor_pid===38?'OV2640':'Sensor '+s.sensor_pid;
    byId('resolution').textContent=s.width+' × '+s.height;
    byId('signal').textContent=s.rssi_dbm+' dBm';byId('count').textContent=s.frames_ok;
    byId('address').textContent=s.ip;
    modelReady=s.model_ready===true;byId('infer').disabled=busy||!modelReady;
    byId('modelStatus').textContent=modelReady?'Modelo de demostración R3 disponible.':'El modelo todavía no está disponible.';
  }catch(error){byId('connection').className='status offline';byId('connectionText').textContent='Sin conexión';throw error;}
}
async function capture(){
  if(busy)return;setBusy(true,'capture');
  try{const blob=await request('/capture?t='+Date.now(),'blob');if(!blob.type.startsWith('image/jpeg'))throw new Error('Respuesta de imagen incorrecta');
    showPhoto(blob);byId('result').textContent='Esta foto todavía no tiene un análisis.';message('Imagen recibida correctamente.');await updateStatus().catch(()=>message('Imagen recibida. No se pudo actualizar el estado de conexión.',true));
  }catch(error){message('No se pudo obtener la foto. Comprueba la conexión con la cámara e inténtalo de nuevo.',true);}
  finally{setBusy(false);}
}
function setBusy(value,action){busy=value;byId('capture').disabled=value;byId('infer').disabled=value||!modelReady;byId('capture').textContent=value&&action==='capture'?'Tomando foto…':'Tomar foto';byId('infer').textContent=value&&action==='infer'?'Analizando…':'Analizar ampolletas';}
function showPhoto(blob){const previous=imageUrl;imageUrl=URL.createObjectURL(blob);byId('photo').src=imageUrl;byId('photo').style.display='block';byId('placeholder').style.display='none';byId('overlay').replaceChildren();byId('modelInput').style.display='none';for(const id of ['download','original']){byId(id).href=imageUrl;byId(id).setAttribute('aria-disabled','false');}byId('download').download='ruta-salud-camara-'+new Date().toISOString().replace(/[:.]/g,'-')+'.jpg';if(previous)URL.revokeObjectURL(previous);const time=new Intl.DateTimeFormat('es-CO',{timeZone:'America/Bogota',hour:'2-digit',minute:'2-digit',second:'2-digit'}).format(new Date());byId('caption').textContent='Última captura: '+time+' · '+(blob.size/1024).toFixed(1)+' kB';}
function drawResults(r){const svg=byId('overlay');function element(name,attrs,text){const e=document.createElementNS('http://www.w3.org/2000/svg',name);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(text)e.textContent=text;svg.appendChild(e);}element('rect',{x:r.roi.x,y:r.roi.y,width:r.roi.size,height:r.roi.size,fill:'none',stroke:'#fff','stroke-width':3,'stroke-dasharray':'14 10'});for(const b of r.detections){const scale=r.roi.size/96,x=r.roi.x+b.x*scale,y=r.roi.y+b.y*scale,color=b.label==='Ampolla_rota'?'#ffb451':'#5df2b0';element('rect',{x,y,width:Math.min(b.width,96-b.x)*scale,height:Math.min(b.height,96-b.y)*scale,fill:'none',stroke:color,'stroke-width':5});element('text',{x,y:Math.max(35,y-10),fill:color,'font-size':34,'font-weight':700,stroke:'#122a32','stroke-width':1,'paint-order':'stroke'},b.label+' '+(b.confidence*100).toFixed(1)+'%');}}
async function infer(){if(busy||!modelReady)return;clearInterval(liveTimer);byId('live').checked=false;setBusy(true,'infer');try{const r=await request('/infer','json','POST');if(!r.valid)throw new Error('Análisis no válido');const blob=await request('/inference/frame.jpg?seq='+r.sequence,'blob');showPhoto(blob);drawResults(r);byId('result').textContent=(r.count?r.detections.map(b=>b.label+' '+(b.confidence*100).toFixed(1)+'%').join(' · '):'Sin detecciones por encima del 50 %.')+' · Análisis '+(r.inference_us/1000).toFixed(0)+' ms';byId('modelInput').src='/inference/input.bmp?seq='+r.sequence;byId('modelInput').style.display='block';message('Análisis completado sobre la imagen mostrada.');await updateStatus().catch(()=>{});}catch(error){message('No se pudo completar el análisis. Mantén la cámara quieta e inténtalo de nuevo.',true);}finally{setBusy(false);}}
byId('infer').addEventListener('click',infer);
byId('capture').addEventListener('click',capture);
byId('live').addEventListener('change',()=>{clearInterval(liveTimer);if(byId('live').checked){capture();liveTimer=setInterval(capture,2000);}});
document.addEventListener('visibilitychange',()=>{if(document.hidden){clearInterval(liveTimer);byId('live').checked=false;}});
setInterval(()=>{if(!busy&&!document.hidden)updateStatus().catch(()=>{});},5000);
updateStatus().then(capture).catch(()=>message('No se pudo consultar la cámara. Comprueba que ambos dispositivos estén en la misma red.',true));
</script></body></html>)PAGE";
