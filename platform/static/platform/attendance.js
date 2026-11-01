'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const state={tenant:null,admin:false,open:false,latest:null,busy:false,pending:null,page:1,generation:0};
  const root=()=>`/api/Attendance/${state.tenant.slug}/`;
  const flatten=value=>typeof value==='string'?value:Array.isArray(value)?value.map(flatten).join('\n'):Object.entries(value||{}).map(([key,v])=>(key==='detail'?'':key.replaceAll('_',' ')+': ')+flatten(v)).join('\n');
  function notice(text=''){el('message').textContent=text;el('message').hidden=!text;}
  async function api(url,options={}){
    const csrf=document.cookie.split('; ').find(v=>v.startsWith('csrftoken='))?.split('=')[1]||'';
    const response=await fetch(url,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-CSRFToken':csrf}});
    const body=await response.json().catch(()=>null);
    if(response.status===401){location.assign(manufacturerSignInURL((state.platform || state.context?.platform_admin || state.ctx?.platform_admin) ? null : (state.tenant?.slug || state.company?.slug)));throw Error('Sign in again.');}
    if(!response.ok){const error=Error(flatten(body?.errors||body||{detail:'Unable to confirm the server response.'}));error.status=response.status;throw error;}
    if(!body||!body.data)throw Error('Unable to confirm the server response.');return body.data;
  }
  function buttons(){
    el('clock').textContent=state.busy?'Checking location / recording…':state.open?'Clock out using GPS':'Clock in using GPS';
    el('clock').disabled=state.busy||Boolean(state.pending)||!el('workplace').value;
    el('retry').hidden=!state.pending;el('retry').disabled=state.busy;el('pending-help').hidden=!state.pending;
    el('refresh').disabled=state.busy;el('logout').disabled=state.busy||Boolean(state.pending);
    jQuery('#workplace').prop('disabled',!state.tenant||state.open||state.busy||Boolean(state.pending));
  }
  async function current(){
    const result=await api(root()+'status/');state.open=result.open;state.latest=result.latest;
    el('current-status').textContent=state.open?'You are clocked in':'You are clocked out';
    el('current-help').textContent=result.correction?`Attendance closed by approved correction #${result.correction.id} at ${new Date(result.correction.departure).toLocaleString()}. Original GPS record retained.`:state.open?`Started ${new Date(state.latest.received_at).toLocaleString()} · ${state.latest.workplace.name} · captured revision ${state.latest.workplace.version}`:state.latest?`Last departure recorded ${new Date(state.latest.received_at).toLocaleString()}`:'No attendance has been recorded yet.';
    if(state.open){
      el('workplace').replaceChildren(new Option(state.latest.workplace.name,String(state.latest.workplace.id),true,true));
      jQuery('#workplace').prop('disabled',true).trigger('change');
    }else{
      el('workplace').replaceChildren();jQuery('#workplace').prop('disabled',false).val(null).trigger('change');
    }
    buttons();
  }
  async function list(){
    const generation=++state.generation;
    const query=new URLSearchParams({page:state.page,page_size:el('page-size').value,start:el('start').value,end:el('end').value,scope:el('scope').value});
    const mode=el('view').value;
    const data=await api(root()+mode+'/?'+query);if(generation!==state.generation)return;
    state.page=data.page;el('previous').disabled=data.page<=1;el('next').disabled=data.page>=data.pages;
    el('page').textContent=`Page ${data.page} of ${data.pages}`;const label=mode==='sessions'?'session':'attendance record';el('count').textContent=`${data.count} ${label}${data.count===1?'':'s'}`;
    el('period-help').textContent=mode==='sessions'?'Dates select server-recorded arrivals. Departures show the current paired result, even after the selected period. Elapsed time is the recorded interval only; it does not determine payable hours, breaks or overtime. Open sessions have no elapsed-time total.':'Dates select each server-recorded attendance event. These are original GPS-supported arrival/departure records.';
    if(mode==='sessions'){
      el('attendance-head').innerHTML='<tr><th>Employee / session</th><th>Workplace / captured revision</th><th>Arrival</th><th>Departure</th><th>Recorded interval</th><th>State</th></tr>';
      const interval=seconds=>seconds===null?'—':`${Math.floor(seconds/3600)} h ${Math.floor(seconds%3600/60)} min ${seconds%60} s`;
      el('rows').innerHTML=data.results.map(session=>`<tr><td>${esc(session.employee_name)}<br><small>${esc(session.session)}</small></td><td>${esc(session.workplace.name)} · R${session.workplace.version}</td><td>${esc(new Date(session.arrival_at).toLocaleString())}</td><td>${session.departure_at?esc(new Date(session.departure_at).toLocaleString()):'No departure recorded'}</td><td>${esc(interval(session.elapsed_seconds))}</td><td>${session.correction_id?'Corrected #'+session.correction_id:session.status==='closed'?'Closed':session.status==='open'?'Open':'Time discrepancy — review required'}</td></tr>`).join('');
      return;
    }
    el('attendance-head').innerHTML='<tr><th>Server time</th><th>Employee / session</th><th>Action</th><th>Workplace / captured revision</th><th>Distance / GPS uncertainty</th></tr>';
    el('rows').innerHTML=data.results.map(punch=>`<tr><td>${esc(new Date(punch.received_at).toLocaleString())}<br><small>GPS captured ${esc(new Date(punch.captured_at).toLocaleString())}</small></td><td>${esc(punch.employee_name)}<br><small>${esc(punch.session)}</small></td><td>${punch.kind==='in'?'Clock in':'Clock out'}</td><td>${esc(punch.workplace.name)} · R${punch.workplace.version}</td><td>${esc(punch.distance_metres)} m from centre<br>± ${esc(punch.accuracy_metres)} m</td></tr>`).join('');
  }
  function position(){return new Promise((resolve,reject)=>{
    if(!window.isSecureContext||!navigator.geolocation){reject(Error('This browser cannot provide GPS here. Use a supported browser over HTTPS.'));return;}
    navigator.geolocation.getCurrentPosition(resolve,error=>reject(Error(({1:'Location permission was denied. Allow location for this application and try again.',2:'Location is unavailable. Move to an area with a GPS signal and try again.',3:'Location request timed out. Obtain a fresh position and try again.'})[error.code]||'Unable to obtain your location.')),{enableHighAccuracy:true,timeout:15000,maximumAge:0});
  });}
  async function send(){
    const result=await api(root()+'punches/',{method:'POST',body:JSON.stringify(state.pending)});
    state.pending=null;notice(`${result.kind==='in'?'Clock-in':'Clock-out'} recorded at ${new Date(result.received_at).toLocaleString()}.`);
    await current();state.page=1;await list();
  }
  async function record(retry=false){
    if(state.busy)return;state.busy=true;notice();buttons();
    try{
      if(!retry){
        if(!el('workplace').value)throw Error('Choose a workplace first.');
        if(!window.crypto?.randomUUID)throw Error('Use a current browser over HTTPS to record attendance safely.');
        const fix=await position();
        state.pending={kind:state.open?'out':'in',workplace:Number(el('workplace').value),client_request_id:crypto.randomUUID(),
          latitude:fix.coords.latitude.toFixed(6),longitude:fix.coords.longitude.toFixed(6),
          // Add 0.1m for coordinate rounding; never understate reported uncertainty.
          accuracy_metres:(Math.ceil((fix.coords.accuracy+0.1)*100)/100).toFixed(2),captured_at:new Date(fix.timestamp).toISOString()};
      }
      await send();
    }catch(error){
      if(error.status&&error.status<500)state.pending=null;
      notice(error.message+(state.pending?' The request may already have been recorded. Use Retry the same request.':''));
    }finally{state.busy=false;buttons();}
  }
  jQuery('#scope,#page-size,#view').select2({width:'100%'});
  jQuery('#workplace').select2({width:'100%',placeholder:'Search active workplaces',ajax:{delay:250,transport:async(params,success,failure)=>{try{const data=await api(root()+'workplaces/?active=1&page='+(params.data.page||1)+'&search='+encodeURIComponent(params.data.term||''));success({results:data.results.map(site=>({id:site.id,text:site.name+' · '+site.radius_metres+' m'})),pagination:{more:data.page<data.pages}});}catch(error){failure(error);notice(error.message);}},processResults:value=>value}}).on('change',buttons);
  el('clock').onclick=()=>record();el('retry').onclick=()=>record(true);
  el('refresh').onclick=async()=>{try{await current();await list();}catch(error){notice(error.message);}};
  el('filters').onsubmit=event=>{event.preventDefault();state.page=1;list().catch(error=>notice(error.message));};
  for(const direction of ['previous','next'])el(direction).onclick=()=>{state.page+=direction==='next'?1:-1;list().catch(error=>notice(error.message));};
  el('logout').onclick=async()=>{if(state.pending)return;try{await api('/api/User/logout',{method:'POST',body:'{}'});location.assign(`/m/${state.tenant.slug}/login/`);}catch(error){notice(error.message);}};
  window.addEventListener('beforeunload',event=>{if(state.pending||state.busy){event.preventDefault();event.returnValue='';}});
  (async()=>{try{
    const context=await api('/api/workspace/context/'),preferred=new URLSearchParams(location.search).get('manufacturer');
    const member=context.memberships.find(value=>value.manufacturer.slug===preferred)||context.memberships[0];
    if(context.platform_admin||!member){applyManufacturerBrand(null);el('capture').hidden=true;notice('Attendance requires an assigned manufacturer account.');return;}
    state.tenant=member.manufacturer;state.admin=member.role==='admin';applyManufacturerBrand(state.tenant);
    el('overview').href='/?manufacturer='+encodeURIComponent(state.tenant.slug);el('company-name').textContent=state.tenant.name;
    el('role-name').textContent=state.admin?'Manufacturer Admin':'Employee';el('account').textContent=context.name;
    if(!state.admin){el('scope').replaceChildren(new Option('My records','mine'));jQuery('#scope').val('mine').trigger('change');}
    const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
    el('end').value=`${parts.year}-${parts.month}-${parts.day}`;const start=new Date(el('end').value+'T12:00:00Z');start.setUTCDate(start.getUTCDate()-29);el('start').value=start.toISOString().slice(0,10);
    await current();await list();
  }catch(error){notice(error.message);}})();
})();
