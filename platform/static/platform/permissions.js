'use strict';
(() => {
  const el = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const state = {company:null,platform:false,role:'admin',data:null,dirty:false,busy:false,page:1,history:1,generation:0,mode:'builtin',customId:null,rolePage:1,changePage:1};
  const copy = value => JSON.parse(JSON.stringify(value));
  const base = () => `/api/workspace/${encodeURIComponent(state.company.slug)}/`;
  const root = () => state.mode==='entitlement'?base()+'entitlements/':state.mode==='custom'?base()+'roles/'+(state.customId?state.customId+'/':'?template=1'):base()+`role-permissions/${state.role}/`;
  function notice(text='') { el('message').textContent=text;el('message').hidden=!text; }
  function errorText(value) { return typeof value==='object'&&value!==null ? Object.entries(value).map(([key,v])=>key+': '+errorText(v)).join(' ') : String(value); }
  async function api(url,options={}) {
    const response=await fetch(url,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-CSRFToken':document.cookie.split('; ').find(v=>v.startsWith('csrftoken='))?.split('=')[1]||''}});
    const data=await response.json().catch(()=>({errors:'The server response could not be read. Reload before retrying.'}));
    if(response.status===401) location.assign(manufacturerSignInURL(state.platform?null:state.company?.slug));
    if(!response.ok) throw Error(errorText(data.errors||data));
    return data.data;
  }
  function lock(value) {
    state.busy=value;el('policy-form').inert=value||!state.data;
    for(const id of ['save','defaults','reload','admin-tab','employee-tab','platform-tab','new-role','entitlement-open','members-open','changes-open','assign-role'])el(id).disabled=value;
    jQuery('#custom-role,#role-member,#assignment-role').prop('disabled',value).trigger('change.select2');
    jQuery('#manufacturer').prop('disabled',value).trigger('change.select2');
    el('save').textContent=value?'Saving…':'Save role permissions';
  }
  function dirty(value) { state.dirty=value;el('dirty-status').textContent=value?'Unsaved permission changes':'No unsaved changes'; }
  function mayLeave() { return !state.busy&&(!state.dirty||confirm('Discard unsaved permission changes?')); }
  function rows() { return state.data.groups.flatMap(group=>group.items.map(item=>({...item,group:group.label}))); }
  function matrix() {
    if(!state.data)return;
    const query=el('search').value.trim().toLowerCase();
    const all=rows().filter(row=>(row.label+' '+row.group).toLowerCase().includes(query));
    const size=Number(el('matrix-size').value),pages=Math.max(1,Math.ceil(all.length/size));state.page=Math.max(1,Math.min(state.page,pages));
    let group='';
    el('permission-rows').innerHTML=all.slice((state.page-1)*size,state.page*size).map(row=>{
      const section=group===row.group?'':`<tr class="permission-group"><td colspan="5">${esc(row.group)}</td></tr>`;group=row.group;
      const fixed=state.data.protected.includes(row.module);
      const cells=['read','manage','export'].map(action=>{
        const allowed=state.data.limits[row.module][action],checked=state.data.rules[row.module][action];
        return `<td>${allowed?`<input type="checkbox" data-module="${row.module}" data-action="${action}" aria-label="${esc(row.label)} ${action==='read'?'View':action==='manage'?'Manage':'Export'}" ${checked?'checked':''} ${fixed||state.busy?'disabled':''}>`:'<span aria-label="Not available for this role">—</span>'}</td>`;
      }).join('');
      return section+`<tr><td><strong>${esc(row.label)}</strong></td>${cells}<td><small>${fixed?'Protected':state.data.limits[row.module].manage?'Within role authority':state.data.limits[row.module].read?'View / personal scope':'Unavailable for this role'}</small></td></tr>`;
    }).join('')||'<tr><td colspan="5">No modules match this search.</td></tr>';
    el('matrix-summary').textContent=`${all.length} module${all.length===1?'':'s'}`;el('matrix-position').textContent=`Page ${state.page} of ${pages}`;
    el('matrix-previous').disabled=state.page<=1;el('matrix-next').disabled=state.page>=pages;
  }
  async function history(generation=state.generation) {
    if(state.mode!=='builtin'){el('history-rows').innerHTML='<tr><td colspan="3">Use Company permission history above for entitlement, role and assignment changes.</td></tr>';el('history-summary').textContent='Company history retains every revision';el('history-position').textContent='';el('history-previous').disabled=true;el('history-next').disabled=true;return;}
    const data=await api(root()+'history/?'+new URLSearchParams({page:state.history,page_size:el('history-size').value}));
    if(generation!==state.generation)return;
    state.history=data.page;
    const labels=Object.fromEntries(rows().map(row=>[row.module,row.label]));
    el('history-rows').innerHTML=data.results.map(event=>`<tr><td>${esc(new Date(event.created_at).toLocaleString())}<br>Revision ${event.version}</td><td>${esc(event.actor)}</td><td>${esc(event.reason)}<details><summary>View saved access</summary><ul>${Object.entries(event.snapshot.rules).map(([module,actions])=>`<li>${esc(labels[module]||module)}: ${esc(Object.entries(actions).filter(([,allowed])=>allowed).map(([action])=>action==='read'?'View':action==='manage'?'Manage':'Export').join(', ')||'No access')}</li>`).join('')}</ul></details></td></tr>`).join('')||'<tr><td colspan="3">No permission revisions have been saved. Default role access applies.</td></tr>';
    el('history-summary').textContent=`${data.count} retained revisions`;el('history-position').textContent=`Page ${data.page} of ${data.pages}`;
    el('history-previous').disabled=data.page<=1;el('history-next').disabled=data.page>=data.pages;
  }
  async function load() {
    if(!state.company||state.role==='platform')return;
    const generation=++state.generation;notice();lock(true);el('policy-form').inert=true;
    try {
      const data=await api(root());if(generation!==state.generation)return;
      state.data=data;state.page=1;state.history=1;el('reason').value='';dirty(false);
      el('custom-fields').hidden=state.mode!=='custom';el('role-title-input').value=data.name||'';el('role-active').checked=data.active!==false;
      el('policy-form').hidden=false;el('save').hidden=(state.mode==='entitlement'&&!state.platform)||(state.mode==='custom'&&state.platform);el('defaults').hidden=el('save').hidden;
      el('role-title').textContent=state.mode==='entitlement'?'Company entitlement · '+state.company.name:state.mode==='custom'?'Custom role · '+(data.name||'New role'):(state.role==='admin'?'Manufacturer Admin':'Employee')+' · '+state.company.name;
      el('version-summary').textContent=data.version>0?`Saved revision ${data.version}. Review changes before saving.`:'Default role access. No company-specific policy has been saved.';
      lock(false);matrix();await history(generation);
    } catch(error) {notice(error.message);state.data=null;el('permission-rows').innerHTML='<tr><td colspan="5">Permissions could not load. Reload before making changes.</td></tr>';} finally {lock(false);el('policy-form').inert=!state.data||(state.mode==='entitlement'&&!state.platform)||(state.mode==='custom'&&state.platform);}
  }
  async function chooseRole(role) {
    if(!mayLeave())return;
    state.mode='builtin';state.role=role;dirty(false);++state.generation;
    for(const name of ['admin','employee','platform'])el(name+'-tab').classList.toggle('active',name===role);
    el('platform-info').hidden=role!=='platform';el('role-editor').hidden=role==='platform'||!state.company;
    const target=new URL(location.href);target.searchParams.set('role',role);if(state.company)target.searchParams.set('manufacturer',state.company.slug);window.history.replaceState(null,'',target);
    if(role!=='platform'&&!state.company){notice('Choose a manufacturer workspace first.');return;}
    if(role!=='platform')await load();
  }
  async function company(value) {
    if(!mayLeave()) {
      if(state.company){jQuery('#manufacturer').append(new Option(state.company.name,state.company.slug,true,true)).trigger('change.select2');}
      return;
    }
    state.company=value;state.mode='builtin';state.customId=null;selectedMember=null;jQuery('#role-member,#assignment-role').val(null).trigger('change.select2');el('assignment-reason').value='';dirty(false);el('role-tools').hidden=false;el('new-role').hidden=state.platform;el('members-open').hidden=state.platform;await roleList();el('workspace').hidden=false;el('role-editor').hidden=state.role==='platform';
    const target=new URL(location.href);target.searchParams.set('manufacturer',value.slug);window.history.replaceState(null,'',target);
    document.dispatchEvent(new CustomEvent('workspace-navigation-context',{detail:{tenant:value,view:'overview'}}));
    await load();
  }
  el('permission-rows').addEventListener('change',event=>{
    const input=event.target;if(!input.matches('input[data-module]')||state.busy||!state.data)return;
    const row=state.data.rules[input.dataset.module];row[input.dataset.action]=input.checked;
    if(input.dataset.action==='read'&&!input.checked){row.manage=false;row.export=false;}
    if(input.checked&&input.dataset.action!=='read')row.read=true;
    dirty(true);matrix();
    el('permission-rows').querySelector(`[data-module="${input.dataset.module}"][data-action="${input.dataset.action}"]`)?.focus();
  });
  el('reason').oninput=()=>dirty(true);
  el('policy-form').onsubmit=async event=>{
    event.preventDefault();if(!state.data||state.busy)return;
    const body={version:state.data.version,rules:copy(state.data.rules),reason:el('reason').value.trim()};
    if(state.mode==='custom'){body.name=el('role-title-input').value.trim();body.active=el('role-active').checked;if(!body.name){notice('Enter a role name.');return;}}
    if(state.mode==='custom'&&state.customId&&state.data.active&&!body.active&&body.reason.length<10){notice('Enter a reason of at least 10 characters to deactivate this role.');return;}
    lock(true);matrix();notice();
    try {state.data=await api(state.mode==='custom'?base()+'roles/'+(state.customId?state.customId+'/':''):root(),{method:'POST',body:JSON.stringify(body)});if(state.mode==='custom'){state.customId=state.data.id;await roleList();}dirty(false);el('reason').value='';el('version-summary').textContent=`Saved revision ${state.data.version}.`;el('role-title').textContent=state.mode==='custom'?'Custom role · '+state.data.name:el('role-title').textContent;notice(state.mode==='entitlement'?'Company entitlement saved. Role access is immediately limited by these grants.':'Role permissions saved. They apply to subsequent requests.');await history();document.dispatchEvent(new CustomEvent('workspace-navigation-context',{detail:{tenant:state.company,refresh:true}}));}
    catch(error){notice(error.message+' If the connection was interrupted, reload and check revision history before retrying.');}
    finally{lock(false);matrix();}
  };
  async function roleList(){
    const data=await api(base()+'roles/?'+new URLSearchParams({page:state.rolePage,page_size:10}));state.rolePage=data.page;
    el('custom-role').innerHTML='<option value="">Choose a custom role</option>'+data.results.map(r=>`<option value="${r.id}">${esc(r.name)}${r.active?'':' (inactive)'}</option>`).join('');
    jQuery('#custom-role').val(state.customId).trigger('change.select2');el('roles-position').textContent=`Page ${data.page} of ${data.pages}`;el('roles-prev').disabled=data.page<=1;el('roles-next').disabled=data.page>=data.pages;
  }
  async function management(mode,id=null){if(!mayLeave())return;state.mode=mode;state.role='admin';state.customId=id;dirty(false);el('role-editor').hidden=false;el('platform-info').hidden=true;await load();}
  el('entitlement-open').onclick=()=>management('entitlement');el('new-role').onclick=()=>management('custom');
  jQuery('#custom-role').on('change',()=>{const id=Number(el('custom-role').value);if(id)management('custom',id);});
  for(const suffix of ['prev','next'])el('roles-'+suffix).onclick=async()=>{if(state.busy)return;state.rolePage+=suffix==='next'?1:-1;try{await roleList();}catch(e){notice(e.message);}};
  el('role-title-input').oninput=()=>dirty(true);el('role-active').onchange=()=>dirty(true);
  let selectedMember=null;
  el('members-open').onclick=()=>{el('role-members').hidden=!el('role-members').hidden;};
  jQuery('#role-member').select2({width:'100%',placeholder:'Search employees',ajax:{delay:250,transport:(params,success,failure)=>{api(base()+'role-members/?'+new URLSearchParams(params.data)).then(success).catch(failure);},data:p=>({search:p.term||'',page:p.page||1,page_size:10}),processResults:d=>({results:d.results.map(m=>({id:m.id,text:m.username+' · '+m.role_name,member:m})),pagination:{more:d.page<d.pages}})}}).on('select2:select',event=>{selectedMember=event.params.data.member;const select=el('assignment-role');select.innerHTML='<option value="">Default Employee</option>';if(selectedMember.role_id)select.add(new Option(selectedMember.role_name,selectedMember.role_id,true,true));jQuery(select).trigger('change.select2');});
  jQuery('#assignment-role').select2({width:'100%',placeholder:'Default Employee',allowClear:true,ajax:{delay:250,transport:(params,success,failure)=>{api(base()+'roles/?'+new URLSearchParams(params.data)).then(success).catch(failure);},data:p=>({search:p.term||'',page:p.page||1,page_size:10,active:'true'}),processResults:d=>({results:d.results.map(r=>({id:r.id,text:r.name})),pagination:{more:d.page<d.pages}})}});
  el('assign-role').onclick=async()=>{if(!selectedMember||state.busy){notice('Choose an employee first.');return;}const reason=el('assignment-reason').value.trim();lock(true);try{await api(base()+'role-members/'+selectedMember.id+'/',{method:'POST',body:JSON.stringify({role_id:Number(el('assignment-role').value)||null,previous_role_id:selectedMember.role_id,reason})});selectedMember=null;jQuery('#role-member').val(null).trigger('change');el('assignment-reason').value='';notice('Employee role assigned. The next request uses the new permissions.');}catch(e){notice(e.message);}finally{lock(false);}};
  async function changes(){const d=await api(base()+'permission-changes/?'+new URLSearchParams({page:state.changePage,page_size:10}));state.changePage=d.page;el('changes-rows').innerHTML=d.results.map(e=>`<tr><td>${esc(new Date(e.created_at).toLocaleString())}</td><td>${esc(e.actor)}<br>${esc({entitlement:'Company entitlement',role:'Custom role',assignment:'Employee assignment'}[e.kind]||e.kind)}</td><td>${esc(e.reason)}<details><summary>Saved change</summary>${e.snapshot.name?'<p>'+esc(e.snapshot.name)+(e.snapshot.active?' · Active':' · Inactive')+'</p>':''}${e.snapshot.rules?'<ul>'+Object.entries(e.snapshot.rules).filter(([,r])=>r.read).map(([m,r])=>'<li>'+esc(m)+': '+Object.entries(r).filter(([,v])=>v).map(([a])=>({read:'View',manage:'Manage',export:'Export'}[a])).join(', ')+'</li>').join('')+'</ul>':'<p>'+ (e.snapshot.role_id?'Custom role assigned.':'Default Employee access restored.')+'</p>'}</details></td></tr>`).join('')||'<tr><td colspan="3">No changes recorded.</td></tr>';el('changes-position').textContent=`Page ${d.page} of ${d.pages}`;el('changes-prev').disabled=d.page<=1;el('changes-next').disabled=d.page>=d.pages;}
  el('changes-open').onclick=()=>{el('all-changes').hidden=false;changes().catch(e=>notice(e.message));};
  for(const suffix of ['prev','next'])el('changes-'+suffix).onclick=()=>{state.changePage+=suffix==='next'?1:-1;changes().catch(e=>notice(e.message));};
  el('defaults').onclick=()=>{if(state.data&&!state.busy){state.data.rules=copy(state.data.limits);dirty(true);matrix();notice('Default choices restored locally. Enter a reason and save to apply.');}};
  for(const role of ['admin','employee','platform'])el(role+'-tab').onclick=()=>chooseRole(role);
  el('reload').onclick=()=>{if(mayLeave()){dirty(false);load();}};
  el('search').oninput=()=>{state.page=1;matrix();};jQuery('#matrix-size').on('change',()=>{state.page=1;matrix();});
  for(const direction of ['previous','next']){
    el('matrix-'+direction).onclick=()=>{state.page+=direction==='next'?1:-1;matrix();};
    el('history-'+direction).onclick=()=>{state.history+=direction==='next'?1:-1;history().catch(error=>notice(error.message));};
  }
  jQuery('#history-size').on('change',()=>{state.history=1;if(state.data)history().catch(error=>notice(error.message));});
  el('logout').onclick=async()=>{if(mayLeave()){await api('/api/User/logout',{method:'POST',body:'{}'});dirty(false);location.assign(state.platform?'/accounts/login/':`/m/${state.company.slug}/login/`);}};
  window.addEventListener('beforeunload',event=>{if(state.dirty||state.busy){event.preventDefault();event.returnValue='';}});
  (async()=>{try{
    const context=await api('/api/workspace/context/');state.platform=context.platform_admin;el('account').textContent=context.name;
    const params=new URLSearchParams(location.search),preferred=params.get('manufacturer');
    jQuery('select:not([data-remote])').select2({width:'100%'});
    if(state.platform){applyManufacturerBrand(null);el('company-name').textContent='ZentroTechnologies LLP';el('role-name').textContent='Platform administration';el('company-picker').hidden=false;el('platform-tab').hidden=false;
      jQuery('#manufacturer').select2({width:'100%',placeholder:'Choose a manufacturer',ajax:{url:'/api/workspace/manufacturers/',dataType:'json',delay:250,data:value=>({search:value.term||'',page:value.page||1,page_size:10}),processResults:payload=>({results:payload.data.results.map(row=>({id:row.slug,text:row.name,company:row})),pagination:{more:payload.data.page<payload.data.pages}})}}).on('select2:select',event=>company(event.params.data.company));
      if(preferred){const data=await api(`/api/workspace/${encodeURIComponent(preferred)}/role-permissions/admin/`);jQuery('#manufacturer').append(new Option(data.manufacturer.name,data.manufacturer.slug,true,true)).trigger('change.select2');await company(data.manufacturer);}
    }else{const member=context.memberships.find(row=>row.manufacturer.slug===preferred)||(preferred?null:context.memberships.find(row=>row.role==='admin')||context.memberships[0]);applyManufacturerBrand(member?.manufacturer||null);el('company-name').textContent=member?.manufacturer.name||'No workspace assigned';el('role-name').textContent=member?.role==='admin'?'Manufacturer Admin':'Employee';if(!member||member.role!=='admin'){notice('Roles & permissions are available to your Manufacturer Admin.');return;}await company(member.manufacturer);}
    if(params.get('role')==='employee')await chooseRole('employee');else if(params.get('role')==='platform'&&state.platform){el('workspace').hidden=false;await chooseRole('platform');}
  }catch(error){applyManufacturerBrand(null);notice(error.message);}})();
})();
