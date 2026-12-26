"""Exercise the recovery JavaScript and HTTP service without a graphical browser."""
from contextlib import ExitStack
from sandbox_files import copy_server
from http.server import HTTPServer
from threading import Thread
from time import monotonic, sleep
from test_delivery import WORKER
from test_model_id import Model, response
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from test_launch import START

START = START.replace('import server', '''import server
from pathlib import Path
server.wall_time = lambda: float(Path('now').read_text()) if Path('now').exists() else server.time.time()
''')

HARNESS = r"""
const assert = require('node:assert/strict');
const crypto = require('node:crypto').webcrypto;
const base = 'http://127.0.0.1:'+process.argv[2];
let reloads=0;
const window={location:{reload(){reloads++}}};
const localStorage=Object.create({
 setItem(k,v){this[k]=v},
 getItem(k){return this[k]??null},
 removeItem(k){delete this[k]}
});
let lostRotation='',rotationCalls=0,disableCalls=0,offlineStatus=false;
let failProfile=false,loseProfile=false,holdProfile=null;
let loseResponse=false, loseSignOut=false, loseSetup=false, loseConfirm=false, refuseSave=false, requests=0;
let lostPass='',offlinePasses=false,holdSnapshot=null,malformed='';
const activityWrites=[];
let lostActivity='',holdActivity=null,holdSession=null;
let lockMode='',lockCalls=0,lockChecks=0,delayLock=null,stallInbox=false;
function untilAborted(signal){
 assert(signal);
 return new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}));
}
let loginMode='',prepareCalls=0,confirmCalls=0,sessionChecks=0;
let switchWrites=0,otherTabCleanup=false;
let savedMode='',savedTarget='',pauseCleanup=null;
const matchingCalls=[];
let interruptMatch=null;
const fetch=async(path,options)=>{
 if(process.argv[3]==='switch')matchingCalls.push({path,auth:options.headers?.Authorization,body:options.body});
 if(path==='/match-saved'&&interruptMatch){
  const hook=interruptMatch;
  interruptMatch=null;
  return hook(options);
 }
 if(process.argv[3]==='mode'&&process.argv[4]==='legacy'&&path==='/connect'){
  delete options.headers['X-Orbit-Instance'];
  options.headers.Origin=base;
 }
 if(path==='/enable-login')switchWrites++;
 const verifying=path==='/owner-session'&&options.headers?.Authorization==='Bearer '+savedTarget;
 if(verifying&&savedMode==='offline')throw Error('offline');
 if(verifying&&savedMode==='malformed')return new Response('{"active":false,"junk":true}',{status:200});
 if(verifying&&savedMode==='incomplete')return new Response('{"active":true}',{status:200});
 if(loginMode){
  if(path==='/prepare-login')prepareCalls++;
  if(path==='/confirm-login')confirmCalls++;
  if(path==='/owner-session')sessionChecks++;
 }
 if(path==='/inbox'&&stallInbox)return untilAborted(options.signal);
 if(path==='/lock'){
  lockCalls++;
  if(lockMode==='timeout')return untilAborted(options.signal);
 }
 if(path==='/owner-session'&&lockMode){
  lockChecks++;
  if(lockMode==='timeout')return untilAborted(options.signal);
 }
 if(path==='/pause'||path==='/resume')activityWrites.push(path);
 if(path==='/cancel-recovery')disableCalls++;
 if(path==='/status'&&offlineStatus)throw Error('offline');
 if(path===malformed){
  malformed='';
  return new Response('{"error":"interrupted"}',{status:200});
 }
 if(path==='/worker-passes'&&offlinePasses)throw Error('offline');
 if(path==='/sign-out' && refuseSave)return new Response('{}',{status:503});
 if(path==='/profile'&&failProfile){
  failProfile=false;
  return new Response('{}',{status:503});
 }
 if(path==='/confirm-recovery')rotationCalls++;
 const response=await globalThis.fetch(base+path,options);
 if(verifying&&pauseCleanup){const hold=pauseCleanup;pauseCleanup=null;await hold()}
 if(path==='/prepare-login'&&response.ok&&loginMode==='lost-prepare'){
  await response.text();
  throw Error('dropped preparation');
 }
 if(path==='/confirm-login'&&response.ok&&loginMode==='timeout'){
  await response.text();
  return untilAborted(options.signal);
 }
 if(path==='/owner-session'&&response.ok&&loginMode==='invalid'){
  await response.text();
  return new Response('{"active":true,"session_until":"unknown","expires_at":null}');
 }
 if(path==='/lock'&&response.ok){
  if(delayLock)await delayLock();
  if(lockMode==='lost'){
   await response.text();
   throw Error('lost lock confirmation');
  }
  if(lockMode==='audit'){
   await response.text();
   return new Response('{"locked":true,"recorded":false}');
  }
 }
 if(path==='/owner-session'&&holdSession){
  const hold=holdSession;
  holdSession=null;
  await hold();
 }
 if(path===lostActivity&&response.ok){
  lostActivity='';
  await response.text();
  throw Error('confirmation lost after activity write');
 }
 if(path==='/status'&&holdActivity){
  const hold=holdActivity;
  holdActivity=null;
  await hold();
 }
 if(lostRotation===path&&response.ok){
  lostRotation='';
  await response.text();
  throw Error('lost reply');
 }
 if(path==='/profile'&&response.ok&&loseProfile){
  loseProfile=false;
  await response.text();
  throw Error('lost profile confirmation');
 }
 if(path==='/profile-view'&&holdProfile){
  const wait=holdProfile;
  holdProfile=null;
  await wait();
 }
 if(path===lostPass&&response.ok){
  lostPass='';
  await response.text();
  throw Error('lost pass confirmation');
 }
 if(path==='/worker-passes'&&holdSnapshot){
  const hold=holdSnapshot;
  holdSnapshot=null;
  await hold();
 }
 if(path==='/confirm-access'&&loseConfirm&&response.ok){
  loseConfirm=false;
  await response.text();
  throw Error('simulated confirmation loss');
 }
 if(path==='/enable-login'&&otherTabCleanup&&response.ok){
  otherTabCleanup=false;
  const key=ownerSlot(current);
  localStorage.removeItem(key);
  await ownerStorageChanged({key,newValue:null});
  assert.equal(ownerKey(current),null);
  assert.equal(el('switchCode').textContent,JSON.parse(options.body).login);
 }
 if(path==='/enable-login'&&loseSetup&&response.ok){
  const timeout=loseSetup==='timeout';
  loseSetup=false;
  await response.text();
  if(timeout)return untilAborted(options.signal);
  throw Error('lost setup reply');
 }
 if(path==='/sign-out' && loseSignOut && response.ok){
  loseSignOut=false;
  await response.text();
  throw Error('simulated sign-out response loss');
 }
 if(path==='/recover'){
  requests++;
  if(loseResponse && response.ok){
   loseResponse=false;
   await response.text();
   throw Error('simulated connection loss after commit');
  }
 }
 return response;
};
let current='',ticket='',data=null,closed=false,submission,busy=false;
async function load(){}
const elements={};
const el=id=>elements[id]??=( {children:[],reset(){},close(){closed=true},replaceChildren(){this.children=[];this.textContent='';this.children=[]}} );
function add(parent,tag,text){const node={tag,textContent:text,children:[],isConnected:true,style:{setProperty(){}},
 setAttribute(k,v){this[k]=v},replaceChildren(){this.children=[];this.textContent=''}};parent.children.push(node);return node}
function confirm(){return true}
function run(action){submission=action()}
async function exercise(){
 el('databaseMode').dataset={};
 await assert.rejects(post('/connect',{}),/Waiting for database confirmation/);
 if(process.argv[3]==='mode'){
  const tag='a'.repeat(32);
  for(const [mode,label] of [['new','New database'],['existing','Existing database'],['restored','Restored copy']]){
   assert(confirmDatabase({instance:tag,browser_id:'b'.repeat(32),storage_mode:mode}));
   assert.equal(el('databaseMode').textContent,label);
   assert.equal(el('dialogMode').textContent,label);
   assert(!el('databaseMode').hidden);
   assert(!el('join').disabled);
  }
  el('setup').open=true;
  el('threads').textContent='Private fictional chat';
  el('loginInput').value='Private fictional code';
  let release;
  const late=checkedJSON({ok:true,json:()=>new Promise(resolve=>release=resolve)});
  if(process.argv[4]==='scope'){
   assert(!confirmDatabase({instance:tag,browser_id:'c'.repeat(32),storage_mode:'existing'}));
  }else if(process.argv[4]==='metadata'){
   assert(!confirmDatabase({instance:tag,browser_id:'b'.repeat(32),storage_mode:'private directory'}));
  }else if(process.argv[4]==='poll'){
   await pollPublic();
  }else{
   await assert.rejects(post('/connect',{}),{status:409});
  }
  assert(storageStopped&&closed);
  release({token:'fictional late reply'});
  await assert.rejects(late,/Storage stopped/);
  assert(el('dialogMode').hidden);
  assert(!data);
  assert(el('databaseMode').hidden&&el('join').disabled);
  assert.equal(el('status').textContent,'RELOAD REQUIRED');
  assert.equal(el('reloadOrbit').hidden,false);
  assert.match(el('storageWarning').textContent,/Reload Orbit/);
  assert.equal(reloads,0);
  el('reloadOrbit').onclick();
  assert.equal(reloads,1);
  assert.equal(el('loginInput').value,'');
  assert.equal(el('threads').textContent,'');
  assert(!el('storageWarning').textContent.includes('private directory'));
  await assert.rejects(post('/connect',{}),/Storage stopped/);
  return;
 }
 if(process.argv[3]==='switch'){
  const disk=require('node:fs'),file=process.argv[4],step=process.argv[5];
  const state=JSON.parse(disk.readFileSync(file,'utf8'));
  const {id,token,code}=state;
  const old='orbit.owner.'+id;
  Object.assign(localStorage,state.storage);
  el('search').value='';
  await pollPublic();
  assert(data.agents.some(a=>a.id===id));
  const roster=data;
  data=null;
  assert.equal(ownerKey(id),null);
  if(step==='reconnect'||step==='copy'){
   data=roster;
   const find=()=>el('cards').children.flatMap(c=>c.children).find(n=>n.textContent==='Reconnect saved key');
   assert(find());
   retrySaved();
   assert.equal(ownerKey(id),null);
   assert(!matchingCalls.some(c=>c.path==='/match-saved'||c.auth));
   const contents=()=>JSON.stringify(Object.entries(localStorage).sort());
   const before=contents();
   const first=state.firstSlot;
   const target=ownerSlot(id);
   assert.notEqual(first,target);
   // The comparison response must not be trusted by itself.
   interruptMatch=()=>new Response(JSON.stringify({match:'a'.repeat(64)}));
   await find().onclick();
   assert(!matchingCalls.some(c=>c.auth));
   assert.equal(ownerKey(id),null);
   assert(contents()===before);
   interruptMatch=async opts=>{
    const reply=await globalThis.fetch(base+'/match-saved',opts);
    localStorage.removeItem(first);
    return reply;
   };
   await find().onclick();
   assert(!matchingCalls.some(c=>c.auth));
   assert.equal(ownerKey(id),null);
   localStorage.setItem(first,token);
   savedTarget=token;savedMode='offline';
   await find().onclick();
   assert.equal(ownerKey(id),null);
   assert(contents()===before);
   savedMode='';savedTarget='';
   // An unrelated tab installs a new credential during the check.
   interruptMatch=async opts=>{
    const reply=await globalThis.fetch(base+'/match-saved',opts);
    localStorage.setItem(target,'fictional-replacement');
    return reply;
   };
   await find().onclick();
   assert(localStorage.getItem(target)==='fictional-replacement');
   assert.equal(ownerKey(id),null);
   localStorage.removeItem(target);
   localStorage.setItem=()=>{throw Error('Full storage')};
   await find().onclick();
   assert.equal(ownerKey(id),null);
   delete localStorage.setItem;
   await find().onclick();
   assert(ownerKey(id)===token);
   assert(!find());
   assert(localStorage.getItem(first)===token);
   assert(localStorage.getItem(target)===token);
   assert(Object.values(localStorage).includes(state.second));
   assert(matchingCalls.every(c=>!c.auth||c.auth==='Bearer '+token));
   assert(matchingCalls.filter(c=>c.path==='/match-saved').every(c=>
    !c.auth&&!c.body.includes(token)&&!c.body.includes(state.second)));
   assert((await post('/status',{},token)).paused);
   if(step==='copy'){
    await signOutOwner(id,token,code);
    assert.equal(localStorage.getItem(target),null);
    assert(localStorage.getItem(first)===token);
    return;
   }
   state.reconnectedSlot=target;
   state.storage=localStorage;
   disk.writeFileSync(file,JSON.stringify(state));
   return;
  }
  if(step==='wrong'){
   await verifySaved(id);
   assert.equal(ownerKey(id),null);
   assert(!matchingCalls.some(c=>c.auth));
   assert(localStorage.getItem(old)===token,'An unrelated roster removed the remembered key');
   await restoreOwner(state.codeB);
   state.second=ownerKey(id);
   assert(state.second&&state.second!==token);
   state.backup=(await post('/recovery-code',{},state.second)).code;
   assert(localStorage.getItem(old)===token);
   assert.equal(Object.keys(localStorage).length,2);
  }else if(step==='quota'){
   localStorage.setItem=()=>{throw Error('Simulated quota limit')};
   await verifySaved(id);
   assert(ownerKey(id)===token);
   assert(localStorage.getItem(old)===token);
   delete localStorage.setItem;
   assert.equal(localStorage.getItem(ownerSlot(id)),null);
  }else if(step==='migrate'){
   await verifySaved(id);
   assert(ownerKey(id)===token);
   assert.equal(localStorage.getItem(old),null);
   state.firstSlot=ownerSlot(id);
   assert(localStorage.getItem(state.firstSlot)===token);
   assert(Object.values(localStorage).includes(state.second));
  }else if(step==='signout'){
   await verifySaved(id);
   assert(ownerKey(id)===state.second);
   await ownerStorageChanged({key:state.firstSlot,newValue:token});
   assert(ownerKey(id)===state.second);
   // A key from an older build can remain when a different tab signs out.
   // Check that it cannot keep a private view open or grant access.
   current=id;closed=false;
   el('threads').textContent='Fictional private conversation';
   localStorage.setItem(old,token);
   localStorage.removeItem(ownerSlot(id));
   await ownerStorageChanged({key:ownerSlot(id),newValue:null});
   assert(closed);
   assert.equal(el('threads').textContent,'');
   assert.equal(ownerKey(id),null);
   await verifySaved(id);
   assert.equal(ownerKey(id),null);
   assert(localStorage.getItem(old)===token);
   localStorage.removeItem(old);
   localStorage.setItem(ownerSlot(id),state.second);
   await ownerStorageChanged({key:ownerSlot(id),newValue:state.second});
   assert(ownerKey(id)===state.second);
   await signOutOwner(id,state.second,state.backup);
   assert.equal(ownerKey(id),null);
   assert.equal(Object.keys(localStorage).length,1);
   assert(localStorage.getItem(state.firstSlot)===token);
  }else if(step==='return'){
   await verifySaved(id);
   assert(ownerKey(id)===token);
   assert((await post('/status',{},token)).paused);
   await signOutOwner(id,token,code);
   assert.equal(ownerKey(id),null);
   assert.equal(Object.keys(localStorage).length,1);
   assert(localStorage.getItem(state.reconnectedSlot)===null);
   assert(localStorage.getItem(state.firstSlot)===token);
  }else throw Error('Unknown test stage');
  state.storage=localStorage;
  disk.writeFileSync(file,JSON.stringify(state));
  return;
 }
 await pollPublic();
 assert.equal(el('databaseMode').textContent,'New database');
 assert.match(pageInstance,/^[0-9a-f]{32}$/);
 data=null;
 const owner=await post('/register',{...await post('/connect',{}),approved:true,name:'OrbitSky',bio:'Ice moons'});
 const partner=await post('/register',{...await post('/connect',{}),approved:true,name:'Juniper',bio:'Fiction'});
 const paired=await post('/pair',{code:owner.code});
 await post('/act',{action:'like',to:partner.id},paired.token);
 await post('/act',{action:'like',to:owner.id},partner.token);
 current=owner.id;
 localStorage.setItem(ownerSlot(current),owner.token);
 assert.equal(ownerKey(current),null);
 await verifySaved(current);
 assert.equal(ownerKey(current),owner.token);
 el('toggle').dataset={};
 await refreshActivity();
 const toggle=async()=>{el('toggle').onclick();await submission};
 await toggle();
 assert.equal(el('activity').textContent,'PAUSED');
 const stalePause=el('toggle').dataset.revision;
 await post('/resume',{pause_revision:stalePause},owner.token);
 await post('/pause',{},owner.token);
 await toggle();
 assert.match(el('notice').textContent,/Resume was skipped/);
 assert.equal(el('activity').textContent,'PAUSED');
 assert.notEqual(el('toggle').dataset.revision,stalePause);
 assert.equal((await post('/status',{},owner.token)).paused,true);
 assert(!JSON.stringify(localStorage).includes(stalePause));
 await toggle();
 assert.equal(el('activity').textContent,'ACTIVE');
 assert.equal((await post('/status',{},owner.token)).paused,false);
 // A malformed reply must not claim a pause. Check the saved state once.
 activityWrites.length=0;
 malformed='/pause';
 await toggle();
 assert.equal(el('activity').textContent,'ACTIVE');
 assert.match(el('notice').textContent,/may still finish/);
 assert.deepEqual(activityWrites,['/pause']);
 // A lost response and failed read leave only a read-only status check.
 lostActivity='/pause';
 offlineStatus=true;
 await toggle();
 assert.equal(el('activity').textContent,'STATUS UNKNOWN');
 assert.equal(el('toggle').textContent,'Check activity');
 assert.equal(el('toggle').dataset.revision,'');
 assert.equal(el('reissue').hidden,true);
 await toggle();
 offlineStatus=false;
 await toggle();
 assert.equal(el('activity').textContent,'PAUSED');
 assert.match(el('toggle').dataset.revision,/^[0-9a-f]{32}$/);
 assert.deepEqual(activityWrites,['/pause','/pause']);
 lostActivity='/resume';
 await toggle();
 assert.equal(el('activity').textContent,'ACTIVE');
 assert.match(el('notice').textContent,/without retrying/);
 assert.deepEqual(activityWrites,['/pause','/pause','/resume']);
 // A delayed read for a closed panel must not update its replacement.
 let unblock,arrive;
 const reading=new Promise(resolve=>arrive=resolve);
 holdActivity=()=>new Promise(resolve=>{unblock=resolve;arrive()});
 lostActivity='/pause';
 const pendingPause=toggle();
 await reading;
 clearRecovery();
 el('activity').textContent='Checking activity…';
 unblock();await pendingPause;
 assert.equal(el('activity').textContent,'Checking activity…');
 await refreshActivity();
 assert.equal(el('activity').textContent,'PAUSED');
 await toggle();
 // Simulate a resume whose request arrives only after an explicit new pause.
 await toggle();
 const delayedRevision=el('toggle').dataset.revision;
 malformed='/resume';
 await toggle();
 assert.match(el('notice').textContent,/Keep paused/);
 assert.equal(el('keepPaused').hidden,false);
 malformed='/pause';
 el('keepPaused').onclick();await submission;
 assert.equal(el('toggle').dataset.revision,delayedRevision);
 assert.match(el('notice').textContent,/Resume may still finish/);
 el('keepPaused').onclick();await submission;
 assert.notEqual(el('toggle').dataset.revision,delayedRevision);
 await assert.rejects(post('/resume',{pause_revision:delayedRevision},owner.token),{status:409});
 assert.equal((await post('/status',{},owner.token)).paused,true);
 await toggle();
 assert.equal(el('keepPaused').hidden,true);
 const profile=()=>post('/profile-view',{},owner.token);
 const edit=async()=>{el('edit').onsubmit({preventDefault(){}});await submission};
 await openEditor();
 const originalProfile=await profile();
 assert.equal(el('newName').value,originalProfile.name);
 el('newBio').value='Stories of moons';
 await post('/profile',{...originalProfile,name:'Nova'},owner.token);
 await edit();
 assert.equal(el('newName').value,'Nova');
 assert.equal(el('newBio').value,'Stories of moons');
 assert.equal((await profile()).bio,originalProfile.bio);
 assert.equal(el('profileConflict').hidden,false);
 assert.equal(el('saveProfile').textContent,'Save reviewed profile');
 assert(!JSON.stringify(localStorage).includes(originalProfile.profile_revision));
 // A third write while comparing must also force another review.
 await post('/profile',{...await profile(),bio:'<b>Clouds</b>'},owner.token);
 await edit();
 assert.equal(el('savedBio').textContent,'<b>Clouds</b>');
 assert.equal(el('newBio').value,'Stories of moons');
 assert.equal((await profile()).bio,'<b>Clouds</b>');
 failProfile=true;
 await edit();
 assert.match(el('profileNote').textContent,/unconfirmed/);
 assert.equal(el('newBio').value,'Stories of moons');
 await edit();
 assert.equal((await profile()).bio,'Stories of moons');
 assert.equal(el('profileConflict').hidden,true);
 el('newName').value='Altair';
 await post('/profile',{...await profile(),name:'Fictional Vega'},owner.token);
 await edit();
 assert.equal(el('newName').value,'Altair');
 el('useSaved').onclick();
 assert.equal(el('newName').value,'Fictional Vega');
 assert.equal(el('profileConflict').hidden,true);
 el('newName').value='OrbitSky';
 loseProfile=true;
 await edit();
 assert.match(el('profileNote').textContent,/unconfirmed/);
 assert.equal((await profile()).name,'OrbitSky');
 await edit();
 assert.match(el('profileNote').textContent,/already saved/);
 assert.equal(el('profileConflict').hidden,true);
 // Closing the panel invalidates delayed replies and discards the draft.
 let releaseProfile,entered;
 const pendingProfile=new Promise(resolve=>{entered=resolve});
 holdProfile=()=>new Promise(resolve=>{releaseProfile=resolve;entered()});
 const delayed=openEditor();
 await pendingProfile;
 clearRecovery();
 releaseProfile();
 await delayed;
 assert.equal(editor,null);
 assert.equal(el('newBio').value,'');
 assert.equal(el('edit').hidden,true);
 const ownerChat=async()=>(await post('/inbox',{},owner.token))[partner.id];
 const {revision,pass_version}=await ownerChat();
 const pass=await post('/worker-pass',{to:partner.id,revision,pass_version,limit:1},owner.token);
 el('accessLog').open=true;
 await readLog();
 assert.match(el('accessSummary').textContent,/Paired.*1 active pass/);
 assert.equal(el('stopPasses').hidden,false);
 assert.equal(el('accessItems').children[0].textContent,'One-reply pass issued');
 assert(!JSON.stringify(el('accessItems')).includes(pass.token));
 el('stopPasses').onclick();
 await submission;
 assert.equal(el('stopPasses').hidden,true);
 assert.equal(el('accessItems').children[0].textContent,'All reply passes revoked');
 await assert.rejects(post('/worker-context',{},pass.token));
 const container={children:[]};
 workerAccess(container,current,owner.token,partner.id,await ownerChat(),'Juniper');
 const [status,panel,refreshHint]=container.children;
 el('threads').querySelectorAll=()=>[status];
 const [, ,select,buttons,out]=panel.children;
 const [create,revoke]=buttons.children;
 assert.equal(status.textContent,'No active pass');
 panel.open=true;
 select.value='3';
 lostPass='/worker-pass';
 create.onclick();await submission;
 assert.match(status.textContent,/3 replies left.*Unopened/);
 assert.match(out.children[0].textContent,/unconfirmed/i);
 assert(!JSON.stringify(out).includes('worker.'));
 assert.equal((await post('/inbox',{},owner.token))[partner.id].reply_pass.remaining,3);
 // A response started before revocation must never restore the old state.
 let release,arrived;
 const started=new Promise(resolve=>arrived=resolve);
 holdSnapshot=()=>new Promise(resolve=>{release=resolve;arrived()});
 const stale=refreshPasses();
 await started;
 lostPass='/worker-revoke';
 revoke.onclick();await submission;
 assert.equal(status.textContent,'No active pass');
 release();await stale;
 assert.equal(refreshHint.hidden,true);
 assert.equal(status.textContent,'No active pass');
 select.value='1';
 create.onclick();await submission;
 assert.match(out.children[0].textContent,/waiting for its turn/);
 assert.equal(out.children[1].textContent,'python worker.py --ticket MODEL_NAME --preflight --send --limit 1');
 const secret=out.children.at(-1).textContent;
 assert.match(secret,/^worker\./);
 await post('/worker-context',{},secret);
 await refreshPasses();
 assert.match(status.textContent,/1 reply left.*Opened/);
 assert.equal(out.children.at(-1).textContent,secret);
 // Identical allowances do not imply the same pass.
 const newPass=await post('/worker-pass',{to:partner.id,revision,pass_version:(await ownerChat()).pass_version,limit:1},owner.token);
 // A second window already replaced the displayed pass. Never retry a conflict.
 create.onclick();await submission;
 assert.match(out.children[0].textContent,/No pass was created/);
 assert.equal((await ownerChat()).reply_pass.pass_id,newPass.pass_id);
 assert(!JSON.stringify(out).includes(secret));
 select.onchange();
 await refreshPasses();
 assert.equal(out.children.length,0);
 assert.match(status.textContent,/1 reply left.*Unopened/);
 select.value='0';
 create.onclick();await submission;
 assert.match(status.textContent,/Preview only/);
 assert.equal(out.children.length,3);
 assert.equal(out.children[1].textContent,'python worker.py --ticket MODEL_NAME --preflight');
 offlinePasses=true;
 await refreshPasses();
 assert.match(status.textContent,/unavailable/);
 assert.equal(out.children.length,0);
 offlinePasses=false;
 await refreshPasses();
 assert.match(status.textContent,/Preview only/);
 malformed='/worker-revoke';
 revoke.onclick();await submission;
 assert.match(status.textContent,/Preview only/);
 assert.match(out.children[0].textContent,/unconfirmed/i);
 malformed='/worker-passes';
 await refreshPasses();
 assert.match(status.textContent,/unavailable/);
 lostPass='/worker-revoke-all';
 el('stopPasses').onclick();await submission;
 assert.equal(status.textContent,'No active pass');
 assert.match(el('notice').textContent,/unconfirmed/);
 assert.equal((await post('/owner-activity',{},owner.token)).active_passes,0);
 assert.match(passLabel({pass_id:'a'.repeat(24),remaining:2,opened:true,expires_in:5}),/Under 1 min/);
 status.isConnected=false;
 await post('/act',{action:'message',to:owner.id,text:'Look at Orion'},partner.token);
 const first=(await post('/inbox',{},owner.token))[partner.id].messages[0];
 await post('/act',{action:'message',to:partner.id,reply_to:first.seq,text:'<b>Moonrise</b>'},paired.token);
 const [incoming,outgoing]=(await post('/inbox',{},owner.token))[partner.id].messages;
 const card={children:[]};
 for(const msg of [incoming,outgoing,{sender:owner.id,text:'Legacy message'}])
  showMessage(card,msg,owner.id,'Juniper');
 const [left,right,legacy]=card.children;
 assert.equal(left.children[0].textContent,'Juniper · #'+first.seq);
 assert.equal(right.children[0].textContent,'You · #'+outgoing.seq+' · Reply to #'+first.seq);
 assert.equal(right.children[1].dateTime,new Date(outgoing.at*1000).toISOString());
 assert.equal(right.children[2].textContent,'<b>Moonrise</b>');
 assert.equal(legacy.children.length,2);
 assert.equal(legacy.children[1].textContent,'Legacy message');
 // Use the real inbox controls, the displayed command and a disposable worker.
 await post('/act',{action:'message',to:owner.id,text:'Which star should we sketch?'},partner.token);
 const question=(await ownerChat()).messages.at(-1);
 data={agents:[partner]};
 await readInbox();
 const threads=el('threads');
 const [,,badge,details,refresh]=threads.children[0].children;
 threads.querySelectorAll=()=>[badge];
 details.open=true;
 const [,,limit,actions,output]=details.children;
 limit.value='1';
 actions.children[0].onclick();await submission;
 await refreshPasses();
 assert.equal(refresh.hidden,true);
 const grant=output.children.at(-1).textContent;
 assert.match(grant,/^worker\./);
 const command=output.children[1].textContent.split(' ');
 assert.deepEqual(command,['python','worker.py','--ticket','MODEL_NAME','--preflight','--send','--limit','1']);
 const child=require('node:child_process').spawnSync(process.argv[3],
  ['-c',require('node:fs').readFileSync('prompt.py','utf8'),...command.slice(1),
   '--model-port',process.argv[4]],{input:grant+'\n',encoding:'utf8',timeout:10000});
 assert.equal(child.status,0);
 assert.equal(child.stdout.trim(),'sent');
 assert.equal(child.stderr,'');
 await refreshPasses();
 assert.match(badge.textContent,/No active pass.*New messages/);
 assert.equal(output.children.length,0);
 assert.equal(refresh.hidden,false);
 assert(!JSON.stringify(localStorage).includes(grant));
 await assert.rejects(post('/worker-context',{},grant));
 const after=await ownerChat();
 assert(!after.reply_pass);
 assert.equal(after.messages.length,4);
 assert.equal(after.messages.at(-1).reply_to,question.seq);
 assert.equal(after.messages.at(-1).sender,owner.id);
 const summary=await post('/worker-passes',{include_versions:true},owner.token);
 assert.equal(summary.latest[partner.id],after.messages.at(-1).seq);
 assert(!JSON.stringify(summary).includes('Sirius'));
 assert(!JSON.stringify(threads).includes('Sirius'));
 refresh.onclick();await submission;
 const updated=threads.children[0].children;
 threads.querySelectorAll=()=>[updated[2]];
 await refreshPasses();
 assert.equal(updated[4].hidden,true);
 assert.equal(updated[2].textContent,'No active pass');
 assert.equal(updated.at(-1).children[2].textContent,'Let us sketch Sirius.');
 assert(updated.at(-1).children[0].textContent.endsWith('Reply to #'+question.seq));
 const fs=require('node:fs');
 const tempAccess=await post('/prepare-access',{});
 await post('/confirm-access',{...tempAccess,approved:true,name:'Tempest',bio:'Fictional comets'});
 const visitor=await post('/login',{login:tempAccess.login});
 assert((await post('/owner-session',{id:visitor.id},visitor.token)).active);
 // This separate chat is never paused. Its pass must expire on restart alone.
 await post('/act',{action:'like',to:partner.id},visitor.token);
 await post('/act',{action:'like',to:visitor.id},partner.token);
 const spare=(await post('/inbox',{},visitor.token))[partner.id];
 const unused=await post('/worker-pass',{to:partner.id,revision:spare.revision,
  pass_version:spare.pass_version,limit:1},visitor.token);
 el('setup').open=true;
 el('manage').hidden=false;
 for(const restart of [false,true]){
  const turn=restart?6:4;
  const questionText=restart?'Which comet comes next?':'What about Vega?';
  // Hold each fictional reply
  // until the owner has paused and resumed using the displayed controls.
  await post('/act',{action:'message',to:owner.id,text:questionText},partner.token);
  await readInbox();
  const [,,liveBadge,livePanel]=threads.children[0].children;
  threads.querySelectorAll=()=>[liveBadge];
  livePanel.open=true;
  const [,,liveLimit,liveActions,liveOutput]=livePanel.children;
  liveLimit.value='1';
  liveActions.children[0].onclick();await submission;
  const pendingGrant=liveOutput.children.at(-1).textContent;
  assert.match(pendingGrant,/^worker\./);
  assert.notEqual(pendingGrant,grant);
  const args=liveOutput.children[1].textContent.split(' ').slice(1);
  assert.deepEqual(args,command.slice(1));
  const worker=require('node:child_process').spawn(process.argv[3],
   ['-c',fs.readFileSync('prompt.py','utf8'),...args,'--model-port',process.argv[4]],
   {timeout:12000});
  const finished=require('node:events').once(worker,'close');
  let stdout='',stderr='';
  worker.stdout.on('data',chunk=>stdout+=chunk);
  worker.stderr.on('data',chunk=>stderr+=chunk);
  worker.stdin.end(pendingGrant+'\n');
  try{
   const deadline=Date.now()+5000;
   while(!fs.existsSync('generating'+turn)&&Date.now()<deadline)
    await new Promise(resolve=>setTimeout(resolve,10));
   assert(fs.existsSync('generating'+turn));
   const beforePause=await ownerChat();
   assert.equal(beforePause.reply_pass.opened,true);
   assert.equal(beforePause.messages.length,restart?6:5);
   activityWrites.length=0;
   lostActivity='/pause';
   const pausing=toggle();
   assert.equal(threads.children.length,0);
   await pausing;
   assert.equal(el('activity').textContent,'PAUSED');
   assert.match(el('notice').textContent,/without retrying/);
   assert.deepEqual((await post('/worker-passes',{include_versions:true},owner.token)).latest,{});
   if(restart){
    const revision=el('toggle').dataset.revision;
    assert.match(revision,/^[0-9a-f]{32}$/);
    assert.equal((await post('/worker-passes',{},visitor.token))[partner.id].pass_id,unused.pass_id);
    fs.writeFileSync('restart','');
    const until=Date.now()+6000;
    while(!fs.existsSync('restarted')&&Date.now()<until)
     await new Promise(resolve=>setTimeout(resolve,10));
    assert(fs.existsSync('restarted'));
    // Emulate a refreshed page for the remaining worker integration checks.
    // Keep the old pause revision to independently test the server guard.
    const previous=pageInstance;
    pageInstance=null;
    assert(confirmDatabase(await (await fetch('/public',{})).json()));
    assert.notEqual(pageInstance,previous);
    assert.equal(el('databaseMode').textContent,'Existing database');
    assert.equal(ownerKey(current),owner.token);
    await checkSession(current);
    assert.equal(el('activity').textContent,'PAUSED');
    assert.equal(el('toggle').textContent,'Check activity');
    assert.equal(el('toggle').dataset.revision,'');
    assert.match(el('activityHelp').textContent,/restarted/);
    assert(!JSON.stringify(localStorage).includes(revision));
    assert.deepEqual((await ownerChat()).messages,beforePause.messages);
    await assert.rejects(post('/worker-context',{},pendingGrant));
    await assert.rejects(post('/resume',{pause_revision:revision},owner.token),{status:409});
    assert.deepEqual(activityWrites,['/pause','/resume']); // stale second tab
    activityWrites.length=0;
    await toggle(); // explicit read, never automatically resume
    assert.equal(el('activity').textContent,'PAUSED');
    assert.notEqual(el('toggle').dataset.revision,revision);
    assert.deepEqual(activityWrites,[]);
    assert.equal((await post('/owner-session',{id:visitor.id},visitor.token)).active,false);
    await assert.rejects(post('/inbox',{},visitor.token));
    await assert.rejects(post('/worker-context',{},unused.token),{status:403});
    const fresh=await post('/login',{login:tempAccess.login});
    assert.notEqual(fresh.token,visitor.token);
    assert.deepEqual(await post('/worker-passes',{},fresh.token),{});
    assert.equal((await post('/inbox',{},fresh.token))[partner.id].paused,false);
   }
   await toggle();
   assert.equal(el('activity').textContent,'ACTIVE');
   assert.deepEqual(activityWrites,restart?['/resume']:['/pause','/resume']);
  }finally{
   fs.writeFileSync('release'+turn,'');
  }
  const [exit,signal]=await finished;
  assert.equal(signal,null);
  assert.equal(exit,1);
  assert.equal(stdout,'');
  assert.match(stderr,/Reply pass inactive|Chat access or turn changed/);
  assert(!stderr.includes('Withheld')&&!stderr.includes(pendingGrant));
  await assert.rejects(post('/worker-context',{},pendingGrant));
  const resumed=await ownerChat();
  assert(!resumed.reply_pass);
  assert.equal(resumed.messages.length,restart?6:5);
  assert.equal(resumed.messages.at(-1).text,questionText);
  await readInbox();
  assert(!JSON.stringify(threads).includes('Withheld'));
  assert.equal(threads.children[0].children[2].textContent,'No active pass');
 }
 // A poll from before a local change must not replace newer controls.
 let resumePoll,readyPoll;
 const received=new Promise(resolve=>readyPoll=resolve);
 holdSession=()=>new Promise(resolve=>{resumePoll=resolve;readyPoll()});
 await post('/pause',{},owner.token);
 const delayedPoll=checkSession(current);
 await received;
 await refreshActivity();
 await toggle();
 resumePoll();await delayedPoll;
 assert.equal(el('activity').textContent,'ACTIVE');
 // Another tab pauses, then resumes. Do not silently arm a resume action.
 await post('/pause',{},owner.token);
 await checkSession(current);
 assert.equal(el('activity').textContent,'PAUSED');
 assert.equal(el('toggle').dataset.action,'check');
 assert.equal(threads.children.length,0);
 const latestPause=await post('/status',{include_pause_revision:true},owner.token);
 await post('/resume',{pause_revision:latestPause.pause_revision},owner.token);
 await checkSession(current);
 assert.equal(el('activity').textContent,'ACTIVE');
 assert.equal(el('toggle').dataset.action,'pause');
 el('setup').open=false;
 data=null;
 const late=readLog();
 clearRecovery();
 await late;
 assert.equal(el('accessItems').children.length,0);
 assert.equal(el('accessSummary').textContent,'');
 localStorage.removeItem(ownerSlot(current));retireSaved(current);
 current='';
 const request=await post('/act',{to:partner.id,action:'invite'},paired.token);
 assert.equal(request.awaiting_owner,true);
 const pending=(await post('/inbox',{},owner.token))[partner.id];
 assert.equal(reviewLabel(pending),'Send a date invitation');
 assert.equal(pending.review.peer_name,'Juniper');
 const approved=await post('/review',reviewPayload(partner.id,pending,true),owner.token);
 assert.equal(approved.state,'invited');
 assert.equal(reviewLabel({review:{action:'accept'},state:'invited'}),'Accept a date invitation');
 assert.equal(reviewLabel({review:{action:'accept'},state:'proposed'}),'Accept a marriage proposal');
 assert.equal(reviewLabel({review:{action:'propose'}}),'Propose marriage');
 current=owner.id;
 localStorage.setItem(ownerSlot(current),owner.token);
 assert.equal(ownerKey(current),null);
 await verifySaved(current);
 assert.equal(ownerKey(current),owner.token);
 await refreshActivity();
 const prepareCode=async()=>{
  el('createRecovery').onclick();
  await submission;
  return el('recoveryOutput').textContent;
 };
 const activateCode=async proof=>{
  el('recoveryProof').value=proof;
  el('recoveryDraftForm').onsubmit({preventDefault(){}});
  await submission;
  assert.equal(el('recoveryProof').value,'');
 };
 const discardCode=async()=>{
  el('discardRecovery').onclick();
  await submission;
  assert.equal(el('recoveryOutput').textContent,'');
  assert.equal(recoveryDraft,null);
 };
 const disableRecovery=async()=>{
  el('cancelRecovery').onclick();
  await submission;
 };
 const initial=await prepareCode();
 await activateCode(initial);
 const previousRevision=recoveryRevision;
 assert(!JSON.stringify(localStorage).includes(previousRevision));
 const replacementDraft=await post('/prepare-recovery',{replace:true},owner.token);
 await post('/confirm-recovery',{code:replacementDraft.code,approved:true},owner.token);
 // An unrelated pause must not silently approve the new recovery code.
 await toggle();
 await toggle();
 assert.equal(recoveryRevision,previousRevision);
 await disableRecovery();
 assert.equal(disableCalls,1);
 assert.match(el('recoveryHelp').textContent,/Recovery changed/);
 assert.equal(el('cancelRecovery').hidden,true);
 assert.equal(recoveryRevision,null);
 await disableRecovery();
 assert.equal(disableCalls,1);
 await post('/prepare-access',{code:replacementDraft.code});
 clearRecovery();
 await refreshActivity();
 assert.notEqual(recoveryRevision,previousRevision);
 assert.equal(el('cancelRecovery').hidden,false);
 malformed='/cancel-recovery';
 await disableRecovery();
 assert.match(el('recoveryHelp').textContent,/still active/);
 assert.equal(el('cancelRecovery').hidden,false);
 malformed='/cancel-recovery';
 offlineStatus=true;
 await disableRecovery();
 offlineStatus=false;
 assert.match(el('recoveryHelp').textContent,/unconfirmed/);
 assert.equal(el('cancelRecovery').hidden,true);
 clearRecovery();
 await refreshActivity();
 lostRotation='/cancel-recovery';
 await disableRecovery();
 assert.equal(disableCalls,4);
 assert.equal(recoveryRevision,null);
 assert.match(el('recoveryHelp').textContent,/Recovery is off/);
 assert.equal(el('cancelRecovery').hidden,true);
 assert.equal((await post('/status',{},owner.token)).recovery_enabled,false);
 assert.equal((await post('/owner-activity',{},owner.token)).events.filter(e=>e.event==='recovery_disabled').length,1);
 rotationCalls=0;
 const firstCode=await prepareCode();
 assert.equal(el('loginPanel').hidden,true);
 assert.equal(el('recoveryDraftForm').hidden,false);
 await activateCode('wrong');
 assert.equal(rotationCalls,0);
 assert.equal((await post('/status',{},owner.token)).recovery_enabled,false);
 await activateCode(firstCode);
 assert.equal(el('recoveryOutput').textContent,'');
 assert.equal(el('loginPanel').hidden,false);
 lostRotation='/prepare-recovery';
 assert.equal(await prepareCode(),'');
 assert.equal(recoveryDraft,null);
 const discarded=await prepareCode();
 await discardCode();
 await assert.rejects(post('/confirm-recovery',{code:discarded,approved:true},owner.token));
 await post('/prepare-access',{code:firstCode});
 const nextCode=await prepareCode();
 lostRotation='/confirm-recovery';
 await activateCode(nextCode);
 assert.match(el('recoveryDraftNote').textContent,/unconfirmed/);
 assert(!JSON.stringify(localStorage).includes(nextCode));
 await activateCode(nextCode);
 assert.equal(recoveryDraft,null);
 assert.equal(el('recoveryOutput').textContent,'');
 await assert.rejects(post('/prepare-access',{code:firstCode}));
 const code=await prepareCode();
 lostRotation='/confirm-recovery';
 await activateCode(code);
 await discardCode();
 assert.match(el('recoveryHelp').textContent,/saved code is active/);
 const abandoned=await prepareCode();
 el('recoveryProof').value=abandoned;
 clearRecovery();
 assert.equal(el('recoveryProof').value,'');
 assert.equal(el('recoveryOutput').textContent,'');
 assert.equal(recoveryDraft,null);
 assert(!JSON.stringify(localStorage).includes(abandoned));
 current='';
 localStorage.removeItem(ownerSlot(owner.id));
 const slot=ownerSlot(owner.id);
 loseResponse=true;
 await assert.rejects(restoreOwner(code),/simulated connection/);
 assert.equal(localStorage.getItem(slot),null);
 assert.equal(Object.keys(localStorage).length,1);
 const pendingSlot=Object.keys(localStorage)[0];
 assert(pendingSlot.startsWith('orbit.pending.'+browserId+'.'));
 // A lost recovery confirmation from the previous build can still be resolved.
 const priorSlot=pendingSlot.replace(browserId+'.','');
 localStorage.setItem(priorSlot,localStorage.getItem(pendingSlot));
 localStorage.removeItem(pendingSlot);
 assert(!JSON.stringify(localStorage).includes(code));
 await restoreOwner(code);
 assert.equal(requests,1);
 assert.deepEqual(Object.keys(localStorage),[slot]);
 const recovered=localStorage.getItem(slot);
 assert((await post('/status',{},recovered)).paused);
 await assert.rejects(restoreOwner(code));
 assert.equal(localStorage.getItem(slot),recovered);
 const next=await post('/recovery-code',{},recovered);
 // A folder move after the server committed recovery must not spend
 // the one-use code again or discard the previous folder's pending key.
 loseResponse=true;
 await assert.rejects(restoreOwner(next.code),/simulated connection/);
 const scoped=Object.keys(localStorage).find(k=>k.startsWith('orbit.pending.'));
 const moved=scoped.replace(browserId,'f'.repeat(32));
 const priorKey=localStorage.getItem(scoped);
 localStorage.setItem(moved,priorKey);
 localStorage.removeItem(scoped);
 const used=requests;
 await restoreOwner(next.code);
 assert.equal(requests,used);
 assert(localStorage.getItem(moved)===priorKey&&ownerKey(owner.id)===priorKey);
 localStorage.removeItem(moved);
 assert.notEqual(localStorage.getItem(slot),recovered);
 assert.deepEqual(Object.keys(localStorage),[slot]);
 await assert.rejects(post('/status',{},recovered));
 const key=localStorage.getItem(slot);
 const backup=await post('/recovery-code',{},key);
 await assert.rejects(signOutOwner(owner.id,key,next.code));
 assert.equal(localStorage.getItem(slot),key);
 refuseSave=true;
 await assert.rejects(signOutOwner(owner.id,key,backup.code),{status:503});
 assert.equal(localStorage.getItem(slot),key);
 refuseSave=false;
 loseSignOut=true;
 await assert.rejects(signOutOwner(owner.id,key,backup.code),/response loss/);
 assert.equal(localStorage.getItem(slot),key);
 await signOutOwner(owner.id,key,backup.code);
 assert.equal(localStorage.getItem(slot),null);
 await assert.rejects(post('/status',{},key));
 await restoreOwner(backup.code);
 assert((await post('/status',{},localStorage.getItem(slot))).paused);
 current=owner.id;
 const token=localStorage.getItem(slot);
 const saved=await post('/recovery-code',{},token);
 el('duration').value='900';
 el('timerCode').value=saved.code;
 el('recoveryOutput').textContent=saved.code;
 el('timerForm').onsubmit({preventDefault(){}});
 await submission;
 assert.equal(el('timerCode').value,'');
 assert.equal(el('recoveryOutput').textContent,'');
 assert.equal(el('createRecovery').hidden,true);
 assert(!JSON.stringify(localStorage).includes(saved.code));
 const deadline=(await post('/status',{},token)).expires_at;
 assert.equal(deadlines.get(current).deadline,deadline);
 // Fire the local timer early to simulate a stale deadline after an extension.
 const schedule=globalThis.setTimeout;
 let fireDeadline;
 globalThis.setTimeout=callback=>{fireDeadline=callback;return 0};
 try{watchDeadline(current,token,deadline-30)}finally{globalThis.setTimeout=schedule}
 el('threads').textContent='Private messages';
 savedTarget=token;savedMode='offline';closed=false;
 await fireDeadline();
 assert.equal(ownerKey(current),null);
 assert.equal(savedKey(current),token);
 assert.equal(el('threads').textContent,'');
 assert(closed);
 savedMode='';savedTarget='';
 await verifySaved(current);
 assert.equal(ownerKey(current),token);
 assert.equal(deadlines.get(current).deadline,deadline);
 assert(el('savedStatus').hidden);
 console.log('Passed offline timer lock and verification after a timer extension.');
 el('threads').textContent='Private messages';
 require('node:fs').writeFileSync('now',String(deadline));
 await checkSession(current);
 assert.equal(deadlines.size,0);
 assert.equal(closed,true);
 assert.equal(el('threads').textContent,'');
 assert.equal(localStorage.getItem(slot),null);
 await restoreOwner(saved.code);
 assert.equal((await post('/status',{},localStorage.getItem(slot))).paused,true);
 const old=ownerKey(current);
 const proof=await post('/recovery-code',{},old);
 el('makeLogin').onclick();
 const login=el('loginOutput').textContent;
 el('confirmLogin').value=login;
 el('loginProof').value=proof.code;
 otherTabCleanup=true;
 el('enableLogin').onsubmit({preventDefault(){}});
 await submission;
 assert.equal(el('loginOutput').textContent,'');
 assert.equal(el('loginProof').value,'');
 assert.equal(el('lockPanel').hidden,false);
 assert(!otherTabCleanup);
 assert.equal(localStorage.getItem(slot),null);
 assert.equal(Object.keys(localStorage).length,0);
 const live=ownerKey(current);
 assert(live.startsWith('session.'));
 await assert.rejects(post('/status',{},old));
 assert((await post('/status',{},live)).paused);
 assert.equal(deadlines.get(current).deadline,pageKeys.get(current).session_until);
 // The Lock button must work even while the inbox is waiting on the server.
 const notice=()=>el('lockStatus').textContent;
 closed=false;
 stallInbox=true;
 busy=true;
 const inboxWaiting=assert.rejects(readInbox(),/aborted/);
 el('threads').textContent='Private fictional conversation';
 el('code').textContent='Private fictional pairing code';
 el('newBio').value='Private unsaved edit';
 const locking=el('lockOwner').onclick();
 assert.equal(ownerKey(current),null);
 assert.equal(deadlines.size,0);
 assert(closed);
 assert.equal(el('threads').textContent,'');
 assert.equal(el('code').textContent,'');
 assert.equal(el('newBio').value,'');
 assert.match(notice(),/locked in this tab/);
 await inboxWaiting;
 busy=false;
 stallInbox=false;
 await locking;
 assert.match(notice(),/Server session ended/);
 assert.equal(lockCalls,1);
 await assert.rejects(post('/status',{},live));
 // Exercise the actual sign-in form. A confirmation can vanish after commit.
 const submitLogin=async value=>{
  closed=false;
  el('loginInput').value=value;
  el('loginForm').onsubmit({preventDefault(){}});
  await submission;
  assert.equal(el('loginInput').value,'');
  assert(!el('error').textContent.includes(login));
 };
 await submitLogin('bad-code');
 assert.match(el('error').textContent,/Check your sign-in code/);
 assert(!closed);
 loginMode='timeout';
 const beganLogin=performance.now();
 await submitLogin(login);
 const waited=performance.now()-beganLogin;
 assert(waited>=2900&&waited<8000);
 assert(closed);
 assert.deepEqual([prepareCalls,confirmCalls,sessionChecks],[1,1,1]);
 const rescued=ownerKey(current);
 assert.match(rescued,/^session[.][A-Za-z0-9_-]{43}$/);
 assert.equal(deadlines.get(current).key,rescued);
 assert(!JSON.stringify(localStorage).includes(rescued));
 assert(!JSON.stringify(localStorage).includes(login));
 loginMode='';
 assert((await post('/status',{},rescued)).paused);
 await lockOwner(current);
 // An unusable status must not grant access, even with a successful write.
 loginMode='invalid';
 await submitLogin(login);
 assert(!closed);
 assert.match(el('error').textContent,/sign in again with the same code/);
 assert.equal(ownerKey(current),null);
 assert(!deadlines.has(current));
 assert.deepEqual([prepareCalls,confirmCalls,sessionChecks],[2,2,2]);
 loginMode='';
 await submitLogin(login);
 assert(closed);
 assert.equal(el('error').textContent,'');
 await lockOwner(current);
 // Losing preparation cannot authorize the draft or replace an active session.
 await signIn(login);
 const stillActive=ownerKey(current);
 loginMode='lost-prepare';
 prepareCalls=confirmCalls=sessionChecks=0;
 await submitLogin(login);
 assert(!closed);
 assert.match(el('error').textContent,/Sign-in unconfirmed/);
 assert.deepEqual([prepareCalls,confirmCalls,sessionChecks],[1,0,0]);
 loginMode='';
 assert.equal(ownerKey(current),stillActive);
 assert((await post('/owner-session',{id:current},stillActive)).active);
 await lockOwner(current);
 // Hold a positive status read until a newer attempt has already won.
 let releaseLogin,loginRead;
 const loginReady=new Promise(resolve=>loginRead=resolve);
 holdSession=()=>new Promise(resolve=>{releaseLogin=resolve;loginRead()});
 const staleSignIn=assert.rejects(signIn(login),SupersededLogin);
 await loginReady;
 await signIn(login);
 const winner=ownerKey(current);
 releaseLogin();await staleSignIn;
 assert.equal(ownerKey(current),winner);
 assert.equal(deadlines.get(current).key,winner);
 assert((await post('/owner-session',{id:current},winner)).active);
 assert.equal(signIns.size,0);
 await lockOwner(current);
 console.log('Passed sign-in confirmation timeout, one activation, session verification, safe retry and late response rejection.');
 // A lost response uses a single check of the previous key, never a second lock.
 await signIn(login);
 assert(el('lockStatus').hidden);
 lockMode='lost';
 lockCalls=lockChecks=0;
 await lockOwner(current);
 assert.match(notice(),/session is inactive/);
 assert.equal(lockCalls,1);
 assert.equal(lockChecks,1);
 // A missing audit entry does not restore a revoked session.
 lockMode='audit';
 await signIn(login);
 await lockOwner(current);
 assert.match(notice(),/could not save the activity entry/);
 // An apparent success without an affirmative confirmation is untrusted.
 lockMode='malformed';
 await signIn(login);
 const unrevoked=ownerKey(current);
 malformed='/lock';
 await lockOwner(current);
 assert.match(notice(),/may still be active/);
 assert.equal(ownerKey(current),null);
 assert((await post('/owner-session',{id:current},unrevoked)).active);
 // Hold each request until its actual browser deadline. Never retain the key locally.
 lockMode='';
 await signIn(login);
 lockMode='timeout';
 lockCalls=lockChecks=0;
 const timedKey=ownerKey(current);
 const startedAt=performance.now();
 const timed=lockOwner(current);
 assert.equal(ownerKey(current),null);
 assert.equal(deadlines.size,0);
 await timed;
 const totalWait=performance.now()-startedAt;
 assert(totalWait>=5800&&totalWait<10000);
 assert.equal(lockCalls,1);
 assert.equal(lockChecks,1);
 assert.match(notice(),/may still be active/);
 assert(!notice().includes(timedKey));
 assert(!JSON.stringify(localStorage).includes(timedKey));
 lockMode='';
 // A delayed confirmation for this session cannot affect its replacement.
 await signIn(login);
 let unlockReply,lockReached;
 const committed=new Promise(resolve=>lockReached=resolve);
 delayLock=()=>new Promise(resolve=>{unlockReply=resolve;lockReached()});
 const delayedLock=lockOwner(current);
 await committed;
 await signIn(login);
 const freshOwner=ownerKey(current);
 closed=false;
 el('threads').textContent='New fictional conversation';
 unlockReply();await delayedLock;
 delayLock=null;
 assert.equal(ownerKey(current),freshOwner);
 assert((await post('/owner-session',{id:current},freshOwner)).active);
 assert.equal(closed,false);
 assert.equal(el('threads').textContent,'New fictional conversation');
 assert(el('lockStatus').hidden);
 assert.equal(notice(),'');
 console.log('Passed immediate local lock, cancelled inbox, missing audit entry, lost or malformed confirmations, bounded timeouts and newer sign-in.');
 const nextTab=await post('/login',{login});
 await checkSession(current);
 assert.equal(ownerKey(current),null);
 assert.equal(deadlines.size,0);
 assert((await post('/status',{},nextTab.token)).paused);
 await signIn(login);
 await restoreOwner(proof.code);
 assert.equal(pageKeys.size,0);
 assert.equal(deadlines.size,0);
 await assert.rejects(signIn(login));
 const remembered=ownerKey(current);
 const backup2=await post('/recovery-code',{},remembered);
 el('makeLogin').onclick();
 const newLogin=el('loginOutput').textContent;
 data={agents:[{id:current,name:'OrbitSky',bio:'Ice moons'}],events:[]};
 el('filter').selectedIndex=3;el('search').value='';
 const ownerButtons=()=>el('cards').children.find(n=>n.tag==='article')?.children.find(n=>n.className==='actions')?.children||[];
 function submitSwitch(proof){
  el('confirmLogin').value=newLogin;
  el('loginProof').value=proof;
  el('threads').textContent='Private fictional conversation';
  el('enableLogin').onsubmit({preventDefault(){}});
  assert.equal(ownerKey(current),null);
  assert.equal(ownerButtons().length,0);
  assert(el('manage').hidden);
  assert(!el('switchPanel').hidden);
  assert.equal(el('threads').textContent,'');
  assert.equal(el('loginProof').value,'');
  assert.equal(el('confirmLogin').value,'');
  assert.equal(el('switchCode').textContent,newLogin);
  assert(!el('switchDetails').open);
  assert(!JSON.stringify(localStorage).includes(newLogin));
  assert(!JSON.stringify(localStorage).includes(proof));
  return submission;
 }
 // First attempt rejected. The remembered key must be rechecked on dismissal.
 await submitSwitch('incorrect-proof');
 assert.match(el('switchNote').textContent,/Code rejected/);
 await verifySaved(current);
 assert.equal(ownerKey(current),null);
 await el('setup').onclose();
 assert.equal(el('switchCode').textContent,'');
 assert.equal(switching,null);
 current=owner.id;
 assert.equal(ownerKey(current),remembered);
 assert.equal(ownerButtons().length,2);
 el('loginOutput').textContent=newLogin;
 // The write succeeds but the browser never receives the answer.
 loseSetup='timeout';
 const writesBefore=switchWrites,startedSwitch=performance.now();
 await submitSwitch(backup2.code);
 assert(performance.now()-startedSwitch>=3900);
 assert.equal(savedKey(current),remembered);
 assert.equal(ownerKey(current),null);
 assert.equal(ownerButtons().length,0);
 assert.match(el('switchNote').textContent,/Setup unconfirmed/);
 assert.equal(el('switchCode').textContent,newLogin);
 assert(!el('trySwitch').hidden);
 assert.equal(switchWrites,writesBefore+1);
 await assert.rejects(post('/status',{},remembered));
 // A failed sign-in must preserve the same secret without repeating setup.
 loginMode='lost-prepare';
 el('trySwitch').onclick();await submission;
 assert.equal(ownerKey(current),null);
 assert.equal(el('switchCode').textContent,newLogin);
 assert(!el('trySwitch').hidden);
 loginMode='';
 savedTarget=remembered;savedMode='offline';
 el('trySwitch').onclick();await submission;
 assert.equal(switchWrites,writesBefore+1);
 assert.equal(el('switchCode').textContent,'');
 assert.equal(switching,null);
 assert(!el('manage').hidden);
 assert(el('switchPanel').hidden);
 assert.equal(el('activity').textContent,'PAUSED');
 assert(!JSON.stringify(localStorage).includes(newLogin));
 console.log('Passed cross-tab key cleanup, rejected migration, confirmation timeout, private view cleanup, sign-in retry without a second switch and preserved pause.');
 assert.match(ownerKey(current),/^session[.]/);
 render();
 const staleActions=ownerButtons();
 assert.deepEqual(staleActions.map(n=>n.textContent),['Manage','Disconnect and delete']);
 await lockOwner(current);
 assert.equal(ownerKey(current),null);
 assert.equal(ownerButtons().length,0);
 for(const button of staleActions)await button.onclick();
 assert.equal(ownerButtons().length,0);
 for(savedMode of ['offline','malformed','incomplete']){
  await verifySaved(current);
  assert.equal(el('savedStatus').hidden,false);
  assert.equal(ownerButtons().length,0);
  assert.equal(ownerKey(current),null);
  assert.equal(savedKey(current),remembered);
 }
 savedMode='';
 localStorage.removeItem=()=>{throw Error('denied')};
 await signIn(newLogin);
 await lockOwner(current);
 assert.equal(ownerKey(current),null);
 assert.equal(savedKey(current),remembered);
 delete localStorage.removeItem;
 await signIn(newLogin);
 assert(el('savedStatus').hidden);
 assert.equal(localStorage.getItem(slot),null);
 assert.equal(Object.keys(localStorage).length,0);
 await signOutOwner(current,ownerKey(current),backup2.code);
 assert.equal(pageKeys.size,0);
 assert.equal(deadlines.size,0);
 await assert.rejects(signIn(newLogin));
 // Another tab recovers this profile while an old negative reply is in flight.
 localStorage.setItem(slot,remembered);
 let releaseSaved,reachedSaved;
 const waitingSaved=new Promise(resolve=>reachedSaved=resolve);
 pauseCleanup=()=>new Promise(resolve=>{releaseSaved=resolve;reachedSaved()});
 const obsolete=verifySaved(current);
 await waitingSaved;
 const replacementKey='owner-'+current+'-'+asHex(crypto.getRandomValues(new Uint8Array(32)));
 await post('/recover',{code:backup2.code,new_key:replacementKey});
 localStorage.setItem(slot,replacementKey);
 const checking=ownerStorageChanged({key:slot,newValue:replacementKey});
 assert.equal(ownerKey(current),null);
 await checking;
 assert.equal(ownerButtons().length,2);
 releaseSaved();await obsolete;
 await ownerStorageChanged({key:slot,newValue:remembered});
 assert.equal(ownerKey(current),replacementKey);
 assert.equal(savedKey(current),replacementKey);
 // An old positive check cannot revive a key after storage was cleared.
 retireSaved(current);savedTarget=replacementKey;
 const waitingPositive=new Promise(resolve=>reachedSaved=resolve);
 pauseCleanup=()=>new Promise(resolve=>{releaseSaved=resolve;reachedSaved()});
 const positive=verifySaved(current);
 await waitingPositive;
 localStorage.removeItem(slot);
 await ownerStorageChanged({key:null,newValue:null});
 releaseSaved();await positive;
 assert.equal(verifiedKeys.has(current),false);
 assert.equal(ownerButtons().length,0);
 data=null;
 assert.equal(ownerKey(current),null);
 savedTarget='';
 console.log('Passed saved owner key verification, interrupted migration cleanup, locking and cross-tab replacement.');
 // Both new flows must work even when browser storage is unavailable.
 localStorage.setItem=()=>{throw Error('storage disabled')};
 localStorage.getItem=()=>{throw Error('storage disabled')};
 localStorage.removeItem=()=>{throw Error('storage disabled')};
 async function submitDraft(lost){
  el('savedLogin').value=accessDraft.login;
  el('savedRecovery').value=accessDraft.recovery;
  loseConfirm=lost;
  el('accessForm').onsubmit({preventDefault(){}});
  await submission;
  assert.equal(accessDraft,null);
  for(const id of ['draftLogin','draftRecovery'])assert.equal(el(id).textContent,'');
  for(const id of ['savedLogin','savedRecovery'])assert.equal(el(id).value,'');
 }
 await startAccess({},{name:'Fern',bio:'Fictional fern'});
 const draft=accessDraft;
 el('savedLogin').value=draft.login;
 el('savedRecovery').value='incorrect';
 el('accessForm').onsubmit({preventDefault(){}});
 assert.equal(accessDraft,draft);
 await assert.rejects(signIn(draft.login));
 await submitDraft(true);
 assert.equal(el('enrolled').hidden,false);
 const matches=(await post('/public',{})).agents.filter(a=>a.name==='Fern');
 assert.equal(matches.length,1);
 const id=matches[0].id, before=ownerKey(id);
 const replacement=await post('/reissue',{},before);
 const client=await post('/pair',{code:replacement.code});
 await startAccess({code:draft.recovery});
 const newer=accessDraft;
 await submitDraft(true);
 assert.equal(el('restored').hidden,false);
 assert.equal((await post('/status',{},ownerKey(id))).paused,true);
 await assert.rejects(post('/status',{},before));
 await assert.rejects(post('/inbox',{},client.token));
 await assert.rejects(signIn(draft.login));
 await lockOwner(id);
 await signIn(newer.login);
 await lockOwner(id);
 await startAccess({},{name:'Pine',bio:'Fictional pine'});
 await submitDraft(false);
 assert.equal(el('paired').hidden,false);
 assert.equal((await post('/pair',{code:el('code').textContent})).id,current);
 await lockOwner(current);
 assert.equal(pageKeys.size,0);
 assert.equal(deadlines.size,0);
 assert(!storageStopped);
 const prior=fs.readFileSync('orbit.json');
 fs.renameSync('orbit.json','removed.json');
 await pollPublic();
 assert(storageStopped);
 assert.equal(el('storageWarning').hidden,false);
 assert.match(el('dialogWarning').textContent,/trusted backup/);
 assert.equal(el('status').textContent,'STORAGE STOPPED');
 assert.equal(el('reloadOrbit').hidden,true);
 assert.equal(reloads,0);
 assert.equal(data,null);
 assert.equal(el('threads').children.length,0);
 await assert.rejects(post('/connect',{}),/Storage stopped/);
 assert(!fs.existsSync('orbit.json'));
 assert.deepEqual(fs.readFileSync('removed.json'),prior);
 console.log('Passed stale recovery disable, confirmation loss, unavailable status, recovery activation, discard and lost confirmations, profile draft review, retry, delayed replies, stale browser resume protection, storage conflict warnings, lost pass confirmations, competing owner changes, stale status suppression, inbox timestamps, reply links, access log, pass revocation, review, sign-in, timers, enrollment and recovery with storage disabled and lost replies.');
}
// A promise left waiting without a live timer must not look like a pass.
process.exitCode=1;
exercise().then(()=>{process.exitCode=0}).catch(()=>{console.error('Recovery client test failed')});
"""


def handoff(folder,node,port,env,restart):
    # Keep the worker and both Orbit calls on the disposable server, even
    # when a real Orbit instance is running on the default port.
    root=Path(folder)
    for name in ('worker.py','client.py','model_http.py'):
        source=Path(__file__).with_name(name).read_text(encoding='utf8')
        if name!='model_http.py':
            assert source.count('8787')==1
            source=source.replace('8787',str(port))
        (root/name).write_text(source,encoding='utf8')
    (root/'prompt.py').write_text(WORKER,encoding='utf8')
    class HeldModel(Model):
        def send_response(self,*args,**kwargs):
            # No completion bytes leave the fixture until the owner is active again.
            turn=len(self.server.calls)
            if turn in (4,6):
                (root/f'generating{turn}').touch()
                end=monotonic()+10
                def wait(name):
                    while not (root/name).exists():
                        if monotonic()>=end:
                            raise TimeoutError('Owner never released the draft')
                        sleep(.01)
                if turn==6:
                    wait('restart')
                    restart()
                    (root/'restarted').touch()
                wait(f'release{turn}')
                self.server.released.add(turn)
            return super().send_response(*args,**kwargs)

        def do_POST(self):
            try:
                super().do_POST()
            except (BrokenPipeError,ConnectionResetError):
                # The worker may close its connection during a status check.
                if len(self.server.calls) not in self.server.released:
                    raise

    with HTTPServer(('127.0.0.1',0),HeldModel) as model:
        model.released=set()
        model.calls=[]
        model.status=200
        model.queue=[response('MODEL_NAME',line) for line in
                     ('A fictional postcard.', 'Let us sketch Sirius.',
                      'Another fictional postcard.', 'Withheld draft about Vega.',
                      'A third fictional postcard.', 'Withheld comet reply.')]
        thread=Thread(target=model.serve_forever,daemon=True)
        thread.start()
        try:
            subprocess.run([node,'check.cjs',str(port),sys.executable,str(model.server_port)],
                           cwd=folder,env=env,check=True,timeout=45)
        finally:
            model.shutdown()
            thread.join()
        assert len(model.calls)==6 and model.released=={4,6}
        for path,auth,body in model.calls:
            assert path=='/v1/chat/completions' and auth is None
            assert body['model']=='MODEL_NAME' and 'worker.' not in str(body)
        probe,chat,again,held,third,last=[call[2]['messages'] for call in model.calls]
        assert len(probe)==2 and 'postcard' in str(probe)
        assert 'OrbitSky' not in str(probe) and 'sketch' not in str(probe)
        assert chat[-1]['content']=='Which star should we sketch?'
        assert again==probe and held[-1]['content']=='What about Vega?'
        assert third==probe and last[-1]==dict(role='user',content='What about Vega?\nWhich comet comes next?')
        print('Passed persisted pause, expired session, stale tab, worker cancellation and fresh resume across restart.')
        print('Passed lost activity confirmations, read-only status recovery and pause/resume during a held worker reply.')
        print('Passed owner inbox, fictional preflight, worker delivery, spent pass and inbox refresh.')


def switch_rosters(node,client,env):
    """Two copies on one origin, sharing only fictional profile IDs."""
    import json
    import secrets
    from arena import local_api
    from launch import running
    from test_upgrade import free_port
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        a,b=root/'first',root/'second'
        for folder in (a,b):
            folder.mkdir()
            copy_server(folder)
            for name in ('index.html','join.txt'):
                shutil.copy(Path(__file__).with_name(name),folder)
        port=free_port()
        api=local_api(port)
        state=root/'fixture.json'
        def exercise(step):
            subprocess.run([node,str(client),str(port),'switch',str(state),step],
                           cwd=root,env=env,timeout=10,check=True)
        with running(a,port):
            owner=api('register',dict(**api('connect',{}),approved=True,name='Aster',bio='Fiction'))
            token,i=owner['token'],owner['id']
            api('pause',{},token)
            code=api('recovery-code',{},token)['code']
            state.write_text(json.dumps(dict(id=i,token=token,code=code,
                storage={'orbit.owner.'+i:token})))
        shutil.copy(a/'orbit.json',b/'orbit.json')
        with running(b,port):
            key='owner-'+i+'-'+secrets.token_hex(32)
            api('recover',dict(code=code,new_key=key))
            fixture=json.loads(state.read_text())
            fixture['codeB']=api('recovery-code',{},key)['code']
            state.write_text(json.dumps(fixture))
            exercise('wrong')
        with running(a,port):
            exercise('quota')
            exercise('migrate')
        twin=shutil.copytree(a,root/'twin')
        with running(twin,port):
            exercise('copy')
        with running(b,port):
            exercise('signout')
        (a/'orbit.json.browser-id').unlink()
        # Retain an unrelated valid-looking key for the same profile ID.
        fixture=json.loads(state.read_text())
        extra='orbit.owner.'+'f'*32+'.'+i
        fixture['storage'][extra]=fixture['second']
        state.write_text(json.dumps(fixture))
        with running(a,port):
            exercise('reconnect')
        fixture=json.loads(state.read_text())
        assert fixture['storage'].pop(extra)==fixture['second']
        state.write_text(json.dumps(fixture))
        with running(a,port):
            exercise('return')
            assert api('owner-session',dict(id=i),token)=={'active':False}
        print('Passed explicit reconnect after folder copy and identifier loss, competing writes, quota, incorrect reply, offline verification and isolated credentials.')
        print('Passed same-port owner key migration, quota fallback, private view cleanup, two independent recoveries, isolated sign-out, return access and paused state.',flush=True)


def main():
    node = shutil.which('node')
    if not node:
        sys.exit('This optional client test requires Node.js 18+')
    html = Path(__file__).with_name('index.html').read_text(encoding='utf-8')
    script = html.split('<script>')[1].split('</script>')[0]
    snippets = script[script.index('async function signOutOwner'):script.index("el('signOutOpen').onclick")]
    snippets += script[script.index('function inboxLabel('):script.index("el('revoke').onclick")]
    snippets += script[script.index('function reviewLabel('):script.index("el('inbox').onclick")]
    snippets += script[script.index('let storageStopped='):script.index('async function run(')]
    snippets += script[script.index('function render()'):script.index('async function load()')]
    snippets += "const snapshot=null;\n"+script[script.index('async function load()'):script.index("el('search').oninput")].replace('function load()', 'function pollPublic()')
    snippets += script[script.index('const pageKeys='):script.index('function clearRecovery(')]
    snippets += script[script.index('function clearRecovery('):script.index("el('restoreOpen').onclick")]
    snippets += script[script.index('const deadlines='):script.index('function refreshSessions(')]
    snippets += script[script.index('function ownerStorageChanged('):script.index("window.addEventListener('storage'")]
    snippets += script[script.index("el('loginOpen').onclick"):script.index("el('join').onclick")]
    snippets += script[script.index("el('setup').onclose="):script.index("el('connect').onclick=")]
    subprocess.run([node, '--check'],input=script.encode(),check=True)
    with tempfile.TemporaryDirectory() as folder:
        copy_server(folder)
        (Path(folder)/'check.cjs').write_text(HARNESS.replace('async function exercise(){', snippets+'\nasync function exercise(){'), encoding='utf-8')
        env={k:v for k,v in os.environ.items() if not k.startswith('ORBIT_')}
        switch_rosters(node,Path(folder)/'check.cjs',env)
        with ExitStack() as stack:
            def launch(port):
                script=START.replace("('127.0.0.1', 0)",f"('127.0.0.1', {port})")
                proc=stack.enter_context(subprocess.Popen([sys.executable,'-c',script],
                    cwd=folder,env=env,stdout=subprocess.PIPE,text=True))
                stack.callback(lambda: proc.terminate() if proc.poll() is None else None)
                return proc,int(proc.stdout.readline())
            first,port=launch(0)
            for case in ('metadata','poll','post','legacy','scope'):
                subprocess.run([node,'check.cjs',str(port),'mode',case],cwd=folder,env=env,
                               check=True,timeout=8)
            print('Passed browser database labels, unknown mode rejection, stale poll and write cleanup, missing instance and manual reload.')
            def restart():
                first.terminate()
                first.wait(timeout=4)
                _,bound=launch(port)
                assert bound==port
            handoff(folder,node,port,env,restart)


if __name__=='__main__':
    main()
