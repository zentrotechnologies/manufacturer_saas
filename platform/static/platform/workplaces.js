'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const state={tenant:null,admin:false,page:1,historyPage:1,site:null,dirty:false,saving:false,generation:0};
  const root=()=>`/api/Attendance/${state.tenant.slug}/workplaces/`;
  const fields=()=>el('site-form').elements;
  const flatten=value=>typeof value==='string'?value:Array.isArray(value)?value.map(flatten).join('\n'):Object.entries(value||{}).map(([key,v])=>(key==='detail'?'':key.replaceAll('_',' ')+': ')+flatten(v)).join('\n');
  function notice(value=''){el('message').textContent=value;el('message').hidden=!value;}
  async function api(url,options={}) {
    const csrf=document.cookie.split('; ').find(v=>v.startsWith('csrftoken='))?.split('=')[1]||'';
    const response=await fetch(url,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-CSRFToken':csrf}});
    const body=await response.json().catch(()=>({detail:'Unable to read the server response.'}));
    if(response.status===401){location.assign(manufacturerSignInURL((state.platform || state.context?.platform_admin || state.ctx?.platform_admin) ? null : (state.tenant?.slug || state.company?.slug)));throw Error('Sign in again.');}
    if(!response.ok)throw Error(flatten(body.errors||body));
    return body.data;
  }
  function discard(){return !state.saving&&(!state.dirty||confirm('Discard unsaved workplace details?'));}
  function pagination(data,prefix=''){
    el(prefix+'previous').disabled=data.page<=1;el(prefix+'next').disabled=data.page>=data.pages;
    el(prefix+'page').textContent=`Page ${data.page} of ${data.pages}`;
  }
  async function list(){
    const generation=++state.generation;
    const query=new URLSearchParams({page:state.page,page_size:el('page-size').value,search:el('search').value,active:el('status').value});
    const data=await api(root()+'?'+query);if(generation!==state.generation)return;
    state.page=data.page;el('register').hidden=false;el('detail').hidden=true;state.site=null;state.dirty=false;
    el('rows').innerHTML=data.results.map(site=>`<tr><td><strong>${esc(site.name)}</strong></td><td>${esc(site.address)}</td><td>${esc(site.radius_metres)} m radius<br>GPS uncertainty ≤ ${esc(site.maximum_accuracy_metres)} m</td><td>${site.active?'Active':'Inactive'} · R${site.version}</td><td>${state.admin?`<button class="row-action" data-open="${site.id}">Open →</button>`:'Configured by administrator'}</td></tr>`).join('');
    el('count').textContent=`${data.count} workplace${data.count===1?'':'s'}`;pagination(data);
    el('rows').querySelectorAll('[data-open]').forEach(button=>button.onclick=()=>open(Number(button.dataset.open)).catch(error=>notice(error.message)));
  }
  function render(site){
    state.site=site;state.dirty=false;el('register').hidden=true;el('detail').hidden=false;
    el('site-title').textContent=site?.id?`${site.name} · Revision ${site.version}`:'Add workplace';
    el('site-form').reset();
    for(const key of ['name','address','latitude','longitude','radius_metres','maximum_accuracy_metres'])fields()[key].value=site?.[key]??'';
    jQuery(fields().active).val(site?.active===false?'0':'1').trigger('change');
    fields().reason.value='';el('history').hidden=!site?.id;state.dirty=false;
  }
  async function open(id){if(!discard())return;const generation=++state.generation;const site=await api(root()+id+'/');if(generation!==state.generation)return;render(site);state.historyPage=1;await history();}
  async function history(){
    if(!state.site?.id)return;const id=state.site.id,generation=state.generation;
    const data=await api(root()+id+'/history/?page='+state.historyPage);
    if(generation!==state.generation||state.site?.id!==id)return;
    state.historyPage=data.page;pagination(data,'history-');
    el('history-rows').innerHTML=data.results.map(event=>`<tr><td>${esc(new Date(event.created_at).toLocaleString())}<br>${esc(event.actor)}</td><td>R${event.version} · ${event.snapshot.active?'Active':'Inactive'}</td><td>${esc(event.snapshot.latitude)}, ${esc(event.snapshot.longitude)}<br>${esc(event.snapshot.radius_metres)} m / uncertainty ${esc(event.snapshot.maximum_accuracy_metres)} m</td><td>${esc(event.reason)}</td></tr>`).join('');
  }
  el('site-form').oninput=()=>state.dirty=true;
  jQuery('select').select2({width:'100%'});
  jQuery(fields().active).on('change',()=>state.dirty=true);
  el('site-form').onsubmit=async event=>{
    event.preventDefault();if(state.saving)return;state.saving=true;el('save-site').disabled=true;notice();
    try{
      const values={};for(const key of ['name','address','latitude','longitude','radius_metres','maximum_accuracy_metres','reason'])values[key]=fields()[key].value;
      values.active=fields().active.value==='1';if(state.site?.id)values.version=state.site.version;
      const updated=await api(root()+(state.site?.id?state.site.id+'/':''),{method:state.site?.id?'PATCH':'POST',body:JSON.stringify(values)});
      ++state.generation;render(updated);state.historyPage=1;await history();notice('Workplace revision and change history saved.');
    }catch(error){notice(error.message);}finally{state.saving=false;el('save-site').disabled=false;}
  };
  for(const id of ['back','register-link'])el(id).onclick=()=>{if(discard())list().catch(error=>notice(error.message));};
  el('new-site').onclick=()=>{if(discard()){++state.generation;render(null);}};
  for(const direction of ['previous','next']){
    el(direction).onclick=()=>{state.page+=direction==='next'?1:-1;list().catch(error=>notice(error.message));};
    el('history-'+direction).onclick=()=>{state.historyPage+=direction==='next'?1:-1;history().catch(error=>notice(error.message));};
  }
  jQuery('#status,#page-size').on('change',()=>{state.page=1;list().catch(error=>notice(error.message));});
  let timer;el('search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{state.page=1;list().catch(error=>notice(error.message));},250);};
  el('logout').onclick=async()=>{if(!discard())return;try{await api('/api/User/logout',{method:'POST',body:'{}'});state.dirty=false;location.assign(`/m/${state.tenant.slug}/login/`);}catch(error){notice(error.message);}};
  window.addEventListener('beforeunload',event=>{if(state.dirty){event.preventDefault();event.returnValue='';}});
  (async()=>{try{
    const context=await api('/api/workspace/context/');
    const preferred=new URLSearchParams(location.search).get('manufacturer');
    const member=context.memberships.find(value=>value.manufacturer.slug===preferred)||context.memberships[0];
    if(context.platform_admin||!member){applyManufacturerBrand(null);el('register').hidden=true;notice('Workplace access requires an assigned manufacturer account.');return;}
    state.tenant=member.manufacturer;state.admin=member.role==='admin'&&member.permissions?.workplaces?.manage!==false;applyManufacturerBrand(state.tenant);
    el('overview').href='/?manufacturer='+encodeURIComponent(state.tenant.slug);el('company-name').textContent=state.tenant.name;
    el('role-name').textContent=state.admin?'Manufacturer Admin':'Employee';el('account').textContent=context.name;
    el('new-site').hidden=!state.admin;if(!state.admin){el('status').closest('label').hidden=true;}
    await list();
  }catch(error){notice(error.message);}})();
})();
