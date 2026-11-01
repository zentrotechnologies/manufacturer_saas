'use strict';
(()=>{
const el=id=>document.getElementById(id),esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state={tenant:null,kind:'entries',applied:null,dirty:false,loading:false,generation:0,detail:null,detailPage:1,detailGeneration:0};
const titles={entries:'Ledger entries',statement:'Account statement','trial-balance':'Trial balance'};
const base=()=>`/api/Accounting/${encodeURIComponent(state.tenant.slug)}/`;
function notice(text=''){el('message').textContent=text;el('message').hidden=!text;}
function flatten(value){return typeof value==='string'?value:Array.isArray(value)?value.map(flatten).join('\n'):Object.entries(value||{}).map(([k,v])=>k.replaceAll('_',' ')+': '+flatten(v)).join('\n');}
async function api(url,options={}){
 const csrf=document.cookie.split('; ').find(v=>v.startsWith('csrftoken='))?.split('=')[1]||'';
 const response=await fetch(url,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json','X-CSRFToken':csrf}});
 const body=await response.json().catch(()=>null);
 if(response.status===401){el('sign-in-again').href=manufacturerSignInURL(state.tenant?.slug);el('sign-in-again').hidden=false;}
 if(!response.ok)throw Error(body?flatten(body.errors||body):'The report could not be loaded. Try again.');
 if(!body||!Object.hasOwn(body,'data'))throw Error('The report response was incomplete. Apply the filters again.');
 return body.data;
}
function money(value,balance=false){
 const text=String(value),negative=text.startsWith('-'),[whole,fraction='00']=(negative?text.slice(1):text).split('.');
 const digits=BigInt(whole).toString(),last=digits.slice(-3),prefix=digits.slice(0,-3);
 const amount='₹ '+(prefix?prefix.replace(/\B(?=(\d{2})+(?!\d))/g,',')+',':'')+last+'.'+fraction.padEnd(2,'0');
 return amount+(balance&&BigInt(digits+fraction.padEnd(2,'0'))!==0n?(negative?' Cr':' Dr'):(negative?' Cr':''));
}
function url(values={}){return '/financial-ledger/?'+new URLSearchParams({manufacturer:state.tenant.slug,...values});}
function keepURL(){history.replaceState(null,'',url({kind:state.kind,...(!state.dirty&&state.applied?state.applied:values()),...(state.detail?{entry:state.detail.id}:{} )}));}
function pager(prefix,data){const blocked=!prefix&&(state.loading||state.dirty);el(prefix+'previous').disabled=blocked||data.page<=1;el(prefix+'next').disabled=blocked||data.page>=data.pages;el(prefix+'page').textContent=`Page ${data.page} of ${data.pages} · ${data.count} records`;}
function dirty(){state.dirty=true;el('filter-state').textContent='Filters changed. Apply them to update the report.';el('previous').disabled=el('next').disabled=true;}
function remote(id,kind,filters,placeholder){jQuery('#'+id).select2({width:'100%',placeholder,allowClear:true,ajax:{delay:250,
 transport:(params,success,failure)=>{let stopped=false;if(kind==='accounts'&&!el('book').value){success({results:[],pagination:{more:false}});return {abort(){}};}
 const query=new URLSearchParams({search:params.data.term||'',page:params.data.page||1,page_size:10,...filters()});
 api(base()+kind+'/?'+query).then(data=>{if(!stopped)success({results:data.results.map(row=>({id:row.id,text:row.code+' · '+row.name+(row.active?'':' (inactive)')})),pagination:{more:data.page<data.pages}});}).catch(error=>{if(!stopped){failure(error);notice(error.message);}});
 return {abort(){stopped=true;}};},processResults:data=>data}});}
function choose(id,value,label){jQuery('#'+id).empty().append(new Option('', '',false,false));if(value)jQuery('#'+id).append(new Option(label,value,true,true));jQuery('#'+id).trigger('change.select2');}
function mode(kind){state.kind=kind;el('account-label').hidden=kind!=='statement';el('account-filter').required=kind==='statement';el('account-filter').disabled=kind!=='statement';el('zero-label').hidden=kind!=='trial-balance';el('search-label').hidden=kind==='statement';el('search-label').firstChild.textContent=kind==='trial-balance'?'Search account code or current name':'Search reference or narration';document.querySelectorAll('[data-kind]').forEach(button=>button.classList.toggle('active',button.dataset.kind===kind));el('report-result').hidden=true;dirty();}
function values(){const selected={book:el('book').value,date_from:el('date-from').value,date_to:el('date-to').value,page:1,page_size:el('page-size').value};if(state.kind==='statement')selected.account=el('account-filter').value;else selected.search=el('search').value;if(state.kind==='trial-balance')selected.include_zero=el('include-zero').value;return selected;}
function cards(totals){
 let items;if(state.kind==='entries')items=[['Period ledger entries',totals.entries],['Period debits',money(totals.debit)],['Period credits',money(totals.credit)]];
 else if(state.kind==='statement')items=[['Opening from retained earlier entries',money(totals.opening,true)],['Period debits',money(totals.debit)],['Period credits',money(totals.credit)],['Closing from retained ledger',money(totals.closing,true)]];
 else items=[['Opening debit / credit',['Debit: '+money(totals.opening_debit),'Credit: '+money(totals.opening_credit)]],['Period debit / credit',['Debit: '+money(totals.debit),'Credit: '+money(totals.credit)]],['Closing debit / credit',['Debit: '+money(totals.closing_debit),'Credit: '+money(totals.closing_credit)]],['All-account equality',totals.balanced?'Balanced exactly':'Difference needs investigation']];
 el('totals').innerHTML=items.map(([label,value])=>`<article class="stat"><p>${esc(label)}</p><strong>${Array.isArray(value)?value.map(item=>'<span>'+esc(item)+'</span>').join(''):esc(value)}</strong></article>`).join('');
}
function links(row){return row.reverses_id?`Reverses entry #${row.reverses_id}`:row.reversal_id?`Linked reversal #${row.reversal_id} · ${row.reversal_date}`:'Original';}
function rows(data){
 let headings,render;
 if(state.kind==='entries'){headings=['Date / reference','Kind / retained links','Narration','Debit (INR)','Credit (INR)','Action'];render=row=>`<td>${esc(row.entry_date)}<small>${esc(row.reference)}</small></td><td>${esc(row.kind)}<small>${esc(links(row))}</small></td><td>${esc(row.narration)}</td><td>${esc(money(row.debit_total))}</td><td>${esc(money(row.credit_total))}</td><td><button class="secondary" data-entry="${row.id}">Open entry →</button></td>`;}
 else if(state.kind==='statement'){headings=['Date / entry','Retained account / description','Debit (INR)','Credit (INR)','Running balance','Action'];render=row=>`<td>${esc(row.entry_date)}<small>${esc(row.reference)} · Line ${row.position}</small><small>${esc(links(row))}</small></td><td>${esc(row.account_code+' · '+row.account_name)}<small>${esc(row.description||row.narration)}</small></td><td>${esc(money(row.debit))}</td><td>${esc(money(row.credit))}</td><td>${esc(money(row.running_balance,true))}</td><td><button class="secondary" data-entry="${row.entry_id}">Open entry →</button></td>`;}
 else{headings=['Account / current state','Opening balance','Period debits','Period credits','Closing balance','Action'];render=row=>`<td>${esc(row.code+' · '+row.name)}<small>${esc(row.account_type)} · ${row.active?'Active':'Inactive'} · ${row.posting_allowed?'Posting account':'Posting disabled / grouping'}</small></td><td>${esc(money(row.opening,true))}</td><td>${esc(money(row.debit))}</td><td>${esc(money(row.credit))}</td><td>${esc(money(row.closing,true))}</td><td><button class="secondary" data-statement="${row.id}">Account statement →</button></td>`;}
 el('report-head').innerHTML='<tr>'+headings.map(label=>`<th>${label}</th>`).join('')+'</tr>';
 el('report-rows').innerHTML=data.results.length?data.results.map(row=>'<tr>'+render(row)+'</tr>').join(''):`<tr><td colspan="${headings.length}">No retained ledger records match this selection. Draft journals and approvals do not create financial balances. Manual posting requires configured authority.</td></tr>`;
 el('report-rows').querySelectorAll('[data-entry]').forEach(button=>button.onclick=()=>guarded(()=>detail(button.dataset.entry,1)));
 el('report-rows').querySelectorAll('[data-statement]').forEach(button=>button.onclick=()=>guarded(async()=>{const row=data.results.find(row=>row.id===Number(button.dataset.statement));choose('account-filter',row.id,row.code+' · '+row.name);mode('statement');await apply();}));
}
async function load(selected){
 const generation=++state.generation,kind=state.kind;state.loading=true;el('filter-fields').disabled=true;el('filter-fields').inert=true;jQuery('select.select2-hidden-accessible').select2('close');el('report-result').hidden=true;el('filter-state').textContent='Loading report…';notice();
 try{const data=await api(base()+'ledger/'+kind+'/?'+new URLSearchParams(selected));if(generation!==state.generation)return;state.applied={...selected,page:data.page};state.dirty=false;state.loading=false;el('report-title').textContent=titles[kind];el('report-scope').textContent=`${data.scope.book.code} · ${data.scope.book.name} · ${data.scope.date_from} through ${data.scope.date_to}`+(data.scope.account?' · '+data.scope.account.code+' · '+data.scope.account.name:'');cards(data.totals);rows(data);pager('',data);el('report-note').textContent=kind==='statement'?'Opening and closing are based solely on retained ledger entries, across financial years. Dr is debit and Cr is credit. All period lines contribute to running balances, including lines on earlier pages.':kind==='trial-balance'?'Totals cover all accounts in this book and period. Search and zero-balance choices limit visible rows only. Current chart names/status are shown; account statements retain original line labels.':'Period totals include all entries in this book and date range. Search limits visible rows only. Originals and reversals remain separately visible on their own dates; linked reversals may fall outside this period.';el('report-result').hidden=false;el('filter-state').textContent='Report loaded. INR amounts are exact.';keepURL();}
 finally{if(generation===state.generation){state.loading=false;el('filter-fields').disabled=false;el('filter-fields').inert=false;}}
}
async function apply(){if(!el('book').value){notice('Choose an accounting book first.');return;}if(state.kind==='statement'&&!el('account-filter').value){notice('Choose an account from this book first.');return;}if(!el('report-form').reportValidity())return;if(el('date-from').value>el('date-to').value){notice('Through date must be on or after the from date.');return;}await load(values());}
async function detail(id,number){
 if(!/^[1-9][0-9]{0,18}$/.test(String(id)))throw Error('Choose a valid saved ledger entry.');
 const generation=++state.detailGeneration;const data=await api(base()+`ledger/entries/${id}/?page=${number}&page_size=${el('detail-size').value}`);if(generation!==state.detailGeneration)return;
 const row=data.entry;state.detail=row;state.detailPage=data.lines.page;el('entry-detail').hidden=false;el('entry-title').textContent=`${row.reference} · ${row.kind==='reversal'?'Reversal':'Original ledger entry'} #${row.id}`;el('entry-description').textContent=row.narration;el('entry-meta').textContent=`${row.book_code} · ${row.entry_date} · Recorded by ${row.actor} at ${new Date(row.created_at).toLocaleString()} · Review #${row.source_review_id} R${row.source_review_version}`;el('entry-reason').textContent='Recorded reason: '+row.reason;el('entry-totals').textContent=`Debit ${money(row.debit_total)} · Credit ${money(row.credit_total)} · Immutable retained facts`;
 const context={manufacturer:state.tenant.slug};const anchors=[['Open source review','/accounting-reviews/?'+new URLSearchParams({...context,review:row.source_review_id})],['Print saved source journal','/journal-print/?'+new URLSearchParams({...context,journal:row.source_journal.id,version:row.source_journal.version})]];
 el('entry-links').innerHTML=anchors.map(([label,href])=>`<a class="secondary" href="${esc(href)}">${label}</a>`).join('');
 if(!row.reverses_id&&!row.reversal_id){const link=document.createElement('a');link.className='secondary';link.textContent='Prepare exact reversal';link.href='/manual-posting/?'+new URLSearchParams({...context,mode:'reverse',book:row.book_id,entry:row.id});el('entry-links').append(link);}for(const [label,key] of [['Open original entry','reverses_id'],['Open linked reversal','reversal_id']])if(row[key]){const button=document.createElement('button');button.className='secondary';button.textContent=label+' #'+row[key];button.onclick=()=>guarded(()=>detail(row[key],1));el('entry-links').append(button);}
 el('detail-rows').innerHTML=data.lines.results.map(line=>`<tr><td>${line.position}</td><td>${esc(line.account_code+' · '+line.account_name)}<small>${esc(line.account_type)}</small></td><td>${esc(line.description)}</td><td>${esc(money(line.debit))}</td><td>${esc(money(line.credit))}</td></tr>`).join('');pager('detail-',data.lines);keepURL();el('entry-title').scrollIntoView({block:'nearest'});
}
async function guarded(action){try{await action();}catch(error){notice(error.message);el('filter-state').textContent='Report not confirmed. Check the message and retry.';}}
el('report-form').onsubmit=event=>{event.preventDefault();guarded(apply);};
document.querySelectorAll('[data-kind]').forEach(button=>button.onclick=()=>{if(state.loading)return;mode(button.dataset.kind);keepURL();});
el('register-tab').onclick=()=>{++state.detailGeneration;el('entry-detail').hidden=true;state.detail=null;keepURL();};el('close-entry').onclick=el('register-tab').onclick;
for(const [id,delta] of [['previous',-1],['next',1]])el(id).onclick=()=>{if(state.loading||state.dirty||!state.applied)return;guarded(()=>load({...state.applied,page:Number(state.applied.page)+delta}));};
for(const [id,delta] of [['detail-previous',-1],['detail-next',1]])el(id).onclick=()=>state.detail&&guarded(()=>detail(state.detail.id,state.detailPage+delta));
jQuery('#detail-size').on('change',()=>state.detail&&guarded(()=>detail(state.detail.id,1)));
el('report-form').addEventListener('input',dirty);jQuery('#account-filter,#include-zero,#page-size').on('change',dirty);
jQuery('#book').on('change',()=>{choose('account-filter',null,'');state.applied=null;el('report-result').hidden=true;dirty();});
el('logout').onclick=()=>guarded(async()=>{await api('/api/User/logout',{method:'POST',body:'{}'});location.assign(`/m/${state.tenant.slug}/login/`);});
guarded(async()=>{
 const params=new URLSearchParams(location.search),context=await api('/api/workspace/context/'),member=context.memberships.find(row=>row.manufacturer.slug===params.get('manufacturer'))||context.memberships[0];
 if(context.platform_admin||!member){applyManufacturerBrand(null);notice('Financial ledger access requires a manufacturer administrator.');return;}
 state.tenant=member.manufacturer;applyManufacturerBrand(state.tenant);el('company-name').textContent=state.tenant.name;el('role-name').textContent=member.custom_role?.name||(member.role==='admin'?'Manufacturer Admin':'Employee');el('account').textContent=context.name;el('overview').href='/?'+new URLSearchParams({manufacturer:state.tenant.slug});
 if(member.role!=='admin'){notice('Employee accounting roles are not enabled. Ask your manufacturer administrator.');return;}
 for(const id of ['include-zero','page-size','detail-size'])jQuery('#'+id).select2({width:'100%'});
 remote('book','books',()=>({}),'Choose an accounting book');remote('account-filter','accounts',()=>({book:el('book').value}),'Search accounts, including inactive history');
 const today=new Date(),local=day=>`${day.getFullYear()}-${String(day.getMonth()+1).padStart(2,'0')}-${String(day.getDate()).padStart(2,'0')}`;
 el('date-from').value=params.get('date_from')||`${today.getMonth()<3?today.getFullYear()-1:today.getFullYear()}-04-01`;el('date-to').value=params.get('date_to')||local(today);
 el('search').value=params.get('search')||'';jQuery('#page-size').val(['10','25','50'].includes(params.get('page_size'))?params.get('page_size'):'10').trigger('change.select2');jQuery('#include-zero').val(params.get('include_zero')==='1'?'1':'0').trigger('change.select2');
 mode(Object.hasOwn(titles,params.get('kind'))?params.get('kind'):'entries');el('report-controls').hidden=false;
 if(params.get('book')){const book=await api(base()+`books/${encodeURIComponent(params.get('book'))}/`);choose('book',book.id,book.code+' · '+book.name);}
 if(params.get('account')&&el('book').value){const account=await api(base()+`accounts/${encodeURIComponent(params.get('account'))}/`);if(String(account.book_id)!==el('book').value)throw Error('Choose an account from the selected book.');choose('account-filter',account.id,account.code+' · '+account.name);}
 if(el('book').value&&(state.kind!=='statement'||el('account-filter').value))await load({...values(),page:/^[1-9][0-9]{0,8}$/.test(params.get('page')||'')?params.get('page'):1});
 if(params.get('entry'))await detail(params.get('entry'),1);
});
})();
