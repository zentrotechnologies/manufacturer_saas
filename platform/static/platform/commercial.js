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
  const lineKeys=['item','fulfilment_route','description','specifications','hsn_code','unit','quantity','unit_price','supply','installation','discount_percent','tax_percent'];
  const date=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
  const freshLine=()=>({item:null,fulfilment_route:'manufactured',description:'',specifications:'',hsn_code:'',unit:'NOS',quantity:'1.000',unit_price:'0.00',supply:null,installation:null,discount_percent:'0.00',tax_percent:'0.00'});
  function errors(value){if(Array.isArray(value))return value.map((v,i)=>typeof v==='object'&&v!==null?(Object.keys(v).length?`Item ${i+1}: ${errors(v)}`:''):String(v)).filter(Boolean).join('\n');return typeof value==='object'&&value!==null?Object.entries(value).map(([k,v])=>`${k==='detail'?'':title(k)+': '}${errors(v)}`).join('\n'):String(value);}
  function message(text=''){el('message').textContent=text;el('message').hidden=!text;}
  async function api(path,options={}){
    const response=await fetch(path,{credentials:'same-origin',...options,headers:{...(options.body instanceof FormData?{}:{'Content-Type':'application/json'}),'X-CSRFToken':csrf(),...options.headers}});
    const payload=await response.json().catch(()=>({errors:{detail:'Unable to complete this request. Refresh and try again.'}}));
    if(!response.ok){if(response.status===401)location.assign(manufacturerSignInURL((state.platform || state.context?.platform_admin || state.ctx?.platform_admin) ? null : (state.tenant?.slug || state.company?.slug)));const error=new Error(errors(payload.errors||payload));error.fields=payload.errors||payload;throw error;}
    return payload.data;
  }
  const aircare=()=>state.company?.slug==='aircare';
  const aircareEnquiry=()=>aircare()&&state.doc?.kind==='enquiry';
  const pricedExtras=()=>aircare()&&!usesRates()&&['quotation','sales_order'].includes(state.doc?.kind);
  const hideNotes=()=>aircare()&&['enquiry','quotation'].includes(state.doc?.kind);
  const aircareQuotation=()=>aircare()&&state.doc?.kind==='quotation';
  const base=()=>`/api/Commercial/${state.company.slug}/documents/`;
  const money=value=>new Intl.NumberFormat('en-IN',{style:'currency',currency:state.doc?.currency||'INR',maximumFractionDigits:2}).format(Number(value||0));
  function enhance(root=document){jQuery(root).find('select').each(function(){if(this.closest('fieldset[disabled]'))this.disabled=true;if(!jQuery(this).hasClass('select2-hidden-accessible'))jQuery(this).select2({width:'100%',dropdownParent:jQuery(this.closest('dialog')||document.body)});});}
  function writable(){return state.member?.permissions?.commercial?.manage===true;}
  function masterLookup(select,kind,onChange){
    jQuery(select).select2({width:'100%',placeholder:'Search by code or name',allowClear:true,
      ajax:{delay:250,transport:(params,success,failure)=>{
        let cancelled=false;
        const query=new URLSearchParams({active:'true',page_size:10,page:params.data.page||1,search:params.data.term||'',...(kind==='parties'?{category:'customer'}:{})});
        api(`/api/Commercial/${encodeURIComponent(state.company.slug)}/master-lookup/${kind}/?${query}`).then(data=>{if(!cancelled&&select.isConnected)success(data);}).catch(error=>{if(!cancelled&&select.isConnected){failure(error);showError(error);}});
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
        for(const [key,value] of Object.entries(result.defaults)){const input=el('doc-'+key);if(input)input.value=value;}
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
          Object.assign(line,result.defaults);line.item=Number(id);line.fulfilment_route=result.item_type==='service'?'service':result.supply_route==='buy'?'purchased':'manufactured';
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
  function renderRegister(data, opportunities){
    const table=el('document-rows').closest('table'),head=table.tHead.rows[0];
    const filters=el('opportunity-filters');
    if(!state.defaultHeader)state.defaultHeader=head.innerHTML;
    el('list-panel').classList.toggle('aircare-opportunities',opportunities);
    filters.hidden=!opportunities;
    table.classList.toggle('aircare-register',opportunities);
    if(!opportunities){head.innerHTML=state.defaultHeader;return;}
    if(!filters.children.length){
      filters.innerHTML=['priority','stages','region','opportunity_status'].map(key=>
        `<label>${esc(state.columns[key])}<select name="${key}"><option value="">All</option>${state.enquiryChoices[key].map(v=>`<option>${esc(v)}</option>`).join('')}</select></label>`
      ).join('')+'<label>From<input type="date" name="from"></label><label>To<input type="date" name="to"></label><button class="secondary" type="button">Clear filters</button>';
      enhance(filters);
      const refresh=()=>{state.page=1;loadList();};
      jQuery(filters).on('change','select,input',refresh);
      filters.querySelector('button').onclick=()=>{filters.querySelectorAll('input').forEach(e=>e._flatpickr?e._flatpickr.clear(false):e.value='');
        jQuery(filters).find('select').val('').trigger('change.select2');
        refresh();};
    }
    head.innerHTML=Object.values(state.columns).map(label=>`<th scope="col">${esc(label)}</th>`).join('');
    el('document-rows').innerHTML=data.results.map((doc,index)=>`<tr>${Object.keys(state.columns).map(key=>{
      if(key==='reference')return `<td><button class="table-action" data-open="${index}">${esc(doc.reference)}</button><small>${doc.deleted?'Deleted':title(doc.status)}</small></td>`;
      const value=doc[key];
      const amount=['estimated_value','competitor_price'].includes(key)&&value!==''&&value!=null;
      return `<td>${amount?Number(value).toLocaleString('en-IN',{minimumFractionDigits:2}):esc(value)}</td>`;
    }).join('')}</tr>`).join('');
  }
  function opportunityFields(doc){
    return Object.entries(state.extraFields).map(([key,type])=>
      `<div><label for="crm-${key}">${esc(state.columns[key])}</label><input id="crm-${key}" name="crm-${key}" type="${type}" maxlength="300" ${type==='number'?`min="0" step="${key==='qty'?'0.001':'0.01'}"`:''} value="${esc(doc.enquiry_details?.[key])}"></div>`
    ).join('');
  }
  async function loadList(){
    const generation=++state.load;message();el('document-rows').innerHTML='<tr><td colspan="6">Loading documents…</td></tr>';
    el('previous').disabled=true;el('next').disabled=true;
    try{const query=new URLSearchParams({page:state.page,page_size:el('page-size').value,kind:el('kind').value,status:el('status').value,search:el('search').value});
      const opportunities=aircare()&&query.get('kind')==='enquiry';
      if(opportunities)el('opportunity-filters').querySelectorAll('[name]').forEach(e=>{if(e.value)query.set(e.name,e.value);});
      const data=await api(base()+'?'+query);if(generation!==state.load)return;
      state.offerDefaults=data.offer_defaults||{};state.enquiryChoices=data.enquiry_choices||{};state.rows=data.results;state.page=data.page;state.pages=data.pages;
      state.columns=data.register_columns||{};state.extraFields=data.enquiry_fields||{};
      if(aircare())renderRegister(data,opportunities);
      if(!opportunities)el('document-rows').innerHTML=data.results.map((d,i)=>`<tr><td><strong>${esc(d.reference)}</strong><small>${title(d.kind)} · Revision ${d.revision_number}</small></td><td><strong>${esc(d.customer_name)}</strong><small>${esc(d.subject)}</small></td><td>${esc(d.document_date)}</td><td><span class="status">${d.deleted?'Deleted':title(d.status)}</span></td><td>${esc(d.currency)} ${Number(d.total_amount).toLocaleString('en-IN',{minimumFractionDigits:2})}</td><td><button class="table-action" data-open="${i}">Open →</button></td></tr>`).join('');
      el('empty').hidden=Boolean(data.count);el('total-count').textContent=`${data.count} documents`;
      el('page-summary').textContent=data.count?`Showing ${(data.page-1)*data.page_size+1}–${Math.min(data.page*data.page_size,data.count)} of ${data.count}`:'No documents';
      el('page-position').textContent=`Page ${data.page} of ${data.pages}`;el('previous').disabled=data.page<=1;el('next').disabled=data.page>=data.pages;
    }catch(error){el('document-rows').innerHTML='';message(error.message);}
  }
  async function openDocument(id){try{state.doc=await api(base()+id+'/');state.lines=state.doc.items.map(item=>({...item,item:item.item_id??item.item??null}));state.linePage=1;state.dirty=false;renderEditor();}catch(error){message(error.message);}}
  function field(label,name,type='text',required=false){const d=state.doc;return `<div><label for="doc-${name}">${label}${required?' *':''}</label><input id="doc-${name}" name="${name}" type="${type}" ${name==='freight_amount'&&aircare()?'min="0" step="0.01"':''} ${name==='valid_until'?`min="${date()}"`:''} value="${esc(d[name])}" ${required?'required':''} maxlength="${['subject','customer_name','contact_person','customer_po'].includes(name)?({subject:250,customer_name:200,contact_person:150,customer_po:100}[name]):200}"></div>`;}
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
  function offerFields(edit){
    if(!aircareQuotation())return '';
    const labels={
      cover_title:'Cover title (leave blank for subject and site)', company_label:'Company byline',
      letter_address:'Letter address (defaults to billing address)', salutation:'Salutation',
      proposal_subject:'Proposal subject', introduction:'Proposal letter',
      exclusions:'Exclusions (one per line)', performance_chart:'Performance chart',
      performance_notes:'Chart caption / performance notes', price_description:'Annexure II item description',
      transport_terms:'Transportation terms (when freight is zero)', tax_terms:'GST wording in Annexure II (defaults to saved amount)',
      price_basis:'Price basis', force_majeure:'Force majeure ({company} inserts the PO name)',
      validity_terms:'Validity extension wording', po_name:'Purchase order company',
      po_address:'Purchase order address', bank_details:'Bank details (one label: value per line)',
      signatory_name:'Signatory name', signatory_designation:'Designation', signatory_phone:'Phone'
    };
    const fields=Object.entries(labels).map(([key,label])=>{
      const value=state.doc.quotation_details?.[key]??state.offerDefaults?.[key]??'';
      const id='offer-'+key;
      const control=key==='performance_chart'
        ?`<select id="${id}" name="${id}"><option value="">No chart</option><option value="outlet" ${value==='outlet'?'selected':''}>Aircare outlet air temperature</option></select>`
        :`<textarea id="${id}" name="${id}" maxlength="4000">${esc(value)}</textarea>`;
      return `<div class="wide"><label for="${id}">${esc(label)}</label>${control}</div>`;
    }).join('');
    return `<section class="document-section"><h3>Quotation offer layout</h3>
      <p class="help">Use the outlet temperature chart only when its design conditions apply. Payment, delivery, warranty and expiry come from the commercial terms above.</p>
      <fieldset ${edit?'':'disabled'}><div class="form-grid">${fields}</div></fieldset></section>`;
  }
  function renderEditor(){
    jQuery('#editor select.select2-hidden-accessible').select2('destroy');
    const d=state.doc,edit=editable();message();el('list-panel').hidden=true;el('editor').hidden=false;
    const route=d.kind==='enquiry'?['draft','submitted','qualified']:d.kind==='quotation'?['draft','submitted','approved','issued','accepted']:['draft','submitted','approved','confirmed'];
    el('editor').innerHTML=`<div class="document-heading"><div><span class="eyebrow">${title(d.kind)} · Revision ${d.revision_number||1}</span><h2>${esc(d.reference||'New enquiry')}</h2><span class="status">${d.deleted?'Deleted':title(d.status)}</span></div><div><button id="back-list" class="secondary">← Document register</button> ${d.id?'<button id="print-document" type="button" class="secondary">Print / Save PDF</button>'+(aircareQuotation()?'<button id="download-offer" type="button" class="secondary">Download quotation PDF</button>':''):''}</div></div><div class="progress-rail">${route.map(s=>`<span class="${d.status===s?'current':''}">${title(s)}</span>`).join('<span>→</span>')}</div><p class="document-help">${edit?'Complete and save the draft. Submission validates contact details, pricing, dates and commercial terms.':'This document is locked at its current status. Use the available actions to continue.'} ${d.tracking_order_id?'Sales order confirmed. Engineering and production documents are the next workflow stages.':''}</p><p class="document-help" role="status">${esc(nextStep())}</p><div class="document-actions">${actions().map(([action,label])=>`<button type="button" class="${['cancel','reject','delete'].includes(action)?'secondary':'primary'}" data-action="${action}">${label}</button>`).join('')}</div>
    ${d.source_id?`<p>From <button class="table-action" data-related="${d.source_id}">${esc(d.source_reference)}</button></p>`:''}${d.revision_of_reference?`<p>Revision of ${esc(d.revision_of_reference)}</p>`:''}
    <form id="document-form" class="${aircareEnquiry()||aircareQuotation()?'aircare-form':''}"><section class="document-section"><h3>Customer & requirement</h3>${edit?`<div class="master-copy"><label for="customer-master">Find an existing customer</label><select id="customer-master" aria-label="Find an existing customer"><option></option></select><button type="button" id="copy-customer" class="secondary" disabled>Copy customer details</button><p class="help">${aircareEnquiry()?'Copies customer name and contact details.':'Replaces customer name, contact, GSTIN, addresses and payment terms below, including blank master values.'} Review before saving. You may also enter a new customer manually.</p><p id="customer-copy-status" role="status"></p></div>`:''}<p class="muted small">Fields marked * are required for saving. Additional checks apply at submission.</p><fieldset ${edit?'':'disabled'}><div class="form-grid">${field('Customer / company','customer_name','text',true)}${field('Contact person','contact_person')}${field('Customer email','customer_email','email')}${field('Customer phone','customer_phone','tel')}${aircareEnquiry()?field('Opp. Date','document_date','date',true):field('Customer GSTIN','customer_gstin')+field('Document date','document_date','date',true)}${aircareQuotation()?'':field('Requirement / project title','subject','text',true)}${aircareEnquiry()?'':selection('Enquiry channel','enquiry_channel',['direct','email','phone','website','referral'])}${selection('Currency','currency',['INR','USD','EUR','GBP'])}${aircareQuotation()?field('Requirement / project title','subject','text',true):''}${aircareEnquiry()?'':area(aircareQuotation()?'Bill to':'Billing address','billing_address')+area(aircareQuotation()?'Ship to':'Delivery / shipping address','shipping_address')}</div>${edit&&!aircareEnquiry()?'<button type="button" id="same-address" class="text-button">Use billing address for delivery</button>':''}</fieldset></section>
    ${aircareEnquiry()?`<section class="document-section"><h3>Opportunity details</h3><fieldset ${edit?'':'disabled'}><div class="form-grid">${opportunityFields(d)}${Object.entries(state.enquiryChoices||{}).map(([key,choices])=>`<div><label for="crm-${key}">${key==='sales_channel_source'?'Sales channel - Source':title(key)}</label><select id="crm-${key}" name="crm-${key}"><option value="">Select…</option>${choices.map(value=>`<option value="${esc(value)}" ${d.enquiry_details?.[key]===value?'selected':''}>${esc(value)}</option>`).join('')}</select></div>`).join('')}</div></fieldset></section>`:''}
    ${aircareEnquiry()?'':`    <section class="document-section${aircareQuotation()?' quote-items':''}"><h3>Items & technical requirements</h3>${aircareQuotation()?`<p class="muted small">${usesRates()?'Enter rates per unit. Discount and GST apply to supply and I &amp; C. Client scope is excluded from totals and fulfilment.':'Supply and installation are fixed charges per line. Discount and GST apply to the combined amount.'}</p><div id="line-rows" class="quote-rows"></div>`:`<p class="muted small">${usesRates()?'Enter per-unit supply and I &amp; C rates. Discount and GST apply to both. Client scope is excluded from pricing and order fulfilment. ':aircareQuotation()?'Supply and Installation are amounts added once per item line. Line base = quantity × supply rate + supply + installation. Discount and tax apply to this combined amount. ':''}Enquiries may have zero estimated prices. ${usesRates()?'Included items require a positive rate before quotation submission.':'Quotations and orders require positive prices before submission.'} GST rates are entered per line; freight is listed separately.</p><div class="table-scroll"><table class="line-table${usesRates()?' aircare-lines':''}"><thead><tr><th>Item / specification</th>${usesRates()?'<th>Scope &amp; machine</th>':''}<th>HSN</th><th>Unit</th><th>Quantity</th><th>${aircare()?'Supply Rate':'Unit price'}</th>${usesRates()?'<th>Supply Amount</th><th>I &amp; C Rate</th><th>I &amp; C Amount</th>':pricedExtras()?'<th>Supply</th><th>Installation</th>':''}<th>Discount %</th><th>${usesRates()?'GST':'Tax'} %</th><th>Line total</th><th></th></tr></thead><tbody id="line-rows"></tbody></table></div>`}<div class="pagination"><span id="line-summary"></span><div class="page-controls"><button type="button" id="line-previous" class="secondary">←</button><span id="line-position"></span><button type="button" id="line-next" class="secondary">→</button></div></div>${edit?'<button type="button" id="add-line" class="secondary">+ Add item</button>':''}<div id="line-totals" class="line-totals"></div></section>`}
    ${aircareEnquiry()?'':`    <section class="document-section"><h3>Dates & commercial terms</h3><fieldset ${edit?'':'disabled'}><div class="form-grid">${field('Requested delivery','requested_delivery','date')}${d.kind==='quotation'?field('Quotation valid until','valid_until','date')+'<p class="help">Required before submission. Choose the agreed quotation expiry date, today or later. This is not the delivery date.</p>':''}${d.kind==='sales_order'?field('Promised delivery','delivery_date','date')+field('Customer PO / reference','customer_po')+field('Customer PO date','customer_po_date','date'):''}${field('Freight / other charge (tax-inclusive)','freight_amount','number')}${area('Payment terms','payment_terms')}${area('Delivery terms','delivery_terms')}${area('Warranty terms','warranty_terms')}${hideNotes()?'':area('Notes / special requirements','notes')}</div></fieldset></section>`}${offerFields(edit)}<p id="document-error" class="form-error document-error" role="alert" hidden></p>${edit?'<button class="primary" type="submit" id="save-draft">Save draft</button>':''}</form>
    <section class="document-section"><h3>Attachments</h3><p class="muted small">PDF, PNG or JPEG · 10 MB per file · Up to 20 files. Attachments are accessible only within this manufacturer.</p><div class="attachment-list">${(d.attachments||[]).map(a=>`<a href="${base()+d.id+'/attachments/'+a.id+'/'}">${esc(a.original_name)} · ${Math.ceil(a.size/1024)} KB ↓</a>`).join('')||'<span class="muted small">No attachments.</span>'}</div>${writable()&&d.id&&!['cancelled','superseded'].includes(d.status)?'<div class="inline-actions"><label for="attachment-file">Add supporting document</label><input id="attachment-file" type="file" accept="application/pdf,image/png,image/jpeg"><button id="upload-attachment" class="secondary">Upload attachment</button></div>':edit?'<p class="help">Save the draft before uploading attachments.</p>':''}</section>
    <section class="document-section"><h3>Document history & related documents</h3><div>${(d.related||[]).map(item=>`<button class="table-action" data-related="${item.id}">${esc(item.reference)} · ${title(item.status)} →</button>`).join('')}</div><ol class="history-list">${(d.history||[]).map(h=>`<li><strong>${title(h.action)} · ${title(h.status)}</strong><p>${esc(h.actor__username)} · ${new Date(h.created_at).toLocaleString()}</p>${h.reason?`<p>${esc(h.reason)}</p>`:''}</li>`).join('')||'<li>History starts when the draft is saved.</li>'}</ol></section>`;
    el('back-list').onclick=list;el('print-document')?.addEventListener('click',printDocument);el('download-offer')?.addEventListener('click',()=>openOffer(true));
    el('document-form').addEventListener('submit',async event=>{event.preventDefault();try{await saveDraft();message('Draft saved.');}catch(error){showError(error);}});
    el('same-address')?.addEventListener('click',()=>{el('doc-shipping_address').value=el('doc-billing_address').value;state.dirty=true;});
    el('document-form').addEventListener('input',()=>{state.dirty=true;updateTotals();});
    jQuery('#document-form select').on('change',()=>{state.dirty=true;});
    el('editor').querySelectorAll('[data-action]').forEach(button=>button.onclick=()=>askAction(button.dataset.action));
    el('editor').querySelectorAll('[data-related]').forEach(button=>button.onclick=async()=>{if(await discard())openDocument(button.dataset.related);});
    el('add-line')?.addEventListener('click',()=>{if(state.lines.length>=100){showError(new Error('At most 100 line items are supported.'));return;}const line=freshLine();
      if(usesRates())line.aircare_details={version:1,machine:false,scope:'included',installation_rate:'0.00'};
      state.lines.push(line);state.linePage=Math.ceil(state.lines.length/10);state.dirty=true;renderLines();});
    if(el('line-previous'))el('line-previous').onclick=()=>{state.linePage--;renderLines();};if(el('line-next'))el('line-next').onclick=()=>{state.linePage++;renderLines();};
    el('upload-attachment')?.addEventListener('click',uploadAttachment);if(edit)setupCustomerMaster();enhance(el('editor'));renderLines();emailHistory();executionPanel();
  }
  async function executionPanel(historyPage=1){
    if(state.doc?.kind!=='sales_order'||state.doc.status!=='confirmed')return;
    const doc=state.doc,id=doc.id;let host=el('execution-panel');
    if(!host){host=document.createElement('section');host.id='execution-panel';host.className='document-section';el('editor').append(host);}
    try{
      const [data,history]=await Promise.all([api(base()+id+'/execution/'),api(base()+id+'/service-acceptances/?page='+historyPage)]);
      if(state.doc!==doc||!host.isConnected)return;
      const tenant=encodeURIComponent(state.company.slug),services=data.lines.filter(l=>l.route==='service');
      host.innerHTML=`<h3>Sales execution</h3><p>${data.complete?'All order quantities have customer acceptance.':'Complete each physical delivery and service acceptance to finish this order.'}</p><p><a href="/supply/?manufacturer=${tenant}">Procurement & stock</a> · <a href="/engineering/?manufacturer=${tenant}">Design & BOM</a> · <a href="/production/?manufacturer=${tenant}">Production</a> · <a href="/fulfilment/?manufacturer=${tenant}">Packing</a> · <a href="/shipments/?manufacturer=${tenant}">Dispatch & delivery</a></p><div class="table-scroll"><table><thead><tr><th>Line / route</th><th>Ordered</th><th>Accepted</th><th>Remaining</th><th>Engineering / production</th></tr></thead><tbody>${data.lines.map(l=>`<tr><td>${esc(l.description)}<small>${title(l.route)}</small></td><td>${esc(l.quantity)} ${esc(l.unit)}</td><td>${esc(l.accepted)}</td><td>${esc(l.remaining)}</td><td>${[...l.engineering.map(p=>`<a href="/engineering/?manufacturer=${tenant}&package=${p.id}">${esc(p.reference)}</a> (${title(p.status)})`),...l.production.map(j=>`<a href="/production/?manufacturer=${tenant}&job=${j.id}">${esc(j.reference)}</a> (${title(j.status)})`)].join('<br>')||'—'}</td></tr>`).join('')}</tbody></table></div><h4>Service acceptance history</h4><div class="table-scroll"><table><thead><tr><th>Reference / actor</th><th>Service line</th><th>Quantity</th><th>Customer / evidence</th></tr></thead><tbody>${history.results.map(r=>`<tr><td>#${r.id} · ${esc(r.reference)}${r.reversal_of?' (reversal of #'+r.reversal_of+')':''}<small>${esc(r.actor)} · ${esc(new Date(r.occurred_at).toLocaleString())}</small></td><td>${esc(data.lines.find(l=>l.id===r.order_line)?.description||r.order_line)}</td><td>${esc(r.quantity)}</td><td>${esc(r.customer_name)}<br><a href="${base()+id+'/service-acceptances/'+r.id+'/evidence/'}">${esc(r.original_name)}</a><p>${esc(r.notes)}</p></td></tr>`).join('')||'<tr><td colspan="4">No service acceptances recorded.</td></tr>'}</tbody></table></div><div class="pagination"><span>${history.count} records · Page ${history.page} of ${history.pages}</span><button type="button" class="secondary" id="service-prev" ${history.page<=1?'disabled':''}>Previous</button><button type="button" class="secondary" id="service-next" ${history.page>=history.pages?'disabled':''}>Next</button></div>${writable()&&services.length?`<form id="service-form"><h4>Record customer service acceptance / correction</h4><p>Record actual completed work and customer evidence. A correction reverses one acceptance in full and reopens the remaining quantity.</p><div class="form-grid"><div><label for="service-line">Service line</label><select id="service-line" required>${services.map(l=>`<option value="${l.id}">${esc(l.description)} — ${esc(l.remaining)} remaining</option>`).join('')}</select></div><div><label for="service-reversal">Reverse acceptance ID (optional)</label><input id="service-reversal" type="number" min="1" step="1"></div><div><label for="service-quantity">Quantity</label><input id="service-quantity" type="number" min="0.001" step="0.001" required></div><div><label for="service-time">Acceptance / correction time</label><input id="service-time" type="datetime-local" required></div><div><label for="service-customer">Customer representative</label><input id="service-customer" maxlength="200" required></div><div><label for="service-reference">Customer reference</label><input id="service-reference" maxlength="150" required></div><div><label for="service-notes">Completion / correction reason</label><textarea id="service-notes" minlength="10" maxlength="4000" required></textarea></div><div><label for="service-file">Customer evidence (PDF, PNG, JPEG)</label><input id="service-file" type="file" accept="application/pdf,image/png,image/jpeg" required></div></div><button class="primary" id="service-save">Record acceptance</button></form>`:''}`;
      el('service-prev').onclick=()=>executionPanel(history.page-1);el('service-next').onclick=()=>executionPanel(history.page+1);
      if(el('service-form')){
        const requestId=crypto.randomUUID();
        el('service-form').onsubmit=async event=>{event.preventDefault();const button=el('service-save');button.disabled=true;try{
          const body=new FormData();body.append('client_request_id',requestId);body.append('order_line',el('service-line').value);body.append('quantity',el('service-quantity').value);body.append('occurred_at',new Date(el('service-time').value).toISOString());body.append('customer_name',el('service-customer').value);body.append('reference',el('service-reference').value);body.append('notes',el('service-notes').value);body.append('file',el('service-file').files[0]);if(el('service-reversal').value)body.append('reversal_of',el('service-reversal').value);
          await api(base()+id+'/service-acceptances/',{method:'POST',body});message('Service acceptance recorded with customer evidence.');await executionPanel();
        }catch(error){showError(error);button.disabled=false;}};
        enhance(host);
      }
    }catch(error){if(host.isConnected)host.textContent=error.message;}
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
  // An empty line list starts a new rate-based offer. Existing fixed-charge offers keep their basis.
  const usesRates=()=>aircare()&&(!state.lines.length||Boolean(state.lines[0].aircare_details));
  function quotationItem(line,index,edit,input,{master,route,unit,spec,remove}){
    const info=line.aircare_details;
    const totals=lineTotal(line);
    const field=(caption,control)=>`<label>${caption}${control}</label>`;
    const amount=(label,id,value)=>`<div class="quote-amount">${label}<output id="${id}-${index}">${money(value)}</output></div>`;
    const priceFields=info?`
      ${amount('Supply Amount','supply',Number(totals.parts[0].base)/100)}
      ${field('I &amp; C Rate',`<input aria-label="I &amp; C Rate item ${index+1}" type="number" min="0" step="0.01" data-index="${index}" data-detail="installation_rate" value="${esc(info.installation_rate)}" ${edit?'':'disabled'}>`)}
      ${amount('I &amp; C Amount','ic',Number(totals.parts[1].base)/100)}`:
      field('Supply (fixed)',input('supply'))+field('Installation (fixed)',input('installation'));
    return `<article class="quote-item">
      <header><strong>Item ${index+1}</strong>${master}${line.item?`<small>Master #${esc(line.item)}</small>`:''}${remove}</header>
      <div class="quote-fields quote-product">
        ${field('Description *',input('description','text'))}${field('Specifications',spec)}${route}
        ${info?rateFields(line,index,edit,true):''}
      </div>
      <div class="quote-fields quote-details">
        ${info?.machine?machineFields(line,index,edit):''}
        ${field('HSN / SAC',input('hsn_code','text'))}${field('Unit',unit)}${field('Quantity',input('quantity','number','0.001'))}
      </div>
      ${info?.scope==='client'?'<p class="quote-external">Client Scope or Extra at actual</p>':`
      <div class="quote-fields quote-prices">
        ${field('Supply Rate',input('unit_price'))}${priceFields}
        ${field('Discount %',input('discount_percent'))}${field('GST %',input('tax_percent'))}
        ${amount('Line total','line-total',totals.total)}
      </div>`}
    </article>`;
  }
  function machineFields(line,index,editableLine){
    const info=line.aircare_details;
    return ['model','cmh','flow'].map(key=>`<label>${key==='cmh'?'CMH':title(key)}<input data-index="${index}" data-detail="${key}" maxlength="${key==='model'?100:60}" value="${esc(info[key])}" ${editableLine?'':'disabled'}></label>`).join('');
  }
  function rateFields(line,index,editableLine,compact=false){
    const info=line.aircare_details;
    const select=(key,label,choices)=>`<label>${label}<select data-index="${index}" data-detail="${key}" ${editableLine?'':'disabled'}>${choices.map(([v,text])=>`<option value="${v}" ${String(info[key])===v?'selected':''}>${text}</option>`).join('')}</select></label>`;
    const choices=`${select('scope','Pricing scope',[['included','Included in quotation'],['client','Client Scope or Extra at actual']])}
      ${select('machine','Item type',[['false','Other item'],['true','Machine']])}
`;
    return compact?choices:`<td>${choices}${info.machine?machineFields(line,index,editableLine):''}</td>`;
  }
  // Round non-negative values in integer paise at the same steps as Decimal ROUND_HALF_UP.
  function rateTotals(line){
    const info=line.aircare_details;
    const scaled=(value,digits=2)=>{
      const [whole,fraction='']=String(value||0).split('.');
      if(!/^\d*$/.test(whole+fraction))return 0n;
      return BigInt(whole+fraction.padEnd(digits,'0').slice(0,digits));
    };
    const qty=scaled(line.quantity,3);
    const percent=(value,rate)=>(value*scaled(rate)+5000n)/10000n;
    const parts=[line.unit_price,info.installation_rate].map(rate=>{
      const base=info.scope==='client'?0n:(qty*scaled(rate)+500n)/1000n;
      const discount=percent(base,line.discount_percent),basic=base-discount,tax=percent(basic,line.tax_percent);
      return {base,discount,basic,tax,total:basic+tax};
    });
    return {parts,total:Number(parts[0].total+parts[1].total)/100};
  }
  function rateSummary(){
    const host=el('line-totals'),rows=state.lines.filter(l=>l.aircare_details.scope==='included').map(l=>({gst:Number(l.tax_percent),...rateTotals(l)}));
    const cell=value=>money(Number(value)/100);
    const row=(label,key,group=rows)=>{
      const [a,b]=[0,1].map(i=>group.reduce((sum,r)=>sum+r.parts[i][key],0n));
      return `<tr><td>${label}</td><td>${cell(a)}</td><td>${cell(b)}</td><td>${cell(a+b)}</td></tr>`;
    };
    const taxes=[...new Set(rows.map(r=>r.gst))].sort((a,b)=>a-b).map(rate=>row(`GST @ ${rate}%`,'tax',rows.filter(r=>r.gst===rate))).join('');
    const freight=Number(el('doc-freight_amount')?.value??state.doc.freight_amount??0);
    const total=rows.reduce((sum,r)=>sum+r.parts[0].total+r.parts[1].total,0n);
    host.classList.add('aircare-summary');
    host.innerHTML=`<table><thead><tr><th>Pricing</th><th>Supply</th><th>Installation &amp; Commissioning</th><th>Total</th></tr></thead><tbody>
      ${row('Gross amount','base')}${row('Discount','discount')}${row('Basic amount','basic')}${taxes}${row('Amount with GST','total')}
      <tr><td colspan="3">Freight / other charge</td><td>${money(freight)}</td></tr>
      <tr><td colspan="3">Total including GST</td><td>${money(Number(total)/100+freight)}</td></tr></tbody></table>`;
  }
  function lineTotal(line){if(usesRates())return rateTotals(line);if(!state.dirty&&line.base_amount!==undefined)return {base:Number(line.base_amount),discount:Number(line.discount_amount),tax:Number(line.tax_amount),total:Number(line.total_amount)};const base=Math.round((Number(line.quantity||0)*Number(line.unit_price||0)+(pricedExtras()?Number(line.supply||0)+Number(line.installation||0):0))*100)/100;const discount=Math.round(base*Number(line.discount_percent||0))/100;const tax=Math.round((base-discount)*Number(line.tax_percent||0))/100;return {base,discount,tax,total:base-discount+tax};}
  function extraSummary(lines){if(!pricedExtras())return '';return ['supply','installation'].map(key=>`<p><span>${title(key)} (included in subtotal)</span><span>${money(lines.reduce((sum,line)=>sum+Number(line[key]||0),0))}</span></p>`).join('');}
  function updateTotals(){if(!el('line-totals'))return;if(usesRates())return rateSummary();let base=0,discount=0,tax=0;for(const line of state.lines){const t=lineTotal(line);base+=t.base;discount+=t.discount;tax+=t.tax;}const freight=Number(el('doc-freight_amount')?.value??state.doc.freight_amount??0);if(!state.dirty&&state.doc.id){base=Number(state.doc.subtotal);discount=Number(state.doc.discount_amount);tax=Number(state.doc.tax_amount);}el('line-totals').innerHTML=`${extraSummary(state.lines)}<p><span>Subtotal</span><span>${money(base)}</span></p><p><span>Discount</span><span>− ${money(discount)}</span></p><p><span>Tax</span><span>${money(tax)}</span></p><p><span>Freight / other charge</span><span>${money(freight)}</span></p><p class="grand-total"><span>Total</span><span>${money(base-discount+tax+freight)}</span></p><small class="muted">Final amounts are calculated and validated by the server when saved.</small>`;}
  function renderLines(){if(aircareEnquiry())return;const editableLine=editable(),pages=Math.max(1,Math.ceil(state.lines.length/10));state.linePage=Math.max(1,Math.min(state.linePage,pages));
    jQuery('#line-rows select.select2-hidden-accessible').select2('destroy');
    el('line-rows').innerHTML=state.lines.slice((state.linePage-1)*10,state.linePage*10).map((line,offset)=>{const index=(state.linePage-1)*10+offset;const external=usesRates()&&line.aircare_details.scope==='client';const input=(key,type='number',step='0.01')=>`<input aria-label="${aircare()&&key==='unit_price'?'Supply Rate':title(key)} item ${index+1}" data-index="${index}" data-field="${key}" type="${type}" ${type==='number'?`min="0" step="${step}"`:''} value="${esc(line[key])}" ${editableLine?'':'disabled'} ${key==='description'?'required maxlength="1000"':''}>`;
      const master=editableLine?`<details class="master-copy"><summary>Copy from master</summary><label for="item-master-${index}">Find master item ${index+1}</label><select id="item-master-${index}" data-master-index="${index}" aria-label="Find master item ${index+1}"><option></option></select><button type="button" class="table-action" data-copy-master="${index}" disabled>Copy item details</button><small>${esc(line._masterCopy||'Copies name, specifications, HSN, unit and tax. Quantity, price and discount stay as entered. Review the unit; no conversion is performed.')}</small></details>`:'';
      const route=`<label>Fulfilment route<select data-index="${index}" data-field="fulfilment_route" aria-label="Fulfilment route item ${index+1}" ${editableLine?'':'disabled'}>${[['manufactured','Manufacture'],['purchased','Purchased / resale'],['service','Service']].map(([value,label])=>`<option value="${value}" ${(line.fulfilment_route||'manufactured')===value?'selected':''}>${label}</option>`).join('')}</select></label>`;
      const unit=`<select data-index="${index}" data-field="unit" aria-label="Unit item ${index+1}" ${editableLine?'':'disabled'}>${['NOS','SET','KG','G','TON','M','MM','M2','M3','L','SQM',...(aircare()?['Sqft']:[]),'LITRE','HOUR'].map(unit=>`<option ${line.unit===unit?'selected':''}>${unit}</option>`).join('')}</select>`;
      const spec=`<textarea rows="1" aria-label="Specifications item ${index+1}" data-index="${index}" data-field="specifications" placeholder="Technical specifications" maxlength="4000" ${editableLine?'':'disabled'}>${esc(line.specifications)}</textarea>`;
      const remove=editableLine?`<button type="button" class="table-action" data-remove="${index}" aria-label="Remove item ${index+1}">×</button>`:'';
      if(aircareQuotation())return quotationItem(line,index,editableLine,input,{master,route,unit,spec,remove});
      return `<tr><td>${master}${route}<small>Master ${esc(line.item??line.item_id??'not linked; use Copy from master')}</small>${input('description','text')}${spec}</td>${usesRates()?rateFields(line,index,editableLine):''}<td>${input('hsn_code','text')}</td><td>${unit}</td><td>${input('quantity','number','0.001')}</td>${external?'<td colspan="6">Client Scope or Extra at actual</td>':`<td>${input('unit_price')}</td>${usesRates()?`<td id="supply-${index}">${money(Number(rateTotals(line).parts[0].base)/100)}</td><td><input aria-label="I &amp; C Rate item ${index+1}" type="number" min="0" step="0.01" data-index="${index}" data-detail="installation_rate" value="${esc(line.aircare_details.installation_rate)}" ${editableLine?'':'disabled'}></td><td id="ic-${index}">${money(Number(rateTotals(line).parts[1].base)/100)}</td>`:pricedExtras()?`<td>${input('supply')}</td><td>${input('installation')}</td>`:''}<td>${input('discount_percent')}</td><td>${input('tax_percent')}</td>`}<td id="line-total-${index}">${money(lineTotal(line).total)}</td><td>${remove}</td></tr>`;}).join('');
    const update=target=>{const {field,detail}=target.dataset;if(!field&&!detail)return;
      const index=Number(target.dataset.index),line=state.lines[index];state.dirty=true;
      if(detail){
        line.aircare_details[detail]=detail==='machine'?target.value==='true':target.value;
        if(['scope','machine'].includes(detail)){
          // Allow Select2 to finish the change before replacing its controls.
          const doc=state.doc;
          setTimeout(()=>{if(state.doc===doc&&target.isConnected)renderLines();},0);
          return;
        }
      }else line[field]=target.value;
      if(usesRates()&&el('supply-'+index)){
        const {parts}=rateTotals(line);
        el('supply-'+index).textContent=money(Number(parts[0].base)/100);
        el('ic-'+index).textContent=money(Number(parts[1].base)/100);
      }
      const total=el('line-total-'+index);
      if(total)total.textContent=money(lineTotal(line).total);updateTotals();};
    el('line-rows').oninput=event=>update(event.target);jQuery('#line-rows select').on('change',event=>update(event.target));
    el('line-rows').querySelectorAll('[data-remove]').forEach(button=>button.onclick=()=>{if(state.lines.length===1&&!aircareEnquiry()){showError(new Error('Keep at least one line item.'));return;}state.lines.splice(Number(button.dataset.remove),1);state.dirty=true;renderLines();});
    el('line-previous').disabled=state.linePage<=1;el('line-next').disabled=state.linePage>=pages;el('line-summary').textContent=`${state.lines.length} item${aircareQuotation()&&state.lines.length===1?'':'s'}`;el('line-position').textContent=`Page ${state.linePage} of ${pages}`;if(editableLine)setupItemMasters();enhance(el('line-rows'));updateTotals();
  }
  async function saveDraft(){
    const missing=aircareEnquiry()?-1:state.lines.findIndex(line=>!String(line.description||'').trim());if(missing>=0){state.linePage=Math.floor(missing/10)+1;renderLines();focusField(el('line-rows').querySelector(`[data-index="${missing}"][data-field="description"]`));throw new Error(`Enter the description for item ${missing+1}.`);}
    const form=el('document-form');if(!form.checkValidity())throw new Error('Complete the required customer and document fields.');
    const values=Object.fromEntries(new FormData(form));if(aircareQuotation()){values.quotation_details=Object.fromEntries(Object.keys(state.offerDefaults||{}).map(key=>[key,values['offer-'+key]??state.doc.quotation_details?.[key]??state.offerDefaults[key]]));for(const key of Object.keys(values))if(key.startsWith('offer-'))delete values[key];}if(hideNotes())values.notes=state.doc.notes||'';if(aircareEnquiry()){values.enquiry_details=Object.fromEntries(Object.keys({...state.enquiryChoices,...state.extraFields}).map(key=>[key,values['crm-'+key]||'']));for(const key of Object.keys(values))if(key.startsWith('crm-'))delete values[key];for(const key of ['customer_gstin','billing_address','shipping_address','enquiry_channel','requested_delivery','valid_until','delivery_date','customer_po_date','freight_amount','payment_terms','delivery_terms','warranty_terms'])values[key]=state.doc[key]??(['requested_delivery','valid_until','delivery_date','customer_po_date'].includes(key)?null:key==='freight_amount'?'0':'');}for(const key of ['requested_delivery','valid_until','delivery_date','customer_po_date'])if(!values[key])values[key]=null;
    for(const line of state.lines)for(const key of ['supply','installation'])if(line[key]==='')line[key]=null;
    values.items=state.lines.map(line=>Object.fromEntries(lineKeys.map(key=>[key,line[key]??(['item','supply','installation'].includes(key)?null:key==='fulfilment_route'?'manufactured':'')])));values.freight_amount=values.freight_amount||'0';
    if(usesRates())values.items.forEach((item,i)=>{
      const info=state.lines[i].aircare_details;
      item.aircare_details={...info,installation_rate:info.installation_rate||'0'};
      for(const key of ['unit_price','discount_percent','tax_percent'])item[key]=item[key]||'0';
    });
    values.version=state.doc.version;values.kind=state.doc.kind;
    const button=el('save-draft');if(button)button.disabled=true;
    try{if(state.doc.id)delete values.kind;const saved=await api(base()+(state.doc.id?state.doc.id+'/':''),{method:state.doc.id?'PATCH':'POST',body:JSON.stringify(values)});state.doc=saved;state.lines=saved.items.map(item=>({...item}));state.dirty=false;renderEditor();return saved;}finally{if(button)button.disabled=false;}
  }
  const explanations={delete:'Delete this unused draft enquiry from the active register. Its reference, attachments and audit history are retained. You can restore it using the Deleted status filter. Enter a reason of at least 10 characters.',restore:'Restore this deleted enquiry to draft under its original reference. Enter a reason of at least 10 characters.',withdraw:'Explain the correction needed. This returns the document to draft and requires a fresh review and approval.',submit:'Validate this draft and send it for internal review. The submitted document becomes read-only.',qualify:'Confirm the requirements are understood and this enquiry is ready for quotation.',approve:'Record internal approval. Pricing and terms remain locked after approval.',issue:'Record that this quotation was shared with the customer. This records external delivery; it does not send an email automatically.',accept:'Record the customer’s acceptance. Enter the acceptance email, PO or other reference below.',decline:'Record why the customer declined this quotation.',confirm:'Confirm the customer PO, delivery commitment and approved order. This creates the linked manufacturing tracker.',convert:'Create a linked draft from the current approved source. Existing conversions will be reused.',revise:'Create a new quotation draft and preserve this version as superseded. Customer approval must be obtained again.',cancel:'Explain why the document is being cancelled. Documents with active downstream records cannot be cancelled.',reject:'Explain what must be corrected before this document can proceed.',reopen:'Explain why this rejected document is being reopened as a draft.'};
  async function askAction(action){if(action==='send_email'){await emailQuotation();return;}try{if(editable()&&state.dirty&&action!=='delete')await saveDraft();if(action==='submit'&&state.doc.kind==='quotation'&&(!state.doc.valid_until||state.doc.valid_until<date())){showError(new Error('Choose Quotation valid until (today or a future date), save the draft, then submit for review.'));focusField(el('doc-valid_until'));return;}state.action=action;el('action-title').textContent=title(action);el('action-description').textContent=explanations[action];el('action-reason').value='';el('action-reason').required=['cancel','reject','decline','reopen','accept','withdraw','delete','restore'].includes(action);el('action-reason').minLength=['delete','restore'].includes(action)?10:0;el('action-error').hidden=true;el('action-dialog').showModal();}catch(error){showError(error);}}
  el('action-form').onsubmit=async event=>{event.preventDefault();const button=el('confirm-action');button.disabled=true;try{if(state.action==='delete'){const result=await api(base()+state.doc.id+'/',{method:'DELETE',body:JSON.stringify({version:state.doc.version,reason:el('action-reason').value})});el('action-dialog').close();state.dirty=false;state.doc=null;el('editor').hidden=true;el('list-panel').hidden=false;await loadList();message(result.detail);return;}const result=await api(base()+state.doc.id+'/actions/',{method:'POST',body:JSON.stringify({action:state.action,version:state.doc.version,reason:el('action-reason').value})});el('action-dialog').close();state.doc=result;state.lines=result.items.map(item=>({...item}));state.dirty=false;renderEditor();message('Document updated successfully.');}catch(error){showError(error);}finally{button.disabled=false;}};
  for(const id of ['close-action','cancel-action'])el(id).onclick=()=>el('action-dialog').close();
  async function uploadAttachment(){const button=el('upload-attachment');if(button)button.disabled=true;try{const file=el('attachment-file').files[0];if(!file)throw new Error('Choose a file first.');if(file.size>10*1024*1024)throw new Error('File must be 10 MB or smaller.');if(state.dirty)await saveDraft();const body=new FormData();body.append('file',file);state.doc=await api(base()+state.doc.id+'/attachments/',{method:'POST',body});state.lines=state.doc.items.map(item=>({...item,item:item.item_id??item.item??null}));renderEditor();message('Attachment uploaded.');}catch(error){showError(error);}finally{if(button)button.disabled=false;}}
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
  function openOffer(download=false){
    if(state.dirty){message('Save your draft before printing or downloading.');return;}
    window.open(base()+state.doc.id+'/offer.pdf'+(download?'?download=1':''),'_blank','noopener');
  }
  function printDocument(){
    if(state.dirty){message('Save your draft before printing.');return;}if(aircareQuotation()){openOffer();return;}const d=state.doc,c=state.company;
    if(aircareEnquiry()){el('print-area').innerHTML=`<h1>${esc(c.name)} · Enquiry ${esc(d.reference)}</h1><h2>${esc(d.subject)}</h2><p>${esc(d.customer_name)} · ${esc(d.contact_person)}<br>${esc(d.customer_email)} ${esc(d.customer_phone)}</p>${Object.entries(d.enquiry_details||{}).map(([key,value])=>`<p><strong>${title(key)}</strong>: ${esc(value)}</p>`).join('')}<table><thead><tr><th>Item</th><th>Specifications</th><th>Quantity</th><th>Unit</th></tr></thead><tbody>${d.items.map(i=>`<tr><td>${esc(i.description)}</td><td>${esc(i.specifications)}</td><td>${esc(i.quantity)}</td><td>${esc(i.unit)}</td></tr>`).join('')}</tbody></table>`;window.print();return;}
    el('print-area').innerHTML=`<div class="print-header"><div>${c.logo_url?`<img src="${esc(c.logo_url)}" alt="${esc(c.name)}">`:''}<h1>${esc(c.legal_name||c.name)}</h1><p>${esc(c.address)}<br>${esc(c.contact_email)} ${esc(c.contact_phone)}<br>${c.gstin?'GSTIN: '+esc(c.gstin):''}</p></div><div><h2>${title(d.kind)}</h2><strong>${esc(d.reference)}</strong><p>${esc(d.document_date)} · Revision ${d.revision_number}<br>Status: ${title(d.status)}</p>${!['issued','accepted','confirmed'].includes(d.status)?'<span class="draft-watermark">NOT A CONFIRMED DOCUMENT</span>':''}</div></div><div class="print-columns"><div><strong>Bill to</strong><p>${esc(d.customer_name)}<br>${esc(d.billing_address)}<br>${esc(d.customer_gstin)}<br>${esc(d.customer_email)} ${esc(d.customer_phone)}</p></div><div><strong>${aircareQuotation()?'Ship to':'Deliver to'}</strong><p>${esc(d.shipping_address)}</p><p>Customer PO: ${esc(d.customer_po||'—')}<br>Delivery: ${esc(d.delivery_date||d.requested_delivery||'—')}<br>Valid until: ${esc(d.valid_until||'—')}</p></div></div><h3>${esc(d.subject)}</h3><table><thead><tr><th>Item / specification</th><th>HSN</th><th>Qty / unit</th>${usesRates()?'<th>Supply Rate</th><th>I &amp; C Rate</th>':'<th>Rate</th>'}${pricedExtras()?'<th>Supply</th><th>Installation</th>':''}<th>Discount %</th><th>Tax %</th><th>Total</th></tr></thead><tbody>${d.items.map(item=>`<tr><td>${esc(item.description)}<br><small>${esc(item.specifications)}</small></td><td>${esc(item.hsn_code)}</td><td>${esc(item.quantity)} ${esc(item.unit)}</td><td>${money(item.unit_price)}</td>${usesRates()?`<td>${money(item.aircare_details.installation_rate)}</td>`:''}${pricedExtras()?`<td>${esc(item.supply)}</td><td>${esc(item.installation)}</td>`:''}<td>${esc(item.discount_percent)}</td><td>${esc(item.tax_percent)}</td><td>${money(item.total_amount)}</td></tr>`).join('')}</tbody></table><div class="line-totals">${extraSummary(d.items)}<p>Subtotal <span>${money(d.subtotal)}</span></p><p>Discount <span>${money(d.discount_amount)}</span></p><p>Tax <span>${money(d.tax_amount)}</span></p><p>Freight / other charge <span>${money(d.freight_amount)}</span></p><p class="grand-total">Total <span>${money(d.total_amount)}</span></p></div>${['payment_terms','delivery_terms','warranty_terms','notes'].map(key=>d[key]&&!(key==='notes'&&hideNotes())?`<h3>${title(key)}</h3><p>${esc(d[key])}</p>`:'').join('')}`;
    window.print();
  }
  el('new-enquiry').onclick=async()=>{if(!await discard())return;state.doc={kind:'enquiry',status:'draft',version:0,document_date:date(),currency:'INR',enquiry_channel:'direct',freight_amount:'0'};state.lines=aircareEnquiry()?[]:[freshLine()];state.linePage=1;state.dirty=false;renderEditor();};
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
