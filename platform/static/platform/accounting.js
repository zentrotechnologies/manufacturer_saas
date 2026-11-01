'use strict';
(() => {
  const el=id=>document.getElementById(id),form=el('configuration-form'),fields=form.elements;
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const state={writable:false,tenant:null,kind:'books',page:1,historyPage:1,record:null,dirty:false,saving:false,generation:0,books:new Map()};
  const labels={books:'book',years:'financial year',accounts:'account'};
  const keys={books:['code','name','currency','description','active'],years:['book_id','starts_on','ends_on','closed','active'],accounts:['book_id','code','name','account_type','posting_allowed','description','active']};
  const identities={books:['code','currency'],years:['book_id','starts_on','ends_on'],accounts:['book_id','code','account_type']};
  const base=()=>`/api/Accounting/${state.tenant.slug}/`,root=()=>base()+state.kind+'/';
  const flatten=value=>typeof value==='string'?value:Array.isArray(value)?value.map(flatten).join('\n'):Object.entries(value||{}).map(([key,v])=>(key==='detail'?'':key.replaceAll('_',' ')+': ')+flatten(v)).join('\n');
  function notice(text=''){el('message').textContent=text;el('message').hidden=!text;}
  async function api(url,options={}) {
    const csrf=document.cookie.split('; ').find(v=>v.startsWith('csrftoken='))?.split('=')[1]||'';
    const response=await fetch(url,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-CSRFToken':csrf}});
    const body=await response.json().catch(()=>({detail:'Unable to read the server response. Refresh before retrying an uncertain save.'}));
    if(response.status===401){location.assign(manufacturerSignInURL((state.platform || state.context?.platform_admin || state.ctx?.platform_admin) ? null : (state.tenant?.slug || state.company?.slug)));throw Error('Sign in again.');}
    if(!response.ok)throw Error(flatten(body.errors||body));
    if(body.data===undefined)throw Error('The server response is incomplete. Refresh the register before retrying an uncertain save.');
    return body.data;
  }
  function discard(){return !state.saving&&(!state.dirty||confirm('Discard unsaved accounting details?'));}
  function pagination(data,prefix=''){el(prefix+'previous').disabled=data.page<=1;el(prefix+'next').disabled=data.page>=data.pages;el(prefix+'page').textContent=`Page ${data.page} of ${data.pages}`;}
  async function bookName(id){
    if(!state.books.has(id)){const book=await api(base()+'books/'+id+'/');state.books.set(id,book.code+' · '+book.name);}
    return state.books.get(id);
  }
  async function list(){
    if(state.saving)return;const generation=++state.generation,kind=state.kind;notice();
    const query=new URLSearchParams({page:state.page,page_size:el('page-size').value,search:el('search').value,active:el('status').value});
    if(kind!=='books'&&el('book-filter').value)query.set('book',el('book-filter').value);
    const data=await api(root()+'?'+query);
    const books=await Promise.all([...new Set(data.results.map(value=>value.book_id).filter(Boolean))].map(async id=>[id,await bookName(id)]));
    if(generation!==state.generation)return;
    const names=new Map(books);state.page=data.page;state.record=null;state.dirty=false;el('register').hidden=false;el('detail').hidden=true;
    el('book-filter-label').hidden=kind==='books';el('search-label').hidden=kind==='years';
    el('new-record').textContent='+ Add '+labels[kind];
    el('rows').innerHTML=data.results.map(value=>`<tr><td><strong>${esc(kind==='years'?value.starts_on+' → '+value.ends_on:value.code+' · '+value.name)}</strong></td><td>${kind==='books'?esc(value.currency)+(value.description?'<br>'+esc(value.description):''):esc(names.get(value.book_id))+'<br>'+esc(kind==='years'?(value.closed?'Closed':'Open'):value.account_type+' · '+(value.posting_allowed?'Posting account':'Grouping account'))}</td><td>${value.active?'Active':'Inactive'} · R${value.version}</td><td><button class="row-action" data-open="${value.id}">Open →</button></td></tr>`).join('')||'<tr><td colspan="4">No matching records. Add a '+labels[kind]+' when your accountant has confirmed its details.</td></tr>';
    el('count').textContent=`${data.count} ${labels[kind]}${data.count===1?'':'s'}`;pagination(data);
    el('rows').querySelectorAll('[data-open]').forEach(button=>button.onclick=()=>open(Number(button.dataset.open)).catch(error=>notice(error.message)));
  }
  async function render(value){
    state.record=value;state.dirty=false;form.reset();
    for(const label of form.querySelectorAll('[data-for]')){
      label.hidden=!label.dataset.for.split(' ').includes(state.kind);
      for(const field of label.querySelectorAll('input,select,textarea'))field.disabled=label.hidden;
    }
    for(const key of keys[state.kind]){
      const field=fields[key];field.disabled=false;
      field.required=['code','name','book_id','starts_on','ends_on'].includes(key);
      if(field.tagName==='SELECT'&&key!=='book_id')jQuery(field).val(typeof value?.[key]==='boolean'?(value[key]?'1':'0'):value?.[key]??(key==='currency'?'INR':key==='account_type'?'asset':'1')).trigger('change');
      else field.value=value?.[key]??'';
      if(value&&identities[state.kind].includes(key))field.disabled=true;
    }
    fields.name.maxLength=state.kind==='books'?120:160;
    if(state.kind!=='books'){
      jQuery(fields.book_id).empty().append(new Option('Choose a book','',false,false));
      if(value){const label=await bookName(value.book_id);jQuery(fields.book_id).append(new Option(label,value.book_id,true,true));}
      jQuery(fields.book_id).trigger('change');
      if(!value&&state.kind==='years')jQuery(fields.closed).val('0').trigger('change');
    }
    fields.reason.value='';state.dirty=false;
    el('record-title').textContent=value?`${labels[state.kind]} · Revision ${value.version}`:'Add '+labels[state.kind];
    el('register').hidden=true;el('detail').hidden=false;el('history').hidden=!value;
    el('new-record').hidden=true;
    if(!state.writable)for(const control of form.querySelectorAll('input,select,textarea,button[type=submit]'))control.disabled=true;
    el('save-record').hidden=!state.writable;
  }
  async function open(id){if(!discard())return;clearTimeout(timer);const generation=++state.generation;const value=await api(root()+id+'/');if(generation!==state.generation)return;await render(value);state.historyPage=1;await history();}
  async function history(){
    if(!state.record)return;const id=state.record.id,generation=state.generation;
    const data=await api(root()+id+'/history/?page='+state.historyPage);if(generation!==state.generation||state.record?.id!==id)return;
    state.historyPage=data.page;pagination(data,'history-');
    el('history-rows').innerHTML=data.results.map(event=>`<tr><td>${esc(new Date(event.created_at).toLocaleString())}<br>${esc(event.actor)}</td><td>R${event.version}</td><td>${Object.entries(event.snapshot).filter(([key])=>!['id','version'].includes(key)).map(([key,value])=>`${esc(key.replaceAll('_',' '))}: ${esc(typeof value==='boolean'?(value?'Yes':'No'):value)}`).join('<br>')}</td><td>${esc(event.reason)}</td></tr>`).join('');
  }
  jQuery('select').select2({width:'100%'});
  for(const target of [fields.book_id,el('book-filter')]){
    jQuery(target).select2({width:'100%',placeholder:target===fields.book_id?'Choose an active book':'All books',allowClear:true,ajax:{delay:250,transport:(params,success,failure)=>{
      const query=new URLSearchParams({search:params.data.term||'',page:params.data.page||1,page_size:10});if(target===fields.book_id)query.set('active','1');
      api(base()+'books/?'+query).then(data=>success({results:data.results.map(book=>({id:book.id,text:book.code+' · '+book.name})),pagination:{more:data.page<data.pages}})).catch(failure);
      return {abort:()=>{}};
    },processResults:data=>data}});
  }
  form.oninput=()=>state.dirty=true;jQuery(form).find('select').on('change',()=>state.dirty=true);
  fields.starts_on.onchange=()=>{
    if(!state.record&&/^\d{4}-04-01$/.test(fields.starts_on.value))fields.ends_on.value=String(Number(fields.starts_on.value.slice(0,4))+1).padStart(4,'0')+'-03-31';
  };
  form.onsubmit=async event=>{
    event.preventDefault();if(state.saving)return;state.saving=true;el('save-record').disabled=true;notice();
    try{
      const values={reason:fields.reason.value};
      for(const key of keys[state.kind])values[key]=['active','closed','posting_allowed'].includes(key)?fields[key].value==='1':fields[key].value;
      if(state.record)values.version=state.record.version;
      const saved=await api(root()+(state.record?state.record.id+'/':''),{method:state.record?'PATCH':'POST',body:JSON.stringify(values)});
      if(state.kind==='books')state.books.set(saved.id,saved.code+' · '+saved.name);
      ++state.generation;await render(saved);state.historyPage=1;await history();notice('Configuration and its change history saved.');
    }catch(error){notice(error.message);}finally{state.saving=false;el('save-record').disabled=false;}
  };
  async function back(){if(discard()){await list();el('new-record').hidden=!state.writable;}}
  for(const id of ['back','register-link'])el(id).onclick=()=>back().catch(error=>notice(error.message));
  el('new-record').onclick=()=>{if(discard()){clearTimeout(timer);++state.generation;render(null).catch(error=>notice(error.message));}};
  jQuery('#kind').on('change',()=>{if(!discard()){jQuery('#kind').val(state.kind).trigger('change.select2');return;}state.kind=el('kind').value;state.page=1;list().catch(error=>notice(error.message));});
  jQuery('#status,#page-size,#book-filter').on('change',()=>{state.page=1;list().catch(error=>notice(error.message));});
  let timer;el('search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{state.page=1;list().catch(error=>notice(error.message));},250);};
  for(const direction of ['previous','next']){
    el(direction).onclick=()=>{state.page+=direction==='next'?1:-1;list().catch(error=>notice(error.message));};
    el('history-'+direction).onclick=()=>{state.historyPage+=direction==='next'?1:-1;history().catch(error=>notice(error.message));};
  }
  el('logout').onclick=async()=>{if(!discard())return;try{await api('/api/User/logout',{method:'POST',body:'{}'});state.dirty=false;location.assign(`/m/${state.tenant.slug}/login/`);}catch(error){notice(error.message);}};
  window.addEventListener('beforeunload',event=>{if(state.dirty){event.preventDefault();event.returnValue='';}});
  (async()=>{try{
    const context=await api('/api/workspace/context/'),preferred=new URLSearchParams(location.search).get('manufacturer');
    const member=context.memberships.find(value=>value.manufacturer.slug===preferred)||context.memberships[0];
    if(context.platform_admin||!member){applyManufacturerBrand(null);notice('Accounting setup requires a manufacturer-admin account.');return;}
    state.writable=member.permissions?.accounting?.manage!==false;state.tenant=member.manufacturer;applyManufacturerBrand(state.tenant);el('company-name').textContent=state.tenant.name;el('account').textContent=context.name;
    el('role-name').textContent=member.custom_role?.name||(member.role==='admin'?'Manufacturer Admin':'Employee');el('overview').href='/?manufacturer='+encodeURIComponent(state.tenant.slug);
    if(member.role!=='admin'){notice('Employee accounting permissions await confirmation. Ask your manufacturer administrator to configure accounting.');return;}
    el('new-record').hidden=!state.writable;await list();
  }catch(error){notice(error.message);}})();
})();
