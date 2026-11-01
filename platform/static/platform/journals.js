'use strict';
(() => {
  const el=id=>document.getElementById(id),form=el('journal-form'),fields=form.elements;
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const state={writable:false,tenant:null,record:null,lines:[],page:1,linePage:1,historyPage:1,revisionPage:1,revision:null,events:[],dirty:false,saving:false,pending:null,evidencePage:1,evidenceRows:[],evidenceDirty:false,withdrawal:null,refreshRequired:false,generation:0};
  const base=()=>`/api/Accounting/${state.tenant.slug}/`,root=()=>base()+'journals/';
  const flatten=value=>typeof value==='string'?value:Array.isArray(value)?value.map(flatten).join('\n'):Object.entries(value||{}).map(([key,v])=>(key==='detail'?'':key.replaceAll('_',' ')+': ')+flatten(v)).join('\n');
  function notice(text='',success=false){el('message').textContent=text;el('message').hidden=!text;el('message').classList.toggle('form-error',!success);if(text&&!success)el('message').scrollIntoView({block:'nearest'});}
  async function api(url,options={}) {
    const csrf=document.cookie.split('; ').find(v=>v.startsWith('csrftoken='))?.split('=')[1]||'';
    let response;try{response=await fetch(url,{credentials:'same-origin',...options,headers:{...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),'X-CSRFToken':csrf}});}catch(error){throw Object.assign(Error('The connection was interrupted. If saving, retry the same save before starting another.'),{uncertain:true});}
    const body=await response.json().catch(()=>null);
    if(response.status===401){const wanted=state.tenant?.slug||new URLSearchParams(location.search).get('manufacturer');el('sign-in-again').href=manufacturerSignInURL(wanted);el('sign-in-again').hidden=false;throw Object.assign(Error('Your sign-in expired. Sign in again and reopen the journal before making changes.'),{uncertain:false,status:401});}
    if(!response.ok)throw Object.assign(Error(flatten(body?.errors||body||'The server could not complete this request.')),{uncertain:response.status>=500,status:response.status});
    if(!body||body.data===undefined)throw Object.assign(Error('The server response is incomplete. Retry the same save if its outcome is unknown.'),{uncertain:true});
    return body.data;
  }
  function discard(){return !state.saving&&!state.pending&&(!(state.dirty||state.evidenceDirty)||confirm('Discard unsaved journal or supporting-document details?'));}
  function cents(value){
    const text=String(value||'0').trim();if(!/^\d{1,16}(?:\.\d{1,2})?$/.test(text))return null;
    const [whole,fraction='']=text.split('.');return BigInt(whole)*100n+BigInt(fraction.padEnd(2,'0'));
  }
  function amount(value){
    const negative=value<0n;if(negative)value=-value;const digits=(value/100n).toString(),last=digits.slice(-3),prefix=digits.slice(0,-3);
    return `${negative?'-':''}₹ ${prefix?prefix.replace(/\B(?=(\d{2})+(?!\d))/g,',')+',':''}${last}.${(value%100n).toString().padStart(2,'0')}`;
  }
  function totalAmount(value){const [whole,fraction='']=String(value).split('.');return amount(BigInt(whole)*100n+BigInt(fraction.padEnd(2,'0')));}
  function balance(){
    let debit=0n,credit=0n,valid=state.lines.length>=2&&state.lines.length<=500;
    for(const line of state.lines){const d=cents(line.debit),c=cents(line.credit);if(d===null||c===null){valid=false;continue;}debit+=d;credit+=c;if(!line.account||(d>0n)===(c>0n))valid=false;}
    el('totals').textContent=`Debits ${amount(debit)} · Credits ${amount(credit)}`;
    el('balance-help').textContent=!valid?'Choose an account and one positive debit or credit on every line. Use at most two decimal places.':debit===credit?'Balanced exactly. This can be saved as a draft.':`Difference ${amount(debit-credit)}. Debits and credits must balance before saving.`;
    el('save-journal').disabled=!state.writable||state.saving||Boolean(state.pending)||state.refreshRequired||Boolean(state.record?.review_lock)||!valid||debit!==credit;
    return valid&&debit===credit;
  }
  function busy(){const locked=state.saving||Boolean(state.pending);el('journal-fields').disabled=!state.writable||locked||Boolean(state.record?.review_lock);el('journal-fields').inert=el('journal-fields').disabled;el('retry-save').hidden=!state.pending||state.saving;el('back').disabled=locked;el('logout').disabled=locked;for(const id of ['evidence-fields','withdrawal-fields']){const frozen=!state.writable||locked||Boolean(state.record?.review_lock)||(id==='evidence-fields'&&Boolean(state.withdrawal));el(id).disabled=frozen;el(id).inert=frozen;}balance();}
  function pagination(data,prefix=''){el(prefix+'previous').disabled=data.page<=1;el(prefix+'next').disabled=data.page>=data.pages;el(prefix+'page').textContent=`Page ${data.page} of ${data.pages}`;}
  function remote(select,kind,filters,placeholder){
    const item=jQuery(select);if(item.hasClass('select2-hidden-accessible'))item.select2('destroy');
    item.select2({width:'100%',placeholder,allowClear:true,ajax:{delay:250,transport:(params,success,failure)=>{
      let aborted=false;const selected=filters();if(['years','accounts'].includes(kind)&&selected.book==='0'){success({results:[],pagination:{more:false}});return {abort:()=>{}};}const query=new URLSearchParams({search:params.data.term||'',page:params.data.page||1,page_size:10,...selected});
      api(base()+kind+'/?'+query).then(data=>{if(!aborted)success({results:data.results.map(value=>({id:value.id,text:kind==='years'?value.starts_on+' → '+value.ends_on:value.code+' · '+value.name})),pagination:{more:data.page<data.pages}});}).catch(error=>{if(!aborted)failure(error);});return {abort:()=>{aborted=true;}};
    },processResults:data=>data}});
  }
  function selectValue(field,id,label){jQuery(field).empty().append(new Option('', '',false,false));if(id)jQuery(field).append(new Option(label,id,true,true));jQuery(field).trigger('change.select2');}
  function blankLine(){return {account:'',account_label:'',description:'',debit:'',credit:''};}
  function lines(){
    jQuery('#line-rows select').each(function(){if(jQuery(this).hasClass('select2-hidden-accessible'))jQuery(this).select2('destroy');});
    const size=Number(el('line-size').value),pages=Math.max(1,Math.ceil(state.lines.length/size));state.linePage=Math.min(state.linePage,pages);const start=(state.linePage-1)*size;
    el('line-rows').innerHTML=state.lines.slice(start,start+size).map((line,index)=>{const position=start+index;return `<tr><td>${position+1}</td><td style="min-width:230px"><select data-account="${position}" aria-label="Account for line ${position+1}"><option value="">Choose account</option>${line.account?`<option selected value="${esc(line.account)}">${esc(line.account_label)}</option>`:''}</select></td><td><textarea data-line="${position}" data-field="description" aria-label="Description for line ${position+1}" maxlength="1000" rows="2" style="min-width:160px;min-height:64px;resize:vertical">${esc(line.description)}</textarea></td><td><input data-line="${position}" data-field="debit" aria-label="Debit for line ${position+1}" inputmode="decimal" maxlength="19" value="${esc(line.debit)}"></td><td><input data-line="${position}" data-field="credit" aria-label="Credit for line ${position+1}" inputmode="decimal" maxlength="19" value="${esc(line.credit)}"></td><td><button class="secondary" type="button" data-remove="${position}" ${state.lines.length<=2?'disabled':''}>Remove</button></td></tr>`;}).join('');
    el('line-rows').querySelectorAll('[data-account]').forEach(select=>remote(select,'accounts',()=>({book:fields.book_id.value||'0',active:'1',posting_allowed:'1'}),'Choose posting account'));
    el('line-count').textContent=`${state.lines.length} journal lines`;pagination({page:state.linePage,pages},'line-');el('add-line').disabled=state.lines.length>=500;balance();
  }
  jQuery('#line-rows').on('change','select[data-account]',function(){const line=state.lines[Number(this.dataset.account)];line.account=this.value;line.account_label=this.selectedOptions[0]?.text||'';state.dirty=true;balance();});
  el('line-rows').oninput=event=>{const input=event.target;if(input.dataset.line!==undefined){state.lines[Number(input.dataset.line)][input.dataset.field]=input.value;state.dirty=true;balance();}};
  el('line-rows').onclick=event=>{const button=event.target.closest('[data-remove]');if(button&&state.lines.length>2){state.lines.splice(Number(button.dataset.remove),1);state.dirty=true;lines();}};
  async function list(){
    const generation=++state.generation;const query=new URLSearchParams({page:state.page,page_size:el('page-size').value,search:el('search').value,book:el('book-filter').value,date_from:el('date-from').value,date_to:el('date-to').value});
    const data=await api(root()+'?'+query);if(generation!==state.generation)return;
    state.page=data.page;state.record=null;state.dirty=false;el('register').hidden=false;el('detail').hidden=true;el('new-journal').hidden=!state.writable;
    el('rows').innerHTML=data.results.map(value=>`<tr><td><strong>${esc(value.reference)}</strong><br>${esc(value.entry_date)}</td><td>${esc(value.book_code+' · '+value.book_name)}<br>${esc(value.year_label)}</td><td>${esc(value.narration)}</td><td>${esc(totalAmount(value.debit_total))}</td><td>${value.ledger_entry_id?'Ledger #'+value.ledger_entry_id+' · Source draft':'Draft'} · R${value.version}<br>${value.line_count} lines</td><td><button class="secondary" data-open="${value.id}">Open →</button></td></tr>`).join('')||'<tr><td colspan="6">No matching journal drafts. Configure a book, financial year and posting accounts before adding one.</td></tr>';
    el('count').textContent=`${data.count} journal draft${data.count===1?'':'s'}`;pagination(data);
    el('rows').querySelectorAll('[data-open]').forEach(button=>button.onclick=()=>open(Number(button.dataset.open)).catch(error=>notice(error.message)));
  }
  function render(value){
    state.record=value;state.refreshRequired=false;el('review-journal').hidden=!value;el('journal-ledger').hidden=!value?.ledger_entry_id;if(value?.ledger_entry_id)el('journal-ledger').href='/financial-ledger/?'+new URLSearchParams({manufacturer:state.tenant.slug,book:value.book_id,entry:value.ledger_entry_id});el('review-lock').hidden=!value?.review_lock;if(value){el('review-journal').href='/accounting-reviews/?'+new URLSearchParams({manufacturer:state.tenant.slug,journal:value.id,...(value.review_lock?{review:value.review_lock.id}:{})});el('review-lock').textContent=value.ledger_entry_id?'This saved source is permanently retained by ledger entry #'+value.ledger_entry_id+(value.ledger_reversal_id?' and reversal #'+value.ledger_reversal_id:'')+'. Corrections require a separately reviewed source.':value.review_lock?'This saved draft is frozen by a '+value.review_lock.status+' review. Withdraw that review before editing the journal or its evidence.':'';} form.reset();selectValue(fields.book_id,value?.book_id,value?`${value.book_code||'Book'} · ${value.book_name||value.book_id}`:'');fields.book_id.disabled=Boolean(value);
    selectValue(fields.financial_year_id,value?.financial_year_id,value?.year_label||'Selected financial year');
    for(const key of ['entry_date','reference','narration'])fields[key].value=value?.[key]||'';
    fields.reason.value='';state.lines=value?value.lines.map(line=>({account:String(line.account_id),account_label:line.account_code+' · '+line.account_name,description:line.description,debit:line.debit,credit:line.credit})):[blankLine(),blankLine()];state.linePage=1;state.historyPage=1;state.revision=null;
    el('register').hidden=true;el('detail').hidden=false;el('print-saved').hidden=!value;if(value)el('print-saved').href=printLink(value);el('new-journal').hidden=true;el('history').hidden=!value;el('revision').hidden=true;el('evidence').hidden=!value;el('evidence-form').reset();el('withdrawal-form').reset();el('withdrawal-form').hidden=true;state.evidenceDirty=false;state.withdrawal=null;state.evidencePage=1;el('evidence-rows').replaceChildren();el('journal-title').textContent=value?`${value.reference} · Draft revision ${value.version}`:'New journal draft';lines();state.dirty=false;busy();
  }
  async function open(id){if(!discard())return;clearTimeout(timer);const generation=++state.generation;const value=await api(root()+id+'/');if(generation!==state.generation)return;notice();render(value);window.history.replaceState(null,'',location.pathname+'?'+new URLSearchParams({manufacturer:state.tenant.slug,journal:value.id}));await history();await evidenceList();}
  function printLink(value){return '/journal-print/?'+new URLSearchParams({manufacturer:state.tenant.slug,journal:value.id,version:value.version});}
  async function history(){
    if(!state.record)return;const id=state.record.id,generation=state.generation;const data=await api(root()+id+'/history/?page='+state.historyPage);if(generation!==state.generation||state.record?.id!==id)return;
    state.events=data.results;state.historyPage=data.page;pagination(data,'history-');el('history-rows').innerHTML=data.results.map((event,index)=>`<tr><td>${esc(new Date(event.created_at).toLocaleString())}<br>${esc(event.actor)}</td><td>R${event.version}<br>${esc(event.snapshot.reference)}</td><td>${event.snapshot.lines.length} lines<br>${esc(totalAmount(event.snapshot.debit_total))}</td><td>${esc(event.reason)}</td><td><button class="secondary" data-revision="${index}">View saved revision</button> <a class="secondary" href="${printLink(event.snapshot)}" target="_blank" rel="noopener">Print R${event.version}</a></td></tr>`).join('');
    el('history-rows').querySelectorAll('[data-revision]').forEach(button=>button.onclick=()=>{state.revision=state.events[Number(button.dataset.revision)].snapshot;state.revisionPage=1;revision();});
  }
  function revision(){
    const saved=state.revision;if(!saved)return;el('revision').hidden=false;el('revision-title').textContent=`Saved revision ${saved.version} · ${saved.reference}`;el('revision-details').textContent=`${saved.entry_date} · INR · Draft · ${saved.lines.length} saved lines`;el('revision-narration').textContent=saved.narration;
    el('revision-rows').innerHTML=saved.lines.slice((state.revisionPage-1)*10,state.revisionPage*10).map(line=>`<tr><td>${line.position}</td><td>${esc(line.account_code+' · '+line.account_name)}</td><td>${esc(line.description)}</td><td>${esc(totalAmount(line.debit))}</td><td>${esc(totalAmount(line.credit))}</td></tr>`).join('');el('revision-totals').textContent=`Debits ${totalAmount(saved.debit_total)} · Credits ${totalAmount(saved.credit_total)}`;pagination({page:state.revisionPage,pages:Math.max(1,Math.ceil(saved.lines.length/10))},'revision-');
  }
  async function send(){
    if(state.saving||!state.pending)return;state.saving=true;busy();
    try{
      const pending=state.pending;const saved=await api(pending.url,{method:pending.method,body:pending.body});state.pending=null;state.saving=false;
      if(pending.kind==='evidence'){state.evidenceDirty=false;el('evidence-form').reset();el('withdrawal-form').reset();el('withdrawal-form').hidden=true;state.withdrawal=null;state.evidencePage=1;try{await evidenceList();notice(saved.replayed?'This document action was already recorded; its retained details are shown.':'Document action saved. Original files and their audit details are retained.',true);}catch(error){notice('The document action was saved, but the list could not refresh. Use Refresh documents.');}return;}
      state.dirty=false;
      let current;try{current=await api(root()+saved.id+'/');}catch(error){++state.generation;render(saved);state.refreshRequired=true;notice('The draft save was confirmed, but its latest details could not be refreshed. Return to the register and reopen it before editing.');return;}
      ++state.generation;render(current);await history();await evidenceList();notice(saved.replayed?`Save already recorded as revision ${saved.version}. Showing current revision ${current.version}.`:'Balanced draft and full revision history saved. No ledger posting occurred.',true);
    }catch(error){if(!error.uncertain)state.pending=null;notice(error.message+(state.pending?' The outcome is uncertain. Keep this page open and use Retry the same save.':''));}
    finally{state.saving=false;busy();}
  }

  async function evidenceList(){
    if(!state.record)return;const id=state.record.id,generation=state.generation;
    const data=await api(root()+id+'/evidence/?'+new URLSearchParams({page:state.evidencePage,state:el('evidence-state').value}));
    if(generation!==state.generation||state.record?.id!==id)return;
    state.evidencePage=data.page;state.evidenceRows=data.results;pagination(data,'evidence-');el('evidence-count').textContent=`${data.count} retained document${data.count===1?'':'s'}`;
    el('evidence-rows').innerHTML=data.results.map((document,index)=>`<tr><td><strong>${esc(document.reference)}</strong><br>Revision ${esc(document.revision)}</td><td>${esc(document.title)}<br>${esc(document.original_name)}<br>${esc(document.content_type)} · ${(document.size/1024).toFixed(1)} KB<details><summary>SHA-256 integrity</summary><code style="overflow-wrap:anywhere">${esc(document.sha256)}</code></details></td><td>${esc(document.uploaded_by)}<br>Journal R${document.journal_version}<br>${esc(new Date(document.created_at).toLocaleString())}</td><td>${document.withdrawn?'Withdrawn':'Active'}<br>Upload: ${esc(document.reason)}${document.withdrawal?`<br>Withdrawal: ${esc(document.withdrawal.reason)}<br>${esc(document.withdrawal.actor)} · Journal R${document.withdrawal.journal_version}<br>${esc(new Date(document.withdrawal.created_at).toLocaleString())}`:''}</td><td><a class="secondary" href="${root()+id+'/evidence/'+document.id+'/download/'}">Download retained file</a>${document.withdrawn||state.record?.review_lock?'':`<button class="secondary" type="button" data-withdraw="${index}">Withdraw document</button>`}</td></tr>`).join('')||'<tr><td colspan="5">No documents match this state. Attach supporting evidence above when available.</td></tr>';
    el('evidence-rows').querySelectorAll('[data-withdraw]').forEach(button=>button.onclick=()=>{
      if(state.saving||state.pending)return;if(state.dirty){notice('Save or discard journal edits before changing supporting documents.');return;}
      if(state.evidenceDirty&&!confirm('Discard unsaved supporting-document details?'))return;
      el('evidence-form').reset();el('withdrawal-form').reset();state.evidenceDirty=false;state.withdrawal=state.evidenceRows[Number(button.dataset.withdraw)];
      el('withdrawal-document').textContent=state.withdrawal.reference+' · '+state.withdrawal.revision+' · '+state.withdrawal.title;el('withdrawal-form').hidden=false;busy();
    });
  }
  el('evidence-form').oninput=()=>state.evidenceDirty=true;el('withdrawal-form').oninput=()=>state.evidenceDirty=true;
  function canChangeEvidence(){
    if(state.saving||state.pending)return false;
    if(state.dirty){notice('Save or discard journal edits before changing supporting documents.');return false;}
    if(!window.crypto?.randomUUID){notice('Use a current browser over HTTPS or localhost for safe document-action identifiers.');return false;}
    return Boolean(state.record);
  }
  el('evidence-form').onsubmit=event=>{
    event.preventDefault();if(!canChangeEvidence())return;const values=new FormData(el('evidence-form')),file=values.get('file');
    if(!file||!file.size||file.size>10485760){notice('Choose one PDF, PNG or JPEG file up to 10 MB.');return;}
    values.set('journal_version',state.record.version);values.set('client_request_id',crypto.randomUUID());
    state.pending={kind:'evidence',url:root()+state.record.id+'/evidence/',method:'POST',body:values};notice();send();
  };
  el('withdrawal-form').onsubmit=event=>{
    event.preventDefault();if(!canChangeEvidence()||!state.withdrawal)return;
    const values={journal_version:state.record.version,reason:el('withdrawal-form').elements.reason.value,client_request_id:crypto.randomUUID()};
    state.pending={kind:'evidence',url:root()+state.record.id+'/evidence/'+state.withdrawal.id+'/withdraw/',method:'POST',body:JSON.stringify(values)};notice();send();
  };
  el('cancel-withdrawal').onclick=()=>{el('withdrawal-form').reset();el('withdrawal-form').hidden=true;state.withdrawal=null;state.evidenceDirty=false;busy();};
  el('evidence-refresh').onclick=()=>{if(!state.saving&&!state.pending)evidenceList().catch(error=>notice(error.message));};
  jQuery('#evidence-state').on('change',()=>{state.evidencePage=1;evidenceList().catch(error=>notice(error.message));});
  for(const direction of ['previous','next'])el('evidence-'+direction).onclick=()=>{if(state.saving||state.pending)return;state.evidencePage+=direction==='next'?1:-1;evidenceList().catch(error=>notice(error.message));};

  jQuery('select').select2({width:'100%'});remote(el('book-filter'),'books',()=>({}),'All books');remote(fields.book_id,'books',()=>({active:'1'}),'Choose an active book');remote(fields.financial_year_id,'years',()=>({book:fields.book_id.value||'0',active:'1',closed:'0'}),'Choose an open year');
  jQuery(fields.book_id).on('change',()=>{if(state.saving||state.pending)return;selectValue(fields.financial_year_id,null,'');state.lines=[blankLine(),blankLine()];state.linePage=1;state.dirty=true;lines();});
  jQuery(fields.financial_year_id).on('change',()=>state.dirty=true);form.oninput=()=>state.dirty=true;
  form.onsubmit=event=>{
    event.preventDefault();if(state.saving||state.pending||!balance())return;
    if(state.evidenceDirty&&!confirm('Discard unsaved supporting-document details and save this journal revision?'))return;
    if(!fields.book_id.value||!fields.financial_year_id.value){notice('Choose a book and an open financial year.');return;}
    if(!window.crypto?.randomUUID){notice('This browser cannot create safe save identifiers. Use a current browser over HTTPS or localhost.');return;}
    const values={book_id:fields.book_id.value,financial_year_id:fields.financial_year_id.value,entry_date:fields.entry_date.value,reference:fields.reference.value,narration:fields.narration.value,reason:fields.reason.value,client_request_id:crypto.randomUUID(),lines:state.lines.map(line=>({account:line.account,description:line.description,debit:line.debit||'0',credit:line.credit||'0'}))};if(state.record)values.version=state.record.version;
    state.pending={url:root()+(state.record?state.record.id+'/':''),method:state.record?'PATCH':'POST',body:JSON.stringify(values)};notice();send();
  };
  el('retry-save').onclick=send;el('add-line').onclick=()=>{if(state.lines.length<500){state.lines.push(blankLine());state.linePage=Math.ceil(state.lines.length/Number(el('line-size').value));state.dirty=true;lines();}};
  jQuery('#line-size').on('change',()=>{state.linePage=1;lines();});
  for(const direction of ['previous','next']){
    const delta=direction==='next'?1:-1;el(direction).onclick=()=>{state.page+=delta;list().catch(error=>notice(error.message));};
    el('line-'+direction).onclick=()=>{state.linePage+=delta;lines();};el('history-'+direction).onclick=()=>{state.historyPage+=delta;history().catch(error=>notice(error.message));};el('revision-'+direction).onclick=()=>{state.revisionPage+=delta;revision();};
  }
  for(const id of ['back','register-link'])el(id).onclick=()=>{if(discard()){notice();list().catch(error=>notice(error.message));}};
  el('new-journal').onclick=()=>{if(discard()){clearTimeout(timer);++state.generation;notice();render(null);}};
  jQuery('#page-size,#book-filter').on('change',()=>{state.page=1;list().catch(error=>notice(error.message));});
  for(const id of ['date-from','date-to'])el(id).onchange=()=>{state.page=1;list().catch(error=>notice(error.message));};
  let timer;el('search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{state.page=1;list().catch(error=>notice(error.message));},250);};
  el('logout').onclick=async()=>{if(!discard())return;try{await api('/api/User/logout',{method:'POST',body:'{}'});state.dirty=false;location.assign(`/m/${state.tenant.slug}/login/`);}catch(error){notice(error.message);}};
  window.addEventListener('beforeunload',event=>{if(state.dirty||state.evidenceDirty||state.pending){event.preventDefault();event.returnValue='';}});
  (async()=>{try{
    const context=await api('/api/workspace/context/'),preferred=new URLSearchParams(location.search).get('manufacturer');const member=context.memberships.find(value=>value.manufacturer.slug===preferred)||context.memberships[0];
    if(context.platform_admin||!member){applyManufacturerBrand(null);notice('Journal access requires a manufacturer-admin account.');return;}
    state.writable=member.permissions?.journals?.manage!==false;state.tenant=member.manufacturer;applyManufacturerBrand(state.tenant);el('company-name').textContent=state.tenant.name;el('role-name').textContent=member.custom_role?.name||(member.role==='admin'?'Manufacturer Admin':'Employee');el('account').textContent=context.name;el('overview').href='/?manufacturer='+encodeURIComponent(state.tenant.slug);
    if(member.role!=='admin'){notice('Employee accounting roles await confirmation. Ask your manufacturer administrator.');return;}await list();const selected=new URLSearchParams(location.search).get('journal');if(selected)await open(selected);
  }catch(error){if(!state.tenant)applyManufacturerBrand(null);notice(error.message);}})();
})();
