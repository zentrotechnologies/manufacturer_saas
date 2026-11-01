'use strict';
window.addEventListener('DOMContentLoaded',async()=>{
  const el=id=>document.getElementById(id),query=new URLSearchParams(location.search);
  const tenant=query.get('manufacturer'),journal=query.get('journal'),version=query.get('version');
  const state={page:1,lines:[],ready:false};
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function error(message){el('message').textContent=message;el('message').hidden=false;el('selection').textContent='Saved revision unavailable';el('print').disabled=true;}
  function money(value){
    if(!/^[0-9]{1,20}\.[0-9]{2}$/.test(String(value)))throw Error('A saved amount is malformed. Reopen this revision from its journal.');
    const [whole,fraction]=value.split('.'),digits=BigInt(whole).toString(),last=digits.slice(-3),prefix=digits.slice(0,-3);
    return `₹ ${prefix?prefix.replace(/\B(?=(\d{2})+(?!\d))/g,',')+',':''}${last}.${fraction}`;
  }
  function paginate(){
    const size=Number(el('page-size').value),pages=Math.max(1,Math.ceil(state.lines.length/size));state.page=Math.max(1,Math.min(state.page,pages));
    el('lines').querySelectorAll('tr').forEach((row,index)=>row.classList.toggle('off-page',Math.floor(index/size)!==state.page-1));
    el('page').textContent=`Page ${state.page} of ${pages}`;el('count').textContent=`${state.lines.length} saved lines; all included when printing`;
    el('previous').disabled=state.page<=1;el('next').disabled=state.page>=pages;
  }
  jQuery('select').select2({width:'100px',minimumResultsForSearch:Infinity});
  jQuery('#page-size').on('change',()=>{state.page=1;paginate();});
  el('previous').onclick=()=>{state.page--;paginate();};el('next').onclick=()=>{state.page++;paginate();};
  el('print').onclick=()=>{if(state.ready)window.print();};
  try{
    if(!tenant||!/^[a-zA-Z0-9_-]{1,50}$/.test(tenant)||!journal||!/^[1-9][0-9]{0,18}$/.test(journal)||BigInt(journal)>9223372036854775807n||version===null||!/^[0-9]{1,10}$/.test(version)||BigInt(version)>2147483647n)throw Error('Choose a saved journal revision from its revision history.');
    el('back').href='/journals/?manufacturer='+encodeURIComponent(tenant);
    el('sign-in').href=manufacturerSignInURL(tenant);
    const response=await fetch(`/api/Accounting/${encodeURIComponent(tenant)}/journals/${journal}/revisions/${version}/`,{credentials:'same-origin'});
    const body=await response.json().catch(()=>null);
    if(response.status===401){el('sign-in').hidden=false;throw Error('Your sign-in expired. Sign in again and reopen this saved revision.');}
    if(!response.ok)throw Error(response.status===403?'Manufacturer-admin access is required for saved journal drafts.':response.status===404?'The saved revision was not found in your manufacturer workspace.':'The saved revision could not be loaded. Reopen it from the journal history.');
    const data=body?.data,draft=data?.snapshot;
    if(!draft||draft.status!=='draft'||!Array.isArray(draft.lines)||draft.lines.length<2||draft.debit_total!==draft.credit_total)throw Error('The saved draft cannot be printed. Its revision or balancing evidence is incomplete.');
    const company=data.manufacturer;
    document.documentElement.style.setProperty('--brand',company.primary_color||'#164b75');
    document.title=`${company.name} · ${draft.reference} · Draft R${draft.version}`;
    el('manufacturer').textContent=company.legal_name||company.name;
    el('company-details').textContent=[company.address,[company.contact_email,company.contact_phone].filter(Boolean).join(' · '),company.gstin?'GSTIN: '+company.gstin:''].filter(Boolean).join('\n');
    el('reference').textContent=draft.reference;el('revision').textContent=`Saved revision ${draft.version} · Journal #${journal}`;
    el('selection').textContent=`${draft.reference} · Saved R${draft.version}${data.current_version!==draft.version?' · A newer saved revision exists':''}`;
    if(data.current_version!==draft.version)el('revision-notice').textContent=`Internal review copy of saved revision R${draft.version}. A newer saved revision R${data.current_version} exists. This draft has no ledger posting.`;
    el('entry-date').textContent=draft.entry_date;el('book').textContent=`${data.book.code} · ${data.book.name} · ${draft.currency}`;
    el('year').textContent=`${data.financial_year.starts_on} → ${data.financial_year.ends_on}`;
    el('actor').textContent=`${data.recorded_by} (User #${data.actor_id})`;
    el('recorded-at').textContent=new Intl.DateTimeFormat('en-IN',{dateStyle:'medium',timeStyle:'long',timeZone:'Asia/Kolkata'}).format(new Date(data.recorded_at));
    el('narration').textContent=draft.narration;el('reason').textContent=data.reason;
    state.lines=draft.lines;
    el('lines').innerHTML=draft.lines.map(line=>`<tr><td>${line.position}</td><td>${esc(line.account_code)}<br>${esc(line.account_name)}</td><td>${esc(line.description)}</td><td class="amount">${esc(money(line.debit))}</td><td class="amount">${esc(money(line.credit))}</td></tr>`).join('');
    el('debit-total').textContent=money(draft.debit_total);el('credit-total').textContent=money(draft.credit_total);el('balanced').textContent=`Balanced exactly in INR · ${draft.lines.length} saved lines`;
    paginate();el('sheet').hidden=false;
    if(company.logo_url){
      const logo=el('logo');logo.alt=`${company.name} logo`;logo.hidden=false;
      await new Promise((resolve,reject)=>{logo.onload=resolve;logo.onerror=()=>reject(Error('The company logo could not be loaded. Reopen this preview before printing.'));logo.src=company.logo_url;});
    }
    state.ready=true;el('print').disabled=false;
  }catch(failure){error(failure.message);}
});
