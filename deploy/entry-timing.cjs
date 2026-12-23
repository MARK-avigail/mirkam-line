// Read only anonymous row counters. No payloads, call IDs, keys or configuration changes.
const {DatabaseSync}=require('node:sqlite');
function observe(db){
  const last=db.prepare("SELECT coalesce(max(rowid),0) AS n FROM records").get().n;
  const query=db.prepare("SELECT count(*) AS n FROM records WHERE rowid>? AND kind='call' AND id GLOB 'YM*'");
  return ()=>Number(query.get(last).n);
}
function run(db,io){
  const count=observe(db);
  const start=Date.now(),elapsed=()=>((Date.now()-start)/1000).toFixed(1);
  let seen=0,step=0,done=false;
  function stop(){
    if(done)return;
    done=true;clearInterval(timer);io.close();db.close();
  }
  function poll(){
    if(done)return;
    try{
      const n=count();
      if(n>1){console.log('MULTIPLE_CALLS_UNCERTAIN');stop();return;}
      if(!seen&&n===1){seen=1;console.log('SERVER_CALL_SEEN',elapsed());}
      if(Date.now()-start>180000){console.log('TIMEOUT',seen?'CALL_SEEN':'NO_CALL_SEEN');stop();}
    }catch{console.log('OBSERVATION_FAILED');stop();}
  }
  const timer=setInterval(poll,200);
  io.on('line',()=>{
    poll();if(done)return;
    console.log(step===0?'AD_END':'VOICE_STARTED',elapsed());
    if(++step===2){if(!seen)console.log('NO_CALL_SEEN');stop();}
  });
  io.on('close',stop);
  console.log('CALL_NOW | Enter after ad | Enter when Sivan starts');
}
if(!module.parent){
 try{
  const db=new DatabaseSync('/data/mirkam.sqlite',{readOnly:true});
  run(db,require('node:readline').createInterface({input:process.stdin,terminal:false}));
 }catch{console.log('TIMING_UNAVAILABLE');process.exit(1);}
}
module.exports={observe,run};
