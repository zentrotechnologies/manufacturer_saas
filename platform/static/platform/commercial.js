'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const title=value=>String(value||'').replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());
  // Sidebar sections select an existing register filter; document deep links stay intact.
  const section=new URLSearchParams(location.search).get('section');
  if(['enquiry','quotation','sales_order'].includes(section))el('kind').value=section;
  const state={member:null,company:null,doc:null,lines:[],linePage:1,page:1,pages:1,rows:[],dirty:false,action:null,load:0};
  const csrf=()=>document.cookie.split('; ').find(c=>c.startsWith('csrftoken='))?.split('=')[1]||'';
  const lineKeys=['description','specifications','hsn_code','unit','quantity','unit_price','discount_percent','tax_percent'];
  const date=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
  const freshLine=()=>({description:'',specifications:'',hsn_code:'',unit:'NOS',quantity:'1.000',unit_price:'0.00',discount_percent:'0.00',tax_percent:'0.00'});
  function errors(value){if(Array.isArray(value))return value.map((v,i)=>typeof v==='object'&&v!==null?(Object.keys(v).length?`Item ${i+1}: ${errors(v)}`:''):String(v)).filter(Boolean).join('\n');return typeof value==='object'&&value!==null?Object.entries(value).map(([k,v])=>`${k==='detail'?'':title(k)+': '}${errors(v)}`).join('\n'):String(value);}
  function message(text=''){el('message').textContent=text;el('message').hidden=!text;}
  async function api(path,options={}){
    const response=await fetch(path,{credentials:'same-origin',...options,headers:{...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),'X-CSRFToken':csrf(),...options.headers}});
    const payload=await response.json().catch(()=>({errors:{detail:'Unable to complete this request. Refresh and try again.'}}));
    if(!response.ok){if(response.status===401)location.assign(manufacturerSignInURL((state.platform || state.context?.platform_admin || state.ctx?.platform_admin) ? null : (state.tenant?.slug || state.company?.slug)));const error=new Error(errors(payload.errors||payload));error.fields=payload.errors||payload;throw error;}
    return payload.data;
  }
  const base=()=>`/api/Commercial/${state.company.slug}/documents/`;
  const money=value=>new Intl.NumberFormat('en-IN',{style:'currency',currency:state.doc?.currency||'INR',maximumFractionDigits:2}).format(Number(value||0));
  function enhance(root=document){jQuery(root).find('select').each(function(){if(this.closest('fieldset[disabled]'))this.disabled=true;if(!jQuery(this).hasClass('select2-hidden-accessible'))jQuery(this).select2({width:'100%',dropdownParent:jQuery(this.closest('dialog')||document.body)});});}
  function writable(){return state.member?.permissions?.commercial?.manage===true;}
  function masterLookup(select,kind,onChange){
    jQuery(select).select2({width:'100%',placeholder:'Search by code or name',allowClear:true,
      ajax:{delay:250,transport:(params,success,failure)=>{
        let cancelled=false;
        const query=new URLSearchParams({active:'true',page_size:10,page:params.data.page||1,search:params.data.term||'',...(kind==='parties'?{category:'customer'}:{})});
        api(`/api/Masters/${encodeURIComponent(state.company.slug)}/${kind}/?${query}`).then(data=>{if(!cancelled&&select.isConnected)success(data);}).catch(error=>{if(!cancelled&&select.isConnected){failure(error);showError(error);}});
        return {abort:()=>{cancelled=true;}};
      },processResults:(data)=>({results:data.results.map(row=>({id:row.id,text:`${row.code} · ${row.name}`})),pagination:{more:data.page<data.pages}})}});
    jQuery(select).on('change',onChange);
  }
  function setupCustomerMaster(){
    const select=el('customer-master'),button=el('copy-customer'),doc=state.doc;
    masterLookup(select,'parties',()=>{button.disabled=!select.value;});
    button.onclick=async()=>{
      const id=select.value;if(!id||!editable())return;
      button.disabled=true;
      try{
        const result=await api(`/api/Commercial/${encodeURIComponent(state.company.slug)}/master-defaults/customer/${encodeURIComponent(id)}/`);
        if(state.doc!==doc||!select.isConnected||select.value!==id||!editable())return;
        for(const [key,value] of Object.entries(result.defaults))el('doc-'+key).value=value;
        state.dirty=true;
        el('customer-copy-status').textContent=`Copied ${result.code}, master revision ${result.version}. Review all customer details and save the draft. Later master edits will not change this document.`;
      }catch(error){if(select.isConnected)showError(error);}
      finally{if(select.isConnected)button.disabled=!select.value;}
    };
  }
  function setupItemMasters(){
    el('line-rows').querySelectorAll('[data-master-index]').forEach(select=>{
      const index=Number(select.dataset.masterIndex),line=state.lines[index],doc=state.doc;
      const button=el('line-rows').querySelector(`[data-copy-master="${index}"]`);
      masterLookup(select,'items',()=>{button.disabled=!select.value;});
      button.onclick=async()=>{
        const id=select.value;if(!id||!editable())return;
        button.disabled=true;
        try{
          const result=await api(`/api/Commercial/${encodeURIComponent(state.company.slug)}/master-defaults/item/${encodeURIComponent(id)}/`);
          if(state.doc!==doc||state.lines[index]!==line||!select.isConnected||select.value!==id||!editable())return;
          Object.assign(line,result.defaults);
          line._masterCopy=`Copied ${result.code}, master revision ${result.version}. Review unit, specifications and tax before saving. Quantity, price and discount were retained.`;
          state.dirty=true;renderLines();
        }catch(error){if(select.isConnected)showError(error);}
        finally{if(select.isConnected)button.disabled=!select.value;}
      };
    });
  }
  function editable(){return writable()&&state.doc?.status==='draft';}
  async function discard(){return !state.dirty||(await Swal.fire({title:'Discard unsaved changes?',text:'Changes since your last save will be lost.',icon:'warning',showCancelButton:true,confirmButtonText:'Discard changes',confirmButtonColor:'var(--teal)'})).isConfirmed;}
  async function list(){if(!await discard())return;state.dirty=false;state.doc=null;el('editor').hidden=true;el('list-panel').hidden=false;loadList();}
  async function loadList(){
    const generation=++state.load;message();el('document-rows').innerHTML='<tr><td colspan="6">Loading documents…</td></tr>';
    el('previous').disabled=true;el('next').disabled=true;
    try{const query=new URLSearchParams({page:state.page,page_size:el('page-size').value,kind:el('kind').value,status:el('status').value,search:el('search').value});
      const data=await api(base()+'?'+query);if(generation!==state.load)return;
      state.rows=data.results;state.page=data.page;state.pages=data.pages;
      el('document-rows').innerHTML=data.results.map((d,i)=>`<tr><td><strong>${esc(d.reference)}</strong><small>${title(d.kind)} · Revision ${d.revision_number}</small></td><td><strong>${esc(d.customer_name)}</strong><small>${esc(d.subject)}</small></td><td>${esc(d.document_date)}</td><td><span class="status">${d.deleted?'Deleted':title(d.status)}</span></td><td>${esc(d.currency)} ${Number(d.total_amount).toLocaleString('en-IN',{minimumFractionDigits:2})}</td><td><button class="table-action" data-open="${i}">Open →</button></td></tr>`).join('');
      el('empty').hidden=Boolean(data.count);el('total-count').textContent=`${data.count} documents`;
      el('page-summary').textContent=data.count?`Showing ${(data.page-1)*data.page_size+1}–${Math.min(data.page*data.page_size,data.count)} of ${data.count}`:'No documents';
      el('page-position').textContent=`Page ${data.page} of ${data.pages}`;el('previous').disabled=data.page<=1;el('next').disabled=data.page>=data.pages;
    }catch(error){el('document-rows').innerHTML='';message(error.message);}
  }
  async function openDocument(id){try{state.doc=await api(base()+id+'/');state.lines=state.doc.items.map(item=>({...item}));state.linePage=1;state.dirty=false;renderEditor();}catch(error){message(error.message);}}
  function field(label,name,type='text',required=false){const d=state.doc;return `<div><label for="doc-${name}">${label}${required?' *':''}</label><input id="doc-${name}" name="${name}" type="${type}" ${name==='valid_until'?`min="${date()}"`:''} value="${esc(d[name])}" ${required?'required':''} maxlength="${['subject','customer_name','contact_person','customer_po'].includes(name)?({subject:250,customer_name:200,contact_person:150,customer_po:100}[name]):200}"></div>`;}
  function area(label,name){return `<div class="wide"><label for="doc-${name}">${label}</label><textarea id="doc-${name}" name="${name}" maxlength="4000">${esc(state.doc[name])}</textarea></div>`;}
  function selection(label,name,choices){return `<div><label for="doc-${name}">${label}</label><select id="doc-${name}" name="${name}">${choices.map(v=>`<option ${state.doc[name]===v?'selected':''} value="${v}">${title(v)}</option>`).join('')}</select></div>`;}
  function actions(){
    if(!writable()||!state.doc.id)return [];
    const d=state.doc,items=[];
    if(d.deleted)return d.can_restore?[['restore','Restore enquiry']]:[];
    if(d.can_delete)items.push(['delete','Delete enquiry']);
    if(d.status==='draft')items.push(['submit','Submit for review']);
    if(d.kind==='quotation'&&['approved','issued'].includes(d.status))items.push(['send_email','Send quotation email']);
    if(d.status==='submitted')items.push([d.kind==='enquiry'?'qualify':'approve',d.kind==='enquiry'?'Qualify enquiry':'Approve'],['reject','Reject']);
    if(d.kind==='enquiry'&&d.status==='qualified')items.push(['convert','Create quotation']);
    if(d.kind==='quotation'&&d.status==='approved')items.push(['issue','Record quotation issued']);
    if(d.kind==='quotation'&&d.status==='issued')items.push(['accept','Record customer acceptance'],['decline','Record customer decline']);
    if(d.kind==='quotation'&&['issued','rejected','accepted'].includes(d.status))items.push(['revise','Create revision']);
    if(d.kind==='quotation'&&d.status==='accepted')items.push(['convert','Create sales order']);
    if(d.kind==='sales_order'&&d.status==='approved')items.push(['confirm','Confirm sales order']);
    if(d.kind!=='quotation'&&d.status==='rejected')items.push(['reopen','Reopen for correction']);
    if(['submitted','approved'].includes(d.status))items.push(['withdraw','Return to draft']);
    if(!['cancelled','confirmed','superseded'].includes(d.status))items.push(['cancel','Cancel document']);
    return items;
  }
  function nextStep(){
    const d=state.doc;if(d.deleted)return 'This enquiry is deleted from the active register. Its number, history and attachments are retained. Restore it to resume editing.';
    if(d.status==='draft')return d.kind==='enquiry'?'Next: save the enquiry, submit it for review, then qualify it before creating a quotation. Estimated enquiry prices may be zero.':d.kind==='quotation'?'Next: choose Quotation valid until (today or later), enter positive prices and commercial terms, save, then submit for review. Creating a quotation deliberately does not invent an expiry date.':'Next: enter the actual customer PO, PO date, agreed delivery date and shipping address. Save and submit; order values must match the accepted quotation.';
    const steps={submitted:d.kind==='enquiry'?'Next: review the requirement and qualify or reject the enquiry.':'Next: review the saved contents and approve or reject this document.',qualified:'Next: create a quotation from this qualified enquiry.',approved:d.kind==='quotation'?'Next: share the approved quotation with the customer, then record quotation issued.':'Next: verify the actual customer commitment, then confirm the sales order.',issued:'Next: record customer acceptance with an actual reference, or record decline. An expired quotation requires a revision.',accepted:'Next: create the linked sales order and enter the actual customer PO and delivery commitment.',confirmed:'Next: prepare engineering and the BOM for manufactured lines. Service and directly purchased sales lines need their appropriate fulfilment routes; do not create artificial production stock.',rejected:'Next: reopen the enquiry/order for correction, or create a quotation revision where available.',cancelled:'This document is cancelled. Retained history remains available.'};
    return steps[d.status]||'Review this document and its related records.';
  }
  function renderEditor(){
    jQuery('#editor select.select2-hidden-accessible').select2('destroy');
    const d=state.doc,edit=editable();message();el('list-panel').hidden=true;el('editor').hidden=false;
    const route=d.kind==='enquiry'?['draft','submitted','qualified']:d.kind==='quotation'?['draft','submitted','approved','issued','accepted']:['draft','submitted','approved','confirmed'];
    el('editor').innerHTML=`<div class="document-heading"><div><span class="eyebrow">${title(d.kind)} · Revision ${d.revision_number||1}</span><h2>${esc(d.reference||'New enquiry')}</h2><span class="status">${d.deleted?'Deleted':title(d.status)}</span></div><div><button id="back-list" class="secondary">← Document register</button> ${d.id?'<button id="print-document" class="secondary">Print / Save PDF</button>':''}</div></div><div class="progress-rail">${route.map(s=>`<span class="${d.status===s?'current':''}">${title(s)}</span>`).join('<span>→</span>')}</div><p class="document-help">${edit?'Complete and save the draft. Submission validates contact details, pricing, dates and commercial terms.':'This document is locked at its current status. Use the available actions to continue.'} ${d.tracking_order_id?'Sales order confirmed. Engineering and production documents are the next workflow stages.':''}</p><p class="document-help" role="status">${esc(nextStep())}</p><div class="document-actions">${actions().map(([action,label])=>`<button type="button" class="${['cancel','reject','delete'].includes(action)?'secondary':'primary'}" data-action="${action}">${label}</button>`).join('')}</div>
    ${d.source_id?`<p>From <button class="table-action" data-related="${d.source_id}">${esc(d.source_reference)}</button></p>`:''}${d.revision_of_reference?`<p>Revision of ${esc(d.revision_of_reference)}</p>`:''}
    <form id="document-form"><section class="document-section"><h3>Customer & requirement</h3>${edit?`<div class="master-copy"><label for="customer-master">Find an existing customer</label><select id="customer-master" aria-label="Find an existing customer"><option></option></select><button type="button" id="copy-customer" class="secondary" disabled>Copy customer details</button><p class="help">Replaces customer name, contact, GSTIN, addresses and payment terms below, including blank master values. Review before saving. You may also enter a new customer manually.</p><p id="customer-copy-status" role="status"></p></div>`:''}<p class="muted small">Fields marked * are required for saving. Additional checks apply at submission.</p><fieldset ${edit?'':'disabled'}><div class="form-grid">${field('Customer / company','customer_name','text',true)}${field('Contact person','contact_person')}${field('Customer email','customer_email','email')}${field('Customer phone','customer_phone','tel')}${field('Customer GSTIN','customer_gstin')}${field('Document date','document_date','date',true)}${field('Requirement / project title','subject','text',true)}${selection('Enquiry channel','enquiry_channel',['direct','email','phone','website','referral'])}${selection('Currency','currency',['INR','USD','EUR','GBP'])}${area('Billing address','billing_address')}${area('Delivery / shipping address','shipping_address')}</div>${edit?'<button type="button" id="same-address" class="text-button">Use billing address for delivery</button>':''}</fieldset></section>
    <section class="document-section"><h3>Items & technical requirements</h3><p class="muted small">Enquiries may have zero estimated prices. Quotations and orders require positive prices before submission. GST rates are entered per line; freight is listed separately.</p><div class="table-scroll"><table class="line-table"><thead><tr><th>Item / specification</th><th>HSN</th><th>Unit</th><th>Quantity</th><th>Unit price</th><th>Discount %</th><th>Tax %</th><th>Line total</th><th></th></tr></thead><tbody id="line-rows"></tbody></table></div><div class="pagination"><span id="line-summary"></span><div class="page-controls"><button type="button" id="line-previous" class="secondary">←</button><span id="line-position"></span><button type="button" id="line-next" class="secondary">→</button></div></div>${edit?'<button type="button" id="add-line" class="secondary">+ Add item</button>':''}<div id="line-totals" class="line-totals"></div></section>
    <section class="document-section"><h3>Dates & commercial terms</h3><fieldset ${edit?'':'disabled'}><div class="form-grid">${field('Requested delivery','requested_delivery','date')}${d.kind==='quotation'?field('Quotation valid until','valid_until','date')+'<p class="help">Required before submission. Choose the agreed quotation expiry date, today or later. This is not the delivery date.</p>':''}${d.kind==='sales_order'?field('Promised delivery','delivery_date','date')+field('Customer PO / reference','customer_po')+field('Customer PO date','customer_po_date','date'):''}${field('Freight / other charge (tax-inclusive)','freight_amount','number')}${area('Payment terms','payment_terms')}${area('Delivery terms','delivery_terms')}${area('Warranty terms','warranty_terms')}${area('Notes / special requirements','notes')}</div></fieldset></section><p id="document-error" class="form-error document-error" role="alert" hidden></p>${edit?'<button class="primary" type="submit" id="save-draft">Save draft</button>':''}</form>
    <section class="document-section"><h3>Attachments</h3><p class="muted small">PDF, PNG or JPEG · 10 MB per file · Up to 20 files. Attachments are accessible only within this manufacturer.</p><div class="attachment-list">${(d.attachments||[]).map(a=>`<a href="${base()+d.id+'/attachments/'+a.id+'/'}">${esc(a.original_name)} · ${Math.ceil(a.size/1024)} KB ↓</a>`).join('')||'<span class="muted small">No attachments.</span>'}</div>${writable()&&d.id&&!['cancelled','superseded'].includes(d.status)?'<div class="inline-actions"><label for="attachment-file">Add supporting document</label><input id="attachment-file" type="file" accept="application/pdf,image/png,image/jpeg"><button id="upload-attachment" class="secondary">Upload attachment</button></div>':edit?'<p class="help">Save the draft before uploading attachments.</p>':''}</section>
    <section class="document-section"><h3>Document history & related documents</h3><div>${(d.related||[]).map(item=>`<button class="table-action" data-related="${item.id}">${esc(item.reference)} · ${title(item.status)} →</button>`).join('')}</div><ol class="history-list">${(d.history||[]).map(h=>`<li><strong>${title(h.action)} · ${title(h.status)}</strong><p>${esc(h.actor__username)} · ${new Date(h.created_at).toLocaleString()}</p>${h.reason?`<p>${esc(h.reason)}</p>`:''}</li>`).join('')||'<li>History starts when the draft is saved.</li>'}</ol></section>`;
    el('back-list').onclick=list;el('print-document')?.addEventListener('click',printDocument);
    el('document-form').addEventListener('submit',async event=>{event.preventDefault();try{await saveDraft();message('Draft saved.');}catch(error){showError(error);}});
    el('same-address')?.addEventListener('click',()=>{el('doc-shipping_address').value=el('doc-billing_address').value;state.dirty=true;});
    el('document-form').addEventListener('input',()=>{state.dirty=true;updateTotals();});
    jQuery('#document-form select').on('change',()=>{state.dirty=true;});
    el('editor').querySelectorAll('[data-action]').forEach(button=>button.onclick=()=>askAction(button.dataset.action));
    el('editor').querySelectorAll('[data-related]').forEach(button=>button.onclick=async()=>{if(await discard())openDocument(button.dataset.related);});
    el('add-line')?.addEventListener('click',()=>{if(state.lines.length>=100){showError(new Error('At most 100 line items are supported.'));return;}state.lines.push(freshLine());state.linePage=Math.ceil(state.lines.length/10);state.dirty=true;renderLines();});
    el('line-previous').onclick=()=>{state.linePage--;renderLines();};el('line-next').onclick=()=>{state.linePage++;renderLines();};
    el('upload-attachment')?.addEventListener('click',uploadAttachment);if(edit)setupCustomerMaster();enhance(el('editor'));renderLines();emailHistory();
  }
  function showError(error){
    let target=null;
    const fields=error.fields||{};
    for(const [key,value] of Object.entries(fields)){
      if(key==='items'&&Array.isArray(value)){
        const index=value.findIndex(row=>row&&Object.keys(row).length);
        if(index>=0){state.linePage=Math.floor(index/10)+1;renderLines();const field=Object.keys(value[index])[0];target=el('line-rows').querySelector(`[data-index="${index}"][data-field="${field}"]`);}
      }else if(key==='items'){const index=state.lines.findIndex(line=>Number(line.unit_price)<=0);if(index>=0){state.linePage=Math.floor(index/10)+1;renderLines();target=el('line-rows').querySelector(`[data-index="${index}"][data-field="unit_price"]`);}}else target=key==='reason'?el('action-reason'):el('doc-'+key);
      if(target)break;
    }
    if(target&&target!==el('action-reason')&&el('action-dialog').open)el('action-dialog').close();
    if(target)focusField(target);
    notify(error.message,'error');
  }
  function lineTotal(line){if(!state.dirty&&line.base_amount!==undefined)return {base:Number(line.base_amount),discount:Number(line.discount_amount),tax:Number(line.tax_amount),total:Number(line.total_amount)};const base=Math.round(Number(line.quantity||0)*Number(line.unit_price||0)*100)/100;const discount=Math.round(base*Number(line.discount_percent||0))/100;const tax=Math.round((base-discount)*Number(line.tax_percent||0))/100;return {base,discount,tax,total:base-discount+tax};}
  function updateTotals(){if(!el('line-totals'))return;let base=0,discount=0,tax=0;for(const line of state.lines){const t=lineTotal(line);base+=t.base;discount+=t.discount;tax+=t.tax;}const freight=Number(el('doc-freight_amount')?.value||0);if(!state.dirty&&state.doc.id){base=Number(state.doc.subtotal);discount=Number(state.doc.discount_amount);tax=Number(state.doc.tax_amount);}el('line-totals').innerHTML=`<p><span>Subtotal</span><span>${money(base)}</span></p><p><span>Discount</span><span>− ${money(discount)}</span></p><p><span>Tax</span><span>${money(tax)}</span></p><p><span>Freight / other charge</span><span>${money(freight)}</span></p><p class="grand-total"><span>Total</span><span>${money(base-discount+tax+freight)}</span></p><small class="muted">Final amounts are calculated and validated by the server when saved.</small>`;}
  function renderLines(){const editableLine=editable(),pages=Math.max(1,Math.ceil(state.lines.length/10));state.linePage=Math.max(1,Math.min(state.linePage,pages));
    jQuery('#line-rows select.select2-hidden-accessible').select2('destroy');
    el('line-rows').innerHTML=state.lines.slice((state.linePage-1)*10,state.linePage*10).map((line,offset)=>{const index=(state.linePage-1)*10+offset;const input=(key,type='number',step='0.01')=>`<input aria-label="${title(key)} item ${index+1}" data-index="${index}" data-field="${key}" type="${type}" ${type==='number'?`min="0" step="${step}"`:''} value="${esc(line[key])}" ${editableLine?'':'disabled'} ${key==='description'?'required maxlength="1000"':''}>`;return `<tr><td>${editableLine?`<details class="master-copy"><summary>Copy from master</summary><label for="item-master-${index}">Find master item ${index+1}</label><select id="item-master-${index}" data-master-index="${index}" aria-label="Find master item ${index+1}"><option></option></select><button type="button" class="table-action" data-copy-master="${index}" disabled>Copy item details</button><small>${esc(line._masterCopy||'Copies name, specifications, HSN, unit and tax. Quantity, price and discount stay as entered. Review the unit; no conversion is performed.')}</small></details>`:''}${input('description','text')}<textarea rows="1" aria-label="Specifications item ${index+1}" data-index="${index}" data-field="specifications" placeholder="Technical specifications" maxlength="4000" ${editableLine?'':'disabled'}>${esc(line.specifications)}</textarea></td><td>${input('hsn_code','text')}</td><td><select data-index="${index}" data-field="unit" aria-label="Unit item ${index+1}" ${editableLine?'':'disabled'}>${['NOS','SET','KG','G','TON','M','MM','M2','M3','L','SQM','LITRE','HOUR'].map(unit=>`<option ${line.unit===unit?'selected':''}>${unit}</option>`).join('')}</select></td><td>${input('quantity','number','0.001')}</td><td>${input('unit_price')}</td><td>${input('discount_percent')}</td><td>${input('tax_percent')}</td><td id="line-total-${index}">${money(lineTotal(line).total)}</td><td>${editableLine?`<button type="button" class="table-action" data-remove="${index}" aria-label="Remove item ${index+1}">×</button>`:''}</td></tr>`;}).join('');
    const update=target=>{if(!target.dataset.field)return;const index=Number(target.dataset.index);state.lines[index][target.dataset.field]=target.value;state.dirty=true;el('line-total-'+index).textContent=money(lineTotal(state.lines[index]).total);updateTotals();};
    el('line-rows').oninput=event=>update(event.target);jQuery('#line-rows select').on('change',event=>update(event.target));
    el('line-rows').querySelectorAll('[data-remove]').forEach(button=>button.onclick=()=>{if(state.lines.length===1){showError(new Error('Keep at least one line item.'));return;}state.lines.splice(Number(button.dataset.remove),1);state.dirty=true;renderLines();});
    el('line-previous').disabled=state.linePage<=1;el('line-next').disabled=state.linePage>=pages;el('line-summary').textContent=`${state.lines.length} items`;el('line-position').textContent=`Page ${state.linePage} of ${pages}`;if(editableLine)setupItemMasters();enhance(el('line-rows'));updateTotals();
  }
  async function saveDraft(){
    const missing=state.lines.findIndex(line=>!String(line.description||'').trim());if(missing>=0){state.linePage=Math.floor(missing/10)+1;renderLines();focusField(el('line-rows').querySelector(`[data-index="${missing}"][data-field="description"]`));throw new Error(`Enter the description for item ${missing+1}.`);}
    const form=el('document-form');if(!form.checkValidity())throw new Error('Complete the required customer and document fields.');
    const values=Object.fromEntries(new FormData(form));for(const key of ['requested_delivery','valid_until','delivery_date','customer_po_date'])if(!values[key])values[key]=null;
    values.items=state.lines.map(line=>Object.fromEntries(lineKeys.map(key=>[key,line[key]??''])));values.freight_amount=values.freight_amount||'0';
    values.version=state.doc.version;values.kind=state.doc.kind;
    const button=el('save-draft');if(button)button.disabled=true;
    try{if(state.doc.id)delete values.kind;const saved=await api(base()+(state.doc.id?state.doc.id+'/':''),{method:state.doc.id?'PATCH':'POST',body:JSON.stringify(values)});state.doc=saved;state.lines=saved.items.map(item=>({...item}));state.dirty=false;renderEditor();return saved;}finally{if(button)button.disabled=false;}
  }
  const explanations={delete:'Delete this unused draft enquiry from the active register. Its reference, attachments and audit history are retained. You can restore it using the Deleted status filter. Enter a reason of at least 10 characters.',restore:'Restore this deleted enquiry to draft under its original reference. Enter a reason of at least 10 characters.',withdraw:'Explain the correction needed. This returns the document to draft and requires a fresh review and approval.',submit:'Validate this draft and send it for internal review. The submitted document becomes read-only.',qualify:'Confirm the requirements are understood and this enquiry is ready for quotation.',approve:'Record internal approval. Pricing and terms remain locked after approval.',issue:'Record that this quotation was shared with the customer. This records external delivery; it does not send an email automatically.',accept:'Record the customer’s acceptance. Enter the acceptance email, PO or other reference below.',decline:'Record why the customer declined this quotation.',confirm:'Confirm the customer PO, delivery commitment and approved order. This creates the linked manufacturing tracker.',convert:'Create a linked draft from the current approved source. Existing conversions will be reused.',revise:'Create a new quotation draft and preserve this version as superseded. Customer approval must be obtained again.',cancel:'Explain why the document is being cancelled. Documents with active downstream records cannot be cancelled.',reject:'Explain what must be corrected before this document can proceed.',reopen:'Explain why this rejected document is being reopened as a draft.'};
  async function askAction(action){if(action==='send_email'){await emailQuotation();return;}try{if(editable()&&state.dirty&&action!=='delete')await saveDraft();if(action==='submit'&&state.doc.kind==='quotation'&&(!state.doc.valid_until||state.doc.valid_until<date())){showError(new Error('Choose Quotation valid until (today or a future date), save the draft, then submit for review.'));focusField(el('doc-valid_until'));return;}state.action=action;el('action-title').textContent=title(action);el('action-description').textContent=explanations[action];el('action-reason').value='';el('action-reason').required=['cancel','reject','decline','reopen','accept','withdraw','delete','restore'].includes(action);el('action-reason').minLength=['delete','restore'].includes(action)?10:0;el('action-error').hidden=true;el('action-dialog').showModal();}catch(error){showError(error);}}
  el('action-form').onsubmit=async event=>{event.preventDefault();const button=el('confirm-action');button.disabled=true;try{if(state.action==='delete'){const result=await api(base()+state.doc.id+'/',{method:'DELETE',body:JSON.stringify({version:state.doc.version,reason:el('action-reason').value})});el('action-dialog').close();state.dirty=false;state.doc=null;el('editor').hidden=true;el('list-panel').hidden=false;await loadList();message(result.detail);return;}const result=await api(base()+state.doc.id+'/actions/',{method:'POST',body:JSON.stringify({action:state.action,version:state.doc.version,reason:el('action-reason').value})});el('action-dialog').close();state.doc=result;state.lines=result.items.map(item=>({...item}));state.dirty=false;renderEditor();message('Document updated successfully.');}catch(error){showError(error);}finally{button.disabled=false;}};
  for(const id of ['close-action','cancel-action'])el(id).onclick=()=>el('action-dialog').close();
  async function uploadAttachment(){const button=el('upload-attachment');if(button)button.disabled=true;try{const file=el('attachment-file').files[0];if(!file)throw new Error('Choose a file first.');if(file.size>10*1024*1024)throw new Error('File must be 10 MB or smaller.');if(state.dirty)await saveDraft();const body=new FormData();body.append('file',file);state.doc=await api(base()+state.doc.id+'/attachments/',{method:'POST',body});state.lines=state.doc.items.map(item=>({...item}));renderEditor();message('Attachment uploaded.');}catch(error){showError(error);}finally{if(button)button.disabled=false;}}
  const emailRequests=new Map();
  async function emailQuotation(){
    try{
      if(state.dirty)throw Error('Save your changes before sending.');
      const doc=state.doc;
      if(!doc.customer_email)throw Error('Customer email is missing. Correct it through the quotation revision workflow before sending.');
      const history=await api(base()+doc.id+'/emails/');
      const question=await Swal.fire({title:history.count?'Resend quotation?':'Send quotation?',text:`Recipient: ${doc.customer_email}. The approved quotation and commercial terms will be emailed. Mode: ${history.email_mode||'check configuration'}. Local-test mode saves mail locally only.`,input:'textarea',inputLabel:'Reason / delivery reference',inputValidator:value=>!value||value.trim().length<10?'Enter a reason of at least 10 characters.':undefined,showCancelButton:true,confirmButtonText:history.count?'Confirm resend':'Queue email'});
      if(!question.isConfirmed)return;
      const key=doc.id+':'+doc.version;const pending=emailRequests.get(key)||{client_request_id:crypto.randomUUID(),version:doc.version,reason:question.value,resend:history.count>0};emailRequests.set(key,pending);
      await api(base()+doc.id+'/emails/',{method:'POST',body:JSON.stringify(pending)});emailRequests.delete(key);message('Quotation email queued. Check delivery history; queued does not mean delivered.');await emailHistory();
    }catch(error){showError(error);}
  }
  async function emailHistory(page=1){
    const doc=state.doc;if(!doc?.id||doc.kind!=='quotation')return;
    let host=el('quotation-email-history');if(!host){host=document.createElement('section');host.id='quotation-email-history';host.className='document-section';el('editor').append(host);}
    try{const data=await api(base()+doc.id+`/emails/?page=${page}`);if(state.doc?.id!==doc.id)return;host.innerHTML=`<h3>Quotation email delivery</h3><p>Local-test emails are saved locally. Sent means the mail transport accepted the message, not that the customer read it. An uncertain result needs checking before an explicit resend.</p><div class="table-scroll"><table><thead><tr><th>Recipient</th><th>Saved version</th><th>Status</th><th>Requested</th><th>Reason</th></tr></thead><tbody>${data.results.map(row=>`<tr><td>${esc(row.recipient)}</td><td>${row.source_version}</td><td>${esc(row.status)}</td><td>${esc(row.created_at)}</td><td>${esc(row.reason)}</td></tr>`).join('')||'<tr><td colspan="5">No email requests.</td></tr>'}</tbody></table></div><div class="pagination"><button type="button" class="secondary" id="mail-prev" ${data.page<=1?'disabled':''}>Previous</button><span>Page ${data.page} of ${data.pages}</span><button type="button" class="secondary" id="mail-next" ${data.page>=data.pages?'disabled':''}>Next</button><button type="button" class="secondary" id="mail-refresh">Refresh delivery</button></div>`;el('mail-prev').onclick=()=>emailHistory(page-1);el('mail-next').onclick=()=>emailHistory(page+1);el('mail-refresh').onclick=()=>emailHistory(page);}catch(error){host.textContent=error.message;}
  }
  function printDocument(){
    if(state.dirty){message('Save your draft before printing.');return;}const d=state.doc,c=state.company;
    el('print-area').innerHTML=`<div class="print-header"><div>${c.logo_url?`<img src="${esc(c.logo_url)}" alt="${esc(c.name)}">`:''}<h1>${esc(c.legal_name||c.name)}</h1><p>${esc(c.address)}<br>${esc(c.contact_email)} ${esc(c.contact_phone)}<br>${c.gstin?'GSTIN: '+esc(c.gstin):''}</p></div><div><h2>${title(d.kind)}</h2><strong>${esc(d.reference)}</strong><p>${esc(d.document_date)} · Revision ${d.revision_number}<br>Status: ${title(d.status)}</p>${!['issued','accepted','confirmed'].includes(d.status)?'<span class="draft-watermark">NOT A CONFIRMED DOCUMENT</span>':''}</div></div><div class="print-columns"><div><strong>Bill to</strong><p>${esc(d.customer_name)}<br>${esc(d.billing_address)}<br>${esc(d.customer_gstin)}<br>${esc(d.customer_email)} ${esc(d.customer_phone)}</p></div><div><strong>Deliver to</strong><p>${esc(d.shipping_address)}</p><p>Customer PO: ${esc(d.customer_po||'—')}<br>Delivery: ${esc(d.delivery_date||d.requested_delivery||'—')}<br>Valid until: ${esc(d.valid_until||'—')}</p></div></div><h3>${esc(d.subject)}</h3><table><thead><tr><th>Item / specification</th><th>HSN</th><th>Qty / unit</th><th>Rate</th><th>Discount %</th><th>Tax %</th><th>Total</th></tr></thead><tbody>${d.items.map(item=>`<tr><td>${esc(item.description)}<br><small>${esc(item.specifications)}</small></td><td>${esc(item.hsn_code)}</td><td>${esc(item.quantity)} ${esc(item.unit)}</td><td>${money(item.unit_price)}</td><td>${esc(item.discount_percent)}</td><td>${esc(item.tax_percent)}</td><td>${money(item.total_amount)}</td></tr>`).join('')}</tbody></table><div class="line-totals"><p>Subtotal <span>${money(d.subtotal)}</span></p><p>Discount <span>${money(d.discount_amount)}</span></p><p>Tax <span>${money(d.tax_amount)}</span></p><p>Freight / other charge <span>${money(d.freight_amount)}</span></p><p class="grand-total">Total <span>${money(d.total_amount)}</span></p></div>${['payment_terms','delivery_terms','warranty_terms','notes'].map(key=>d[key]?`<h3>${title(key)}</h3><p>${esc(d[key])}</p>`:'').join('')}`;
    window.print();
  }
  el('new-enquiry').onclick=async()=>{if(!await discard())return;state.doc={kind:'enquiry',status:'draft',version:0,document_date:date(),currency:'INR',enquiry_channel:'direct',freight_amount:'0'};state.lines=[freshLine()];state.linePage=1;state.dirty=false;renderEditor();};
  el('show-list').onclick=list;
  el('document-rows').onclick=event=>{const button=event.target.closest('[data-open]');if(button)openDocument(state.rows[button.dataset.open].id);};
  el('previous').onclick=()=>{state.page--;loadList();};el('next').onclick=()=>{state.page++;loadList();};
  jQuery('#kind,#status,#page-size').on('change',()=>{state.page=1;loadList();});let timer;el('search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{state.page=1;loadList();},250);};
  el('logout').onclick=async()=>{try{await api('/api/User/logout',{method:'POST'});location.assign(`/m/${state.company.slug}/login/`);}catch(error){message(error.message);}};
  for(const status of ['draft','submitted','qualified','approved','issued','accepted','rejected','confirmed','cancelled','superseded','deleted'])el('status').add(new Option(title(status),status));
  window.addEventListener('beforeunload',event=>{if(state.dirty){event.preventDefault();event.returnValue='';}});
  async function start(){try{const context=await api('/api/workspace/context/');const preferred=new URLSearchParams(location.search).get('manufacturer');state.member=context.memberships.find(m=>m.manufacturer.slug===preferred)||context.memberships[0];if(context.platform_admin||!state.member){applyManufacturerBrand(null);el('list-panel').hidden=true;message('Commercial documents are available to assigned manufacturer users. Platform administration does not provide business-data access.');return;}state.company=state.member.manufacturer;applyManufacturerBrand(state.company);el('production-link').href='/production/?manufacturer='+encodeURIComponent(state.company.slug);el('supply-link').href='/supply/?manufacturer='+encodeURIComponent(state.company.slug);el('engineering-link').href='/engineering/?manufacturer='+encodeURIComponent(state.company.slug);el('masters-link').href='/masters/?manufacturer='+encodeURIComponent(state.company.slug);document.querySelectorAll('a[href="/"]').forEach(link=>{link.href='/?manufacturer='+encodeURIComponent(state.company.slug);});el('company-name').textContent=state.company.name;el('company-eyebrow').textContent=state.company.name;el('role-name').textContent=state.member.custom_role?.name||title(state.member.role);el('account').textContent=context.name;el('new-enquiry').hidden=!writable();enhance();await loadList();const id=new URLSearchParams(location.search).get('document');if(id)openDocument(id);}catch(error){message(error.message);}}
  start();
})();
