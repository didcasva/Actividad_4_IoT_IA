(function(root){
  'use strict';
  const labels={habitual:'Habitual',atipico:'Atípico',reposo:'Reposo',movimiento_suave:'Movimiento suave',agitacion:'Agitación',uncertain:'Incierto',Ampolla:'Ampolla',Ampolla_rota:'Ampolla rota',sin_detecciones:'Sin detecciones',unavailable:'Sin dato válido'};
  const finite=v=>v!==null&&v!==''&&Number.isFinite(Number(v));
  function normalize(payload){
    const input=Array.isArray(payload)?payload:payload?.items;
    const items=Array.isArray(input)?input:[];
    return items.filter(r=>r&&Number(r.schema_version)===4&&finite(r.temperature)&&finite(r.humidity)&&finite(r.timestamp))
      .map(r=>({...r,date:new Date(Number(r.timestamp)*1000),publishedMs:Number(r.published_at_ms)||Number(r.timestamp)*1000,
        temperature:Number(r.temperature),humidity:Number(r.humidity)}))
      .filter(r=>Number.isFinite(+r.date)&&r.temperature>=0&&r.temperature<=50&&r.humidity>=0&&r.humidity<=100)
      .sort((a,b)=>b.publishedMs-a.publishedMs||Number(b.telemetry_seq)-Number(a.telemetry_seq));
  }
  function summary(row,now=Date.now()){
    const lag=row?now-row.publishedMs:Infinity;
    const fresh=!!row&&lag>=-30000&&lag<=45000;
    const imageAge=Number(row?.image?.age_ms);
    return {fresh,ageMs:Math.max(0,lag),environmentValid:fresh&&row?.environment?.valid===true,
      motionValid:fresh&&row?.motion?.valid===true&&finite(row.motion.confidence)&&Number(row.motion.confidence)>=0&&Number(row.motion.confidence)<=1,
      imageValid:fresh&&row?.image?.valid===true&&finite(row.image.age_ms)&&imageAge>=0&&imageAge+Math.max(0,lag)<120000,
      imageAgeMs:Math.max(0,imageAge+Math.max(0,lag))};
  }
  function inPeriod(row,start,end){return (!start||+row.date>=+start)&&(!end||+row.date<=+end);}
  const human=label=>labels[label]||'Sin dato válido';
  function csv(rows){
    const headings=['fecha_iso','event_id','device_id','temperature','humidity','environment_label','environment_score','environment_model_version','motion_label','motion_confidence','motion_model_version','image_label','image_confidence','image_frame_id','image_age_ms','ax_m_s2','ay_m_s2','az_m_s2','gx_rad_s','gy_rad_s','gz_rad_s'];
    const records=rows.map(r=>[r.date.toISOString(),r.event_id,r.device_id,r.temperature,r.humidity,r.environment?.label,r.environment?.anomaly_score,r.environment?.model_version,r.motion?.label,r.motion?.confidence,r.motion?.deployment_version,r.image?.label,r.image?.confidence,r.image?.frame_id,r.image?.age_ms,...[0,1,2].map(i=>r.imu?.accel_m_s2?.[i]),...[0,1,2].map(i=>r.imu?.gyro_rad_s?.[i])]);
    return [headings,...records].map(a=>a.map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')).join('\r\n');
  }
  const api={normalize,summary,inPeriod,human,csv,finite};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.RutaData=api;
})(typeof window==='undefined'?globalThis:window);
