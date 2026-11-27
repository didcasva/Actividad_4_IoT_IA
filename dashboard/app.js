'use strict';
const $=id=>document.getElementById(id),D=window.RutaData,config=window.RUTA_CONFIG||{};
let rows=[],charts=[],busy=false;
let alarmsBusy=false;
const alarmNames={ambiente_atipico:'Ambiente atípico',agitacion:'Agitación',ampolla_rota:'Predicción de ampolleta rota'};
const date=value=>new Date(value).toLocaleString('es-CO',{timeZone:'America/Bogota'});
const text=(id,value)=>{$(id).textContent=value;};
const number=(value,digits=2)=>D.finite(value)?Number(value).toLocaleString('es-CO',{minimumFractionDigits:digits,maximumFractionDigits:digits}):'—';
function badge(id,value,kind){text(id,value);$(id).className=(id==='connectionBadge'?'badge ':'prediction ')+kind;}
function renderSummary(){
  const row=rows[0],s=D.summary(row);
  badge('connectionBadge',s.fresh?'Recepción reciente':row?'Sin recepción reciente':'Esperando el dispositivo',s.fresh?'live':'neutral');
  text('lastReceived',row?`Última publicación: ${date(row.publishedMs)} · hace ${Math.floor(s.ageMs/1000)} s`:'Todavía no hay publicaciones de la actividad 4.');
  text('temperature',row?number(row.temperature,1):'—');text('humidity',row?number(row.humidity,1):'—');
  text('temperatureTime',row?date(row.measured_at_ms||row.publishedMs):'Sin lectura reciente');
  text('publishedTime',row?date(row.publishedMs):'—');text('device',row?`${row.device_id} · ${s.fresh?'datos recientes':'últimos datos guardados'}`:'ESP32-S3 · esperando datos');text('eventId',row?`Registro ${row.event_id}`:'—');
  const env=row?.environment,move=row?.motion,image=row?.image;
  badge('environmentLabel',s.environmentValid?D.human(env.label):'Sin dato reciente',s.environmentValid?(env.label==='atipico'?'warn':'live'):'neutral');
  text('environmentDetail',s.environmentValid?`Score ${number(env.anomaly_score,3)} · atípico por encima de 1 · modelo v${env.model_version}`:'Se necesita una predicción ambiental válida y una publicación reciente.');
  badge('motionLabel',s.motionValid?D.human(move.label):'Sin dato reciente',s.motionValid?(move.label==='uncertain'?'warn':'live'):'neutral');
  text('motionDetail',s.motionValid?`Confianza del modelo: ${number(Number(move.confidence)*100,1)} % · cálculo ${number(Number(move.total_us)/1000,1)} ms`:'Se necesita una ventana reciente y válida del MPU-6050.');
  $('motionProbabilities').replaceChildren();
  if(s.motionValid){
    for(const key of ['reposo','movimiento_suave','agitacion']){
      const value=Number(move.probabilities?.[key]);if(!Number.isFinite(value))continue;
      const div=document.createElement('div');div.className='probability';
      const label=document.createElement('span');label.textContent=D.human(key);
      const meter=document.createElement('meter');meter.min=0;meter.max=1;meter.value=value;meter.setAttribute('aria-label',D.human(key));
      const score=document.createElement('span');score.textContent=number(value*100,1)+' %';div.append(label,meter,score);$('motionProbabilities').append(div);
    }
  }
  badge('imageLabel',s.imageValid?D.human(image.label):'Sin análisis reciente',s.imageValid?(image.label==='Ampolla_rota'?'warn':'live'):'neutral');
  text('imageDetail',s.imageValid?(image.label==='sin_detecciones'?'El modelo no encontró una detección en esta imagen.':`Confianza del modelo: ${number(Number(image.confidence)*100,1)} %`):'No hay una predicción válida de cámara recibida en los últimos dos minutos.');
  text('imageTime',image?.radio_seq?`Captura ${image.frame_id} · recibida ${date(image.received_at_ms)} · análisis ${number(Number(image.inference_us)/1000,0)} ms · modelo v${image.model_version}`:'Esperando el primer análisis de la cámara.');
  const vector=values=>Array.isArray(values)&&values.length===3?values.map((v,i)=>`${['X','Y','Z'][i]} ${number(v,3)}`).join(' · '):'X — · Y — · Z —';
  text('accel',row?.imu?.valid?vector(row.imu.accel_m_s2):'X — · Y — · Z —');text('gyro',row?.imu?.valid?vector(row.imu.gyro_rad_s):'X — · Y — · Z —');
  text('imuTime',row?.imu?.valid?`Muestra ${row.imu.seq} · ${s.fresh?'publicación reciente':'dato histórico'}`:'Esperando una muestra válida del acelerómetro y giroscopio.');
  renderAlarms(row,s.fresh);
}
function renderAlarms(row,fresh){
  const items=Array.isArray(row?.alarms?.items)?row.alarms.items:[];
  $('alarmCards').replaceChildren(...Object.entries(alarmNames).map(([name,title])=>{
    const alarm=items.find(a=>a.name===name),valid=fresh&&alarm?.data_valid===true;
    const article=document.createElement('article');article.className='model';
    const heading=document.createElement('h3');heading.textContent=title;
    const state=document.createElement('span');state.className='prediction '+(alarm?.active?'warn':valid?'live':'neutral');
    state.textContent=alarm?.active?(valid?'Alarma activa':'Alarma retenida · sin dato reciente'):valid?'Sin alarma':'Sin dato reciente';
    const detail=document.createElement('p');detail.textContent=alarm?`Confirmación: ${alarm.required_samples} predicciones distintas consecutivas.`:'Esperando la política de alarmas del dispositivo.';
    article.append(heading,state,detail);return article;
  }));
}
async function refreshAlarmHistory(){
  if(alarmsBusy)return;alarmsBusy=true;
  if(!config.ALARMS_ENABLED){text('alarmDeliveryStatus','Discord pendiente de configurar');alarmsBusy=false;return;}
  try{
    const response=await fetch(config.API_URL.replace(/\/+$/,'')+'/alarms',{cache:'no-store',signal:AbortSignal.timeout(8000)});
    if(!response.ok)throw new Error('HTTP '+response.status);
    const payload=await response.json();if(!Array.isArray(payload.items))throw new Error('Respuesta inválida');
    const statuses={sent:'Entregado en Discord',retryable:'Pendiente de reintento',pending:'Entrega pendiente',unknown:'Entrega sin confirmar',failed:'Entrega fallida'};
    $('alarmRows').replaceChildren(...payload.items.map(item=>{
      const tr=document.createElement('tr');
      for(const value of [date(Number(item.timestamp)*1000),alarmNames[item.name]||'Modelo',item.action==='recovery'?'Recuperación':'Alerta',statuses[item.delivery_status]||'Sin confirmación']){
        const td=document.createElement('td');td.textContent=value;tr.append(td);
      }return tr;
    }));
    if(!payload.items.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=4;td.textContent='Todavía no hay alertas de los modelos. La prueba de conexión no cuenta como alarma.';tr.append(td);$('alarmRows').append(tr);}
    text('alarmDeliveryStatus','Hasta 50 avisos · actualizado '+date(Date.now()));
  }catch(error){text('alarmDeliveryStatus','No se pudo actualizar la confirmación de entregas.');}
  finally{alarmsBusy=false;}
}
function visibleRows(){
  const start=$('start').value?new Date($('start').value+'-05:00'):null,end=$('end').value?new Date($('end').value+'-05:00'):null;
  return rows.filter(r=>D.inPeriod(r,start,end));
}
function renderHistory(){
  const selected=visibleRows(),visible=selected.slice(0,200);
  text('periodStatus',`${selected.length} publicaciones del período · ${rows.length} consultadas · tabla y gráficas: hasta 200. Horarios de Colombia (UTC−5). Las tarjetas superiores muestran el último dato recibido.`);
  $('rows').replaceChildren(...visible.map(r=>{
    const tr=document.createElement('tr');
    for(const value of [date(r.publishedMs),number(r.temperature,1)+' °C',number(r.humidity,1)+' %RH',r.environment?.valid?D.human(r.environment.label):'Sin dato',r.environment?.valid?number(r.environment.anomaly_score,3):'—',r.motion?.valid?D.human(r.motion.label):'Sin dato',r.image?.valid?D.human(r.image.label):'Sin análisis válido']){
      const td=document.createElement('td');td.textContent=value;tr.append(td);
    }
    return tr;
  }));
  if(!visible.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=7;td.className='empty-row';td.textContent='Sin publicaciones de la actividad 4 en este período.';tr.append(td);$('rows').append(tr);}
  if(typeof Chart==='undefined')return;
  const chronological=[...visible].reverse();for(const chart of charts)chart.destroy();
  charts=[['temperatureChart','temperature','#137d70','Temperatura'],['humidityChart','humidity','#377cb5','Humedad']].map(([id,key,color,label])=>new Chart($(id),{
    type:'line',data:{labels:chronological.map(r=>date(r.publishedMs)),datasets:[{label,data:chronological.map(r=>r[key]),borderColor:color,backgroundColor:color+'12',fill:true,tension:.15,pointRadius:2}]},
    options:{responsive:true,maintainAspectRatio:false,animation:false,plugins:{legend:{display:false}},scales:{x:{ticks:{maxTicksLimit:5,maxRotation:0}},y:{ticks:{maxTicksLimit:5}}}}
  }));
}
async function refresh(){
  if(busy)return;busy=true;$('refresh').disabled=true;
  try{
    const params=new URLSearchParams({device_id:config.DEVICE_ID,limit:'500'});
    const response=await fetch(config.API_URL.replace(/\/+$/,'')+'/valuesensor?'+params,{cache:'no-store',signal:AbortSignal.timeout(12000)});
    if(!response.ok)throw new Error(`HTTP ${response.status}`);
    const payload=await response.json();if(!Array.isArray(payload.items))throw new Error('La respuesta no contiene las mediciones.');
    rows=D.normalize(payload);renderSummary();renderHistory();$('status').className='';
    text('status',rows.length?`Consulta actualizada a las ${date(Date.now())}.`:'La API está disponible. Esperando las publicaciones de la actividad 4.');
  }catch(error){
    renderSummary();badge('connectionBadge','No se pudo actualizar','warn');$('status').className='error';
    text('status','No se pudo consultar el histórico: '+error.message+'. Los datos visibles pertenecen a la última consulta correcta.');
  }finally{busy=false;$('refresh').disabled=false;}
}
function downloadCsv(){
  const blob=new Blob(['\ufeff'+D.csv(visibleRows())],{type:'text/csv;charset=utf-8'}),link=document.createElement('a');
  const objectUrl=URL.createObjectURL(blob);link.href=objectUrl;link.download='ruta-salud-actividad4.csv';link.click();setTimeout(()=>URL.revokeObjectURL(objectUrl),1000);
}
$('apply').onclick=renderHistory;$('clear').onclick=()=>{$('start').value='';$('end').value='';renderHistory();};$('export').onclick=downloadCsv;$('refresh').onclick=()=>Promise.allSettled([refresh(),refreshAlarmHistory()]);
if(config.API_URL&&config.DEVICE_ID){const update=()=>Promise.allSettled([refresh(),refreshAlarmHistory()]);update();setInterval(update,(config.REFRESH_SECONDS||10)*1000);}
else{$('status').className='error';text('status','Falta la configuración de la consulta.');}
