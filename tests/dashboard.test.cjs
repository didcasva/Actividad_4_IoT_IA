const test=require('node:test');
const assert=require('node:assert/strict');
const D=require('../dashboard/data.js');
// Local UI fixtures only: never published, stored in AWS, or used for model training.
const now=1795748400000;
const sample=(extra={})=>({schema_version:4,timestamp:now/1000,published_at_ms:now,event_id:'boot-1',device_id:'esp32_01',temperature:29.8,humidity:69,
  environment:{valid:true,label:'habitual',anomaly_score:.08,model_version:1},motion:{valid:true,label:'reposo',confidence:.996,probabilities:{reposo:.996}},
  image:{valid:true,label:'sin_detecciones',confidence:0,age_ms:1000,frame_id:8},...extra});
test('only activity 4 rows appear, with no fabricated zeros for missing sensor values',()=>{
  const rows=D.normalize({items:[sample(),sample({temperature:null}),sample({humidity:''}),sample({temperature:NaN}),sample({schema_version:undefined}),null]});
  assert.equal(rows.length,1);assert.equal(rows[0].temperature,29.8);assert.equal(rows[0].humidity,69);
  assert.deepEqual(D.normalize({items:{}}),[]);
});
test('old measurements never appear as live model predictions',()=>{
  const row=D.normalize([sample()])[0],s=D.summary(row,now+60000);
  assert.equal(s.fresh,false);assert.equal(s.environmentValid,false);assert.equal(s.motionValid,false);assert.equal(s.imageValid,false);
});
test('camera age includes time elapsed since publication',()=>{
  const row=D.normalize([sample({image:{valid:true,age_ms:100000}})])[0];
  assert.equal(D.summary(row,now+15000).imageValid,true);assert.equal(D.summary(row,now+25000).imageValid,false);
});
test('missing image and invalid motion confidence remain unavailable',()=>{
  const row=D.normalize([sample({image:undefined,motion:{valid:true,confidence:1.4}})])[0];
  assert.equal(D.summary(row,now).imageValid,false);assert.equal(D.summary(row,now).motionValid,false);
  assert.equal(D.summary(D.normalize([sample({image:{valid:true,age_ms:null}})])[0],now).imageValid,false);
});
test('no detections is a valid result, distinct from no analysis',()=>{
  assert.equal(D.summary(D.normalize([sample()])[0],now).imageValid,true);
  assert.equal(D.human('sin_detecciones'),'Sin detecciones');assert.equal(D.human('unavailable'),'Sin dato válido');
});
test('chronological ordering and date filters preserve exact publication times',()=>{
  const rows=D.normalize([sample({published_at_ms:now-1000}),sample({published_at_ms:now+1000,timestamp:now/1000+1})]);
  assert.equal(rows[0].publishedMs,now+1000);assert.equal(D.inPeriod(rows[0],new Date(now),null),true);assert.equal(D.inPeriod(rows[1],new Date(now),null),true);
  assert.equal(D.inPeriod(rows[0],null,new Date(now)),false);
});
test('CSV includes three model results and leaves missing fields empty',()=>{
  const row=D.normalize([sample({event_id:'a"b'})])[0],csv=D.csv([row]);
  assert.ok(csv.includes('"environment_score"'));assert.ok(csv.includes('"motion_confidence"'));assert.ok(csv.includes('"image_frame_id"'));assert.ok(csv.includes('"a""b"'));assert.ok(!csv.includes('undefined'));
});
