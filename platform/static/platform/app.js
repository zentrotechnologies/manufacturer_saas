'use strict';
(() => {
  const $id = id => document.getElementById(id);
  const state = {context: null, view: 'overview', tenant: null, page: 1, pages: 1, rows: [], role: '', load: 0};
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const csrf = () => document.cookie.split('; ').find(c => c.startsWith('csrftoken='))?.split('=')[1] || '';
  let toastTimer, formHandler;

  function errorText(data) {
    if (typeof data === 'string') return data;
    if (Array.isArray(data)) return data.map(errorText).join('\n');
    return Object.entries(data).map(([key, value]) => `${key === 'detail' ? '' : key + ': '}${errorText(value)}`).join('\n');
  }
  async function api(url, options = {}) {
    const response = await fetch(url, {credentials: 'same-origin', ...options,
      headers: {...(options.body instanceof FormData ? {} : {'Content-Type': 'application/json'}), 'X-CSRFToken': csrf(), ...options.headers}});
    const data = await response.json().catch(() => ({detail: 'Request failed. Refresh the page and try again.'}));
    if (!response.ok) {
      if (response.status === 401) location.assign(manufacturerSignInURL((state.platform || state.context?.platform_admin || state.ctx?.platform_admin) ? null : (state.tenant?.slug || state.company?.slug)));
      throw new Error(errorText(data.errors || data));
    }
    return data.response ? data.data : data;
  }
  function toast(message) {
    clearTimeout(toastTimer); $id('toast').textContent = message; $id('toast').hidden = false;
    toastTimer = setTimeout(() => { $id('toast').hidden = true; }, 4500);
  }
  function notice(message = '') { $id('notice').textContent = message; $id('notice').hidden = !message; }
  function enhance(root = document) {
    if (!window.jQuery?.fn.select2) { notice('Searchable dropdown assets could not load. Refresh this page.'); return; }
    root.querySelectorAll('select:not([data-remote])').forEach(select => {
      if (!jQuery(select).hasClass('select2-hidden-accessible')) jQuery(select).select2({width: '100%', dropdownParent: jQuery(select.closest('dialog') || document.body)});
    });
  }
  function remoteSelect(select, url, label, initial) {
    if (initial) select.add(new Option(initial.text, initial.id, true, true));
    jQuery(select).select2({width: '100%', dropdownParent: jQuery(select.closest('dialog') || document.body),
      placeholder: select.name === 'workflow' ? 'Choose a workflow' : select.name === 'user' ? 'Choose an existing account' : 'Choose a manufacturer', ajax: {url, delay: 250, dataType: 'json',
        data: params => ({search: params.term || '', page: params.page || 1, page_size: 10}),
        processResults: payload => { const data = payload.data; return {results: data.results.map(label), pagination: {more: data.page < data.pages}}; }}});
  }
  function showDialog(title, html, handler, saveLabel = 'Save') {
    const dialog = $id('record-dialog');
    if (dialog.open) dialog.close();
    $id('dialog-fields').querySelectorAll('select.select2-hidden-accessible').forEach(s => jQuery(s).select2('destroy'));
    $id('record-form').reset(); $id('dialog-title').textContent = title;
    $id('dialog-fields').innerHTML = html; $id('form-error').hidden = true;
    $id('save-record').hidden = !handler; $id('save-record').textContent = saveLabel;
    formHandler = handler; dialog.showModal(); enhance(dialog);
  }
  $id('record-form').addEventListener('submit', async event => {
    event.preventDefault(); if (!formHandler) return;
    const button = $id('save-record'); const label = button.textContent;
    button.disabled = true; button.textContent = 'Saving…'; $id('form-error').hidden = true;
    try { await formHandler(Object.fromEntries(new FormData(event.target))); $id('record-dialog').close(); await Promise.all([loadTable(), loadStats()]); }
    catch (error) { $id('form-error').textContent = error.message; $id('form-error').hidden = false; }
    finally { button.disabled = false; button.textContent = label; }
  });
  document.querySelectorAll('.close-dialog').forEach(button => button.addEventListener('click', () => $id('record-dialog').close()));
  const field = (label, name, placeholder = '', type = 'text', required = true, value = '', max = '') =>
    `<div><label for="field-${name}">${escape(label)}</label><input id="field-${name}" name="${name}" type="${type}" placeholder="${escape(placeholder)}" ${required ? 'required' : ''} ${max ? `maxlength="${max}"` : ''} value="${escape(value)}" ${type === 'password' ? 'autocomplete="new-password"' : ''}></div>`;
  const select = (label, name, options) => `<div><label for="field-${name}">${escape(label)}</label><select id="field-${name}" name="${name}" required>${options}</select></div>`;
  const accountFields = () => field('Full name', 'first_name', 'Administrator name', 'text', true, '', 150) +
    field('Username', 'username', 'Unique sign-in username', 'text', true, '', 150) +
    field('Email address', 'email', 'admin@company.com', 'email') +
    field('Password', 'password', 'Choose a strong password', 'password');

  function profileFields(item = {}) {
    return field('Legal company name', 'legal_name', 'Registered company name', 'text', false, item?.legal_name, 200) +
      field('Contact email', 'contact_email', 'office@company.com', 'email', false, item?.contact_email) +
      field('Contact phone', 'contact_phone', '+91 …', 'tel', false, item?.contact_phone, 25) +
      field('GSTIN', 'gstin', '15-character GST registration', 'text', false, item?.gstin, 15) +
      field('Brand tagline', 'brand_tagline', 'Your manufacturing workspace', 'text', false, item?.brand_tagline, 120) +
      field('Primary brand colour', 'primary_color', '', 'color', true, item?.primary_color || '#087f74') +
      `<div class="wide"><label for="field-address">Company address</label><textarea id="field-address" name="address" maxlength="2000">${escape(item?.address)}</textarea></div>` +
      '<div class="wide"><label for="field-logo">Company logo</label><input id="field-logo" name="logo" type="file" accept="image/png,image/jpeg,image/webp"><p class="help">PNG, JPEG or WebP · Up to 2 MB · 32–4096 pixels per side. Transparent PNG works best. Leave empty to keep the current logo.</p></div>';
  }
  async function renderProfile() {
    if (!state.tenant) { $id('profile-section').textContent = 'Choose a manufacturer first.'; return; }
    const source = {load: state.load, slug: state.tenant.slug};
    try {
      const tenant = await api(`/api/workspace/${state.tenant.slug}/profile/`);
      if (source.load !== state.load || state.view !== 'settings' || state.tenant?.slug !== source.slug) return;
      state.tenant = tenant;
      $id('profile-section').innerHTML = `<form id="company-form" class="company-form"><div class="profile-header"><div><span class="eyebrow">${escape(tenant.name)}</span><h2>Company identity & branding</h2><p class="muted">Your employees will see this identity across their workspace.</p></div>${state.context.platform_admin ? '<div><label for="profile-tenant">Manufacturer</label><select id="profile-tenant" data-remote></select></div>' : ''}</div><div class="branding-preview"><div class="preview-logo" id="logo-preview"></div><div><strong id="preview-name">${escape(tenant.name)}</strong><p id="preview-tagline">${escape(tenant.brand_tagline || 'Manufacturing workspace')}</p><span id="preview-button" class="primary">Your brand colour</span></div></div><div class="form-grid">${field('Display company name','name','','text',true,tenant.name,200)}${field('Industry','industry','','text',true,tenant.industry,100)}${field('Website','website','https://example.com','url',false,tenant.website)}${profileFields(tenant)}</div><div class="brand-link"><strong>Company login page</strong><p><a href="${escape(tenant.login_url)}" target="_blank" rel="noopener">${escape(location.origin + tenant.login_url)} ↗</a></p><p class="help">Share this link with your team for a branded sign-in experience.</p></div><p id="company-error" class="form-error" role="alert" hidden></p><div class="dialog-actions">${tenant.logo_url ? '<button type="button" id="remove-logo" class="secondary">Remove logo</button>' : ''}<button type="submit" class="primary">Save company profile</button></div></form>`;
      function previewLogo(src) {
        const box = $id('logo-preview'); box.replaceChildren();
        if (src) { const image = new Image(); image.src = src; image.alt = `${tenant.name} logo preview`; box.append(image); }
        else box.textContent = tenant.name.slice(0,2).toUpperCase();
      }
      previewLogo(tenant.logo_url ? tenant.logo_url + '?t=' + Date.now() : '');
      if (state.context.platform_admin) {
        remoteSelect($id('profile-tenant'), '/api/workspace/manufacturers/', m => ({id:m.slug,text:m.name,manufacturer:m}), {id:tenant.slug,text:tenant.name});
        jQuery('#profile-tenant').on('select2:select', event => { state.tenant = event.params.data.manufacturer; renderView(); });
      }
      const form = $id('company-form');
      if(!grant('settings','manage')){for(const control of form.querySelectorAll('input,select,textarea,button'))control.disabled=true;return;}
      form.elements.name.addEventListener('input', () => { $id('preview-name').textContent = form.elements.name.value; });
      form.elements.brand_tagline.addEventListener('input', () => { $id('preview-tagline').textContent = form.elements.brand_tagline.value; });
      form.elements.primary_color.addEventListener('input', () => { window.applyBrandPalette($id('preview-button'), form.elements.primary_color.value); });
      window.applyBrandPalette($id('preview-button'), tenant.primary_color);
      let previewObject;
      form.elements.logo.addEventListener('change', () => {
        if (previewObject) URL.revokeObjectURL(previewObject);
        const file = form.elements.logo.files[0];
        if (file && file.size <= 2 * 1024 * 1024 && ['image/png','image/jpeg','image/webp'].includes(file.type)) {
          previewObject = URL.createObjectURL(file); previewLogo(previewObject);
        } else if (file) { form.elements.logo.value = ''; toast('Choose a PNG, JPEG or WebP image up to 2 MB.'); }
      });
      const refreshBrand = updated => {
        state.tenant = updated;
        const member = state.context.memberships.find(m => m.manufacturer.slug === updated.slug);
        if (member) member.manufacturer = updated;
        if (!state.context.platform_admin) { applyManufacturerBrand(updated); $id('workspace-name').textContent = updated.name; }
      };
      form.addEventListener('submit', async event => {
        event.preventDefault(); const button = form.querySelector('[type=submit]'); button.disabled = true; $id('company-error').hidden = true;
        try {
          const values = new FormData(form);
          if (!values.get('logo')?.size) values.delete('logo');
          const updated = await api(`/api/workspace/${tenant.slug}/profile/`, {method:'PATCH',body:values});
          refreshBrand(updated); toast('Company profile and branding saved.'); await renderProfile();
        } catch (error) { $id('company-error').textContent = error.message; $id('company-error').hidden = false; }
        finally { button.disabled = false; }
      });
      $id('remove-logo')?.addEventListener('click', async () => {
        try { const updated = await api(`/api/workspace/${tenant.slug}/logo/`, {method:'DELETE'}); refreshBrand(updated); toast('Logo removed.'); await renderProfile(); }
        catch (error) { $id('company-error').textContent = error.message; $id('company-error').hidden = false; }
      });
    } catch (error) { notice(error.message); }
  }
  function manufacturerForm(item) {
    const editing = Boolean(item);
    let html = '<div class="form-grid">' + field('Manufacturer name', 'name', 'Company / workspace name', 'text', true, item?.name, 200);
    if (!editing) html += field('Workspace identifier', 'slug', 'e.g. acme-industries', 'text', true, '', 50);
    html += field('Industry', 'industry', 'e.g. Crane manufacturing', 'text', true, item?.industry, 100) +
      field('Website', 'website', 'https://example.com', 'url', false, item?.website);
    if (editing) html += select('Status', 'active', `<option value="true" ${item.active ? 'selected' : ''}>Active</option><option value="false" ${!item.active ? 'selected' : ''}>Inactive</option>`);
    else html += select('Initial workflow', 'workflow_template', '<option value="barge">Engineering to order · Barge route</option><option value="aircare">Assembly · Aircare route (provisional)</option>');
    html += profileFields(item) + '</div>';
    if (!editing) html += '<p class="section-label">Manufacturer administrator</p><div class="form-grid">' + accountFields() + '</div><p class="help">Use at least 8 characters. Avoid common, entirely numeric or username-related passwords. After creation, configure the agreed subscription period in Subscription & access to enable sign-in.</p>';
    showDialog(editing ? 'Edit manufacturer' : 'Create manufacturer', html, async values => {
      const logo = values.logo; delete values.logo;
      let body;
      if (editing) body = {...values, active: values.active === 'true'};
      else {
        const {username, email, password, first_name, ...manufacturer} = values;
        body = {...manufacturer, admin: {username, email, password, first_name}};
      }
      const multipart = new FormData();
      for (const [key, value] of Object.entries(body)) multipart.append(key, typeof value === 'object' ? JSON.stringify(value) : String(value));
      if (logo?.size) multipart.append('logo', logo);
      const saved = await api('/api/workspace/manufacturers/' + (editing ? `${item.id}/` : ''), {method: editing ? 'PATCH' : 'POST', body: multipart});
      if (!state.tenant || state.tenant.id === saved.id) {
        state.tenant = saved;
        jQuery('#tenant-filter').append(new Option(saved.name, saved.slug, true, true)).trigger('change');
      }
      toast(editing ? 'Manufacturer updated.' : 'Workspace created. Configure Subscription & access before the administrator can sign in.');
    }, editing ? 'Save changes' : 'Create workspace');
  }
  function assignExisting() {
    showDialog('Assign an existing user', '<p class="help">Reuse an unassigned account without changing its username, email or password. This cannot reactivate or move an existing membership.</p><div class="form-grid"><div class="wide"><label for="existing-user">Existing active account</label><select id="existing-user" name="user" data-remote required></select></div>'+select('Manufacturer role','role','<option value="admin">Manufacturer Admin</option><option value="employee">Employee</option>')+field('Your current password','operator_password','','password')+'<div class="wide"><label for="assignment-reason">Assignment reason</label><textarea id="assignment-reason" name="reason" required minlength="10" maxlength="2000"></textarea></div></div>', async values => {
      const result=await api(`/api/workspace/${state.tenant.slug}/accounts/assign-existing/`,{method:'POST',body:JSON.stringify({...values,user:Number(values.user)})});
      toast(result.access_eligible?'Existing user assigned. Their password was retained; they must sign in again.':'Existing user assigned. Manufacturer account and subscription setup still control access.');
    }, 'Assign account');
    remoteSelect($id('existing-user'),'/api/workspace/unassigned-accounts/',u=>({id:u.id,text:u.username+' · '+(u.email||'No email configured')}));
  }
  function accountForm() {
    const platform = state.context.platform_admin;
    const html = `<p class="help">Create an account for ${escape(state.tenant.name)}.</p><div class="form-grid">${accountFields()}${select('Access role', 'role', platform ? '<option value="admin">Manufacturer Admin</option><option value="employee">Employee</option>' : '<option value="employee">Employee</option>')}</div><p class="help">Passwords must be at least 8 characters and cannot be common or entirely numeric.</p>`;
    showDialog('Create account', html, async values => {
      await api(`/api/workspace/${state.tenant.slug}/accounts/`, {method: 'POST', body: JSON.stringify(values)});
      toast('Account created. The user can now sign in.');
    }, 'Create account');
  }
  function orderForm() {
    showDialog('Create tracked order', '<div class="form-grid">' +
      field('Order reference', 'reference', 'e.g. BC-2026-001', 'text', true, '', 80) +
      field('Customer', 'customer', 'Customer name', 'text', true, '', 200) +
      field('Product / project', 'product', 'e.g. 10-ton EOT crane', 'text', true, '', 200) +
      '<div><label for="field-workflow">Workflow</label><select id="field-workflow" name="workflow" data-remote required></select></div></div><p class="help">Creates a workflow tracker at its first stage. Business documents and stock movements are not posted.</p>',
      async values => {
        await api(`/api/${state.tenant.slug}/orders/`, {method: 'POST', body: JSON.stringify(values)});
        toast('Order tracker created.');
      }, 'Create order');
    remoteSelect($id('field-workflow'), `/api/workspace/${state.tenant.slug}/workflows/`, w => ({id: w.id, text: `${w.name} · v${w.version}`}));
  }
  function workflowDetails(item) {
    showDialog(`${item.name} · Version ${item.version}`, `<ol class="route-list">${item.stages.map(stage => `<li>${escape(stage)}</li>`).join('')}</ol>`, null);
  }
  function orderDetails(item) {
    showDialog(item.reference, `<p class="help">${escape(item.customer)} · ${escape(item.product)}</p><ol class="route-list">${item.stages.map((stage, index) => `<li>${escape(stage)} ${index === item.stage_index ? '<span class="status">Current stage</span>' : ''}</li>`).join('')}</ol>`, null);
  }
  function advanceOrder(item) {
    showDialog('Advance workflow stage', `<p class="help">${escape(item.reference)}</p><p>Move from <strong>${escape(item.stage)}</strong> to <strong>${escape(item.stages[item.stage_index + 1])}</strong>?</p><p class="help">This records tracking progress only. It does not approve documents or move inventory.</p>`, async () => {
      await api(`/api/${state.tenant.slug}/orders/${item.id}/advance/`, {method: 'POST', body: JSON.stringify({revision: item.revision})});
      toast('Workflow stage updated.');
    }, 'Advance stage');
  }

  function grant(module, action='read') {
    if(state.context?.platform_admin)return true;
    const member=state.context?.memberships.find(value=>value.manufacturer.slug===state.tenant?.slug);
    return member?.permissions?.[module]?.[action] ?? false;
  }
  function mode() { return state.view === 'overview' ? (state.context.platform_admin ? 'manufacturers' : 'orders') : state.view; }
  function renderDashboardWelcome() {
    const welcome = $id('dashboard-welcome'), shortcuts = $id('dashboard-shortcuts');
    const visible = state.view === 'overview' && !state.context.platform_admin && Boolean(state.tenant);
    welcome.hidden = shortcuts.hidden = !visible;
    document.body.classList.toggle('dashboard-view', visible);
    if (!visible) { welcome.replaceChildren(); shortcuts.replaceChildren(); return; }
    const employee = state.role !== 'admin';
    // Put personal tools first for employees; admins see operational totals first.
    if (employee) welcome.after(shortcuts); else $id('stats').after(shortcuts);
    const date = new Date();
    const hour = Number(new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Kolkata',hour:'numeric',hourCycle:'h23'}).format(date));
    const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
    const name = state.context.name || 'there';
    welcome.innerHTML = `<div class="welcome-copy"><span class="welcome-kicker">${employee ? 'YOUR WORKDAY, CONNECTED' : 'YOUR OPERATIONS, CONNECTED'}</span><h2>${greeting}, ${escape(name)}.</h2><p>${employee ? 'Your people, your work and your next step. Everything starts here.' : 'See the bigger picture. Keep your team and every order moving forward.'}</p><div class="welcome-meta"><span>${escape(state.tenant.name)}</span><span>${employee ? 'Employee workspace' : 'Manufacturer workspace'}</span></div></div><div class="welcome-art" aria-hidden="true"><div class="art-grid"></div><div class="art-orbit orbit-one"></div><div class="art-orbit orbit-two"></div><div class="art-tile tile-one">▦</div><div class="art-tile tile-two">✓</div><div class="art-tile tile-three">↗</div><div class="art-caption">${employee ? 'A little clarity.<br>A productive day.' : 'From possibility<br>to production.'}</div></div><time class="welcome-date" datetime="${date.toISOString()}">${escape(new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',weekday:'short',day:'numeric',month:'short'}).format(date))}</time>`;
    const choices = employee ? [
      ['attendance','Attendance','Clock in, clock out and view your records','◷','/attendance/'],
      ['requests','My requests','Submit a request or follow a decision','✓','/requests/'],
      ['people','My workforce','Joining documents and payroll statements','♧','/workforce/'],
      ['notifications','Notifications','Catch up on your workspace updates','◉','/notifications/'],
      ['orders','Order tracker','Follow the manufacturing journey','⇢','/?view=orders'],
      ['security','Account security','Manage sign-in and recovery','◇','/security/']
    ] : [
      ['commercial','Enquiries & sales','Move customer conversations forward','↗','/commercial/'],
      ['production','Production & quality','Plan jobs and review output','▦','/production/'],
      ['supply','Purchasing & inventory','Review materials and stock documents','▣','/supply/'],
      ['people','People & reporting','Stay connected with your team','♧','/people/'],
      ['requests','Requests & approvals','Review requests from your people','✓','/requests/'],
      ['reports','Manufacturing reports','Explore stock, WIP and delivery','▥','/reports/']
    ];
    const cards = choices.filter(([module]) => grant(module));
    shortcuts.innerHTML = `<div class="dashboard-section-heading"><div><span class="section-kicker">${employee ? 'MAKE IT A GOOD DAY' : 'MOVE WORK FORWARD'}</span><h2>${employee ? 'Your everyday essentials' : 'Your workspace at a glance'}</h2></div><span class="section-caption">Quick access</span></div><div class="shortcut-grid">${cards.map(([module,title,description,icon,path],index) => `<a class="shortcut-card accent-${index % 4}" href="${escape(path + (path.includes('?') ? '&' : '?') + 'manufacturer=' + encodeURIComponent(state.tenant.slug))}"><span class="shortcut-icon" aria-hidden="true">${icon}</span><span><strong>${title}</strong><small>${description}</small></span><span class="shortcut-arrow" aria-hidden="true">↗</span></a>`).join('')}</div>`;
    shortcuts.hidden = !cards.length;
    $id('account-role').textContent = employee ? 'Employee' : 'Manufacturer Admin';
  }
  const configs = {
    manufacturers: {title: 'Manufacturers', description: 'Independent workspaces. One connected platform.', columns: ['Manufacturer', 'Industry', 'Website', 'Status', 'Actions']},
    accounts: {title: 'People & access', description: 'Manage the people assigned to this manufacturer.', columns: ['User', 'Email', 'Role', 'Status']},
    workflows: {title: 'Manufacturing workflows', description: 'The sequence from enquiry to delivery, configured for each manufacturer.', columns: ['Workflow', 'Version', 'Stages', 'Actions']},
    settings: {title: 'Company profile & branding', description: 'Make this workspace reflect your company.', columns: []},
    orders: {title: 'Order tracker', description: 'Follow customer orders through the manufacturing workflow.', columns: ['Order reference', 'Customer', 'Product / project', 'Current stage', 'Actions']}
  };
  function navigation() {
    const url = new URL(location.href);
    url.searchParams.set('view', state.view);
    if (state.tenant) url.searchParams.set('manufacturer', state.tenant.slug); else url.searchParams.delete('manufacturer');
    history.replaceState(null, '', url);
    document.dispatchEvent(new CustomEvent('workspace-navigation-context', {detail: {tenant: state.tenant, view: state.view}}));
  }
  document.addEventListener('workspace-view-request', event => {
    if (!state.context) return;
    const view = event.detail.view;
    const allowed = state.context.platform_admin ? ['overview','manufacturers','accounts','workflows','settings'] : ['overview','orders','workflows', ...(state.role === 'admin' ? ['settings'] : [])];
    if (!allowed.includes(view)||!grant(view)) return;
    state.view = view; state.page = 1; $id('search').value = ''; renderView();
  });
  async function renderView() {
    ++statsGeneration; ++state.load;
    $id('operational-overview').hidden = true;
    $id('operational-overview').replaceChildren();
    navigation(); notice(); const current = mode(), config = configs[current];
    renderDashboardWelcome();
    $id('page-title').textContent = state.view === 'overview' ? (state.context.platform_admin ? 'Platform overview' : state.role === 'admin' ? 'Manufacturing overview' : 'My workspace') : config.title;
    $id('breadcrumb').textContent = state.view === 'overview' ? 'Overview' : config.title;
    $id('eyebrow').textContent = state.context.platform_admin ? 'ZENTROTECHNOLOGIES LLP' : state.tenant?.name || 'MANUFACTURER WORKSPACE';
    $id('page-description').textContent = state.view === 'overview' ? (!state.context.platform_admin && state.role !== 'admin' ? 'Your daily tools, team updates and work in one place.' : 'A clear view of your manufacturing workspace.') : config.description;
    $id('table-title').textContent = config.title; $id('table-description').textContent = config.description;
    $id('stats').hidden = state.view !== 'overview';
    $id('status-filter-wrap').hidden = current !== 'manufacturers';
    $id('tenant-filter-wrap').hidden = current === 'manufacturers' || (!state.context.platform_admin && state.context.memberships.length < 2);
    $id('search').placeholder = `Search ${current === 'accounts' ? 'people' : current}…`;
    $id('data-table').querySelector('thead').innerHTML = `<tr>${config.columns.map(c => `<th scope="col">${c}</th>`).join('')}</tr>`;
    $id('assign-existing').hidden = !(state.context.platform_admin && current === 'accounts' && state.tenant);
    const action = $id('primary-action'); action.hidden = current === 'workflows' || (current === 'orders' && !grant('orders','manage')) || (current === 'accounts' && !state.context.platform_admin && state.role !== 'admin');
    if (current !== 'manufacturers' && !state.tenant) action.hidden = true;
    action.textContent = current === 'manufacturers' ? '+ Add manufacturer' : current === 'accounts' ? '+ Create account' : '+ Create order';
    document.querySelector('.table-card').hidden = current === 'settings' || (state.view === 'overview' && !grant('orders'));
    $id('profile-section').hidden = current !== 'settings';
    if (current === 'settings') { action.hidden = true; await renderProfile(); return; }
    await Promise.all([state.view==='overview'&&!grant('orders')?Promise.resolve():loadTable(), loadStats()]);
  }
  let statsGeneration = 0;
  async function loadStats() {
    const generation = ++statsGeneration;
    const panel = $id('operational-overview');
    const tenant = state.tenant?.slug;
    panel.hidden = true;
    panel.replaceChildren();
    if (state.view !== 'overview') return;
    try {
      if (!state.context.platform_admin && !state.tenant) { $id('stats').innerHTML = ''; return; }
      const stats = await api('/api/workspace/summary/' + (state.context.platform_admin ? '' : `?tenant=${encodeURIComponent(state.tenant.slug)}`));
      if (generation !== statsGeneration) return;
      const entries = state.context.platform_admin ? [[stats.manufacturers,'Manufacturers','Configured workspaces','▦'],[stats.active,'Active manufacturers','Enabled on the platform','✓'],[stats.administrators,'Manufacturer admins','Active memberships','♧'],[stats.workflows,'Workflow templates','Configured manufacturing routes','⇄']] :
        [[stats.orders,'Tracked orders','Across your manufacturing route','▤'],[stats.employees,'Team members','Active manufacturer memberships','♧'],[stats.workflows,'Workflow templates','Available manufacturing routes','⇄']];
      $id('stats').innerHTML = entries.filter(([value])=>value!==null).map(([value, label, help, icon],index) => `<article class="stat accent-${index % 4}"><span class="stat-icon" aria-hidden="true">${icon}</span><p>${label}</p><strong>${escape(value)}</strong><small>${help}</small></article>`).join('');
      if (!state.context.platform_admin && tenant && grant('reports')) {
        panel.hidden = false;
        panel.textContent = 'Loading manufacturing overview…';
        try {
          const overview = await api(`/api/Reports/${encodeURIComponent(tenant)}/overview/`);
          if (generation !== statsGeneration || state.view !== 'overview' || state.tenant?.slug !== tenant) return;
          const label = value => String(value).replaceAll('_', ' ');
          panel.innerHTML = `<div class="dashboard-section-heading"><div><span class="section-kicker">THE MANUFACTURING PICTURE</span><h2>Across your operation</h2></div><span class="section-caption">Current saved records</span></div><p class="muted small">${escape(overview.description)}</p><div class="operation-grid">${overview.modules.map((module,index) => `<article class="operation-card accent-${index % 4}"><div class="operation-top"><span class="operation-step">${String(index + 1).padStart(2,'0')}</span><span class="operation-total">${escape(module.count)}<small>records</small></span></div><h3>${escape(module.title)}</h3><div class="operation-breakdown">${module.breakdown.length ? module.breakdown.map(row => `<div><span>${escape(label(row.kind ? row.kind + ' · ' + row.status : row.status))}</span><b>${escape(row.count)}</b></div>`).join('') : '<p class="muted">No records yet. Open this module to get started.</p>'}</div><a href="${escape(module.path)}?manufacturer=${encodeURIComponent(tenant)}">Explore module <span aria-hidden="true">→</span></a></article>`).join('')}</div>`;
        } catch (error) {
          if (generation === statsGeneration && state.view === 'overview' && state.tenant?.slug === tenant) panel.textContent = `Manufacturing overview unavailable: ${error.message}`;
        }
      }
    } catch (error) { if (generation === statsGeneration) notice(error.message); }
  }
  function cell(html) { return `<td>${html}</td>`; }
  const status = active => `<span class="status ${active ? '' : 'inactive'}">${active ? 'Active' : 'Inactive'}</span>`;
  const action = (label, type, index) => `<button type="button" class="table-action" data-action="${type}" data-index="${index}">${label}</button>`;
  function renderRows() {
    const current = mode();
    $id('data-table').querySelector('tbody').innerHTML = state.rows.map((item, index) => {
      let cells;
      if (current === 'manufacturers') cells = [
        `<div class="tenant-cell"><span class="tenant-logo">${escape(item.name.slice(0,2).toUpperCase())}</span><div><strong>${escape(item.name)}</strong><small>${escape(item.slug)}</small></div></div>`,
        escape(item.industry), item.website ? `<a href="${escape(item.website)}" target="_blank" rel="noopener">Company website ↗</a>` : '—', status(item.active)+(item.access_status?'<small>Access: '+escape(item.access_status.replaceAll('_',' '))+'</small><a href="/access/?manufacturer='+encodeURIComponent(item.slug)+'">Subscription & access →</a>':''),
        action('Edit', 'edit', index) + action('Branding', 'branding', index) + action('Accounts →', 'accounts', index)];
      else if (current === 'accounts') cells = [`<strong>${escape(item.name || item.username)}</strong><small>${escape(item.username)}</small>`, escape(item.email), escape(item.role), status(item.active)];
      else if (current === 'workflows') cells = [`<strong>${escape(item.name)}</strong>`, `v${item.version}`, `${item.stages.length} stages`, action('View route →', 'workflow', index)];
      else cells = [`<strong>${escape(item.reference)}</strong>`, escape(item.customer), escape(item.product), `<span class="status">${escape(item.stage)}</span>`,
        action('View', 'order', index) + (item.commercial_document_id ? `<a class="table-action" href="/commercial/?manufacturer=${encodeURIComponent(state.tenant.slug)}&document=${item.commercial_document_id}">Sales order →</a>` : grant('orders','manage') && item.stage_index < item.stages.length - 1 ? action('Next stage →', 'advance', index) : '')];
      return `<tr>${cells.map(cell).join('')}</tr>`;
    }).join('');
    $id('empty-state').hidden = state.rows.length > 0;
    $id('empty-state').querySelector('p').textContent = current === 'orders' && state.role !== 'admin' ? 'No tracked orders are available. Your administrator will add them here.' : 'Use the action above to create your first record, or adjust your search.';
  }
  async function loadTable() {
    if (mode() === 'settings') { await renderProfile(); return; }
    const generation = ++state.load, current = mode();
    $id('data-table').setAttribute('aria-busy', 'true');
    $id('data-table').querySelector('tbody').innerHTML = ''; $id('empty-state').hidden = true;
    $id('previous').disabled = true; $id('next').disabled = true;
    if (current !== 'manufacturers' && !state.tenant) {
      state.rows = []; renderRows(); $id('page-summary').textContent = 'No manufacturer assigned.';
      $id('record-count').textContent = '0 records'; $id('page-position').textContent = '';
      $id('data-table').setAttribute('aria-busy', 'false'); notice('No manufacturer workspace is assigned to this account. Contact your administrator.'); return;
    }
    const params = new URLSearchParams({page: state.page, page_size: $id('page-size').value, search: $id('search').value, status: $id('status-filter').value});
    const url = current === 'manufacturers' ? '/api/workspace/manufacturers/' : `/api/workspace/${state.tenant.slug}/${current}/`;
    try {
      const data = await api(`${url}?${params}`);
      if (generation !== state.load) return;
      state.rows = data.results; state.page = data.page; state.pages = data.pages; renderRows();
      $id('record-count').textContent = `${data.count} records`;
      $id('page-summary').textContent = data.count ? `Showing ${(data.page - 1) * data.page_size + 1}–${Math.min(data.page * data.page_size, data.count)} of ${data.count} records` : 'Showing 0 records';
      $id('page-position').textContent = `Page ${data.page} of ${data.pages}`;
      $id('previous').disabled = data.page <= 1; $id('next').disabled = data.page >= data.pages;
    } catch (error) { if (generation === state.load) { state.rows = []; notice(error.message); $id('record-count').textContent = 'Unavailable'; $id('page-summary').textContent = 'Could not load records.'; $id('page-position').textContent = ''; } }
    finally { if (generation === state.load) $id('data-table').setAttribute('aria-busy', 'false'); }
  }
  $id('data-table').addEventListener('click', event => {
    const button = event.target.closest('[data-action]'); if (!button) return;
    const item = state.rows[Number(button.dataset.index)]; if (!item) return;
    switch (button.dataset.action) {
      case 'edit': manufacturerForm(item); break;
      case 'branding': state.tenant = item; state.view = 'settings'; renderView(); break;
      case 'accounts': state.tenant = item; jQuery('#tenant-filter').append(new Option(item.name, item.slug, true, true)).trigger('change'); state.view = 'accounts'; state.page = 1; $id('search').value = ''; renderView(); break;
      case 'workflow': workflowDetails(item); break;
      case 'order': orderDetails(item); break;
      case 'advance': advanceOrder(item); break;
    }
  });
  $id('primary-action').addEventListener('click', () => {
    if (mode() === 'manufacturers') manufacturerForm();
    else if (mode() === 'accounts') accountForm();
    else orderForm();
  });
  $id('previous').addEventListener('click', () => { state.page--; loadTable(); });
  $id('next').addEventListener('click', () => { state.page++; loadTable(); });
  let searchTimer;
  $id('search').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.page = 1; loadTable(); }, 250); });
  jQuery('#page-size,#status-filter').on('change', () => { state.page = 1; loadTable(); });
  $id('logout').addEventListener('click', async () => { try { await api('/api/User/logout', {method: 'POST'}); window.location.assign(state.context.platform_admin || !state.tenant ? '/accounts/login/' : `/m/${state.tenant.slug}/login/`); } catch (error) { notice(error.message); } });
  $id('assign-existing').addEventListener('click', assignExisting);
  $id('menu-toggle').addEventListener('click', () => { const open = $id('sidebar').classList.toggle('open'); $id('menu-toggle').setAttribute('aria-expanded', String(open)); });
  async function start() {
    try {
      state.context = await api('/api/workspace/context/');
      const platform = state.context.platform_admin;
      $id('account-name').textContent = state.context.name;
      $id('avatar').textContent = state.context.name.slice(0,2).toUpperCase();
      $id('account-role').textContent = platform ? 'Platform Super Admin' : 'Manufacturer workspace';
      if (platform) {
        applyManufacturerBrand(null);
        const initial = await api('/api/workspace/manufacturers/?page_size=10');
        state.tenant = initial.results.find(m => m.slug === new URLSearchParams(location.search).get('manufacturer')) || initial.results[0] || null;
        remoteSelect($id('tenant-filter'), '/api/workspace/manufacturers/', m => ({id: m.slug, text: m.name, manufacturer: m}), state.tenant ? {id: state.tenant.slug, text: state.tenant.name} : null);
        $id('workspace-name').textContent = 'ZentroTechnologies LLP'; $id('workspace-role').textContent = 'Platform administration';
      } else {
        const preferred = new URLSearchParams(location.search).get('manufacturer');
        const initialMembership = state.context.memberships.find(m => m.manufacturer.slug === preferred) || state.context.memberships[0];
        state.tenant = initialMembership?.manufacturer || null;
        state.role = initialMembership?.role || '';
        applyManufacturerBrand(state.tenant);
        for (const member of state.context.memberships) $id('tenant-filter').add(new Option(member.manufacturer.name, member.manufacturer.slug));
        if (state.tenant) $id('tenant-filter').value = state.tenant.slug;
        $id('workspace-name').textContent = state.tenant?.name || 'No workspace assigned';
        $id('workspace-role').textContent = state.role === 'admin' ? 'Manufacturer Admin' : 'Employee';
      }
      jQuery('#tenant-filter').on('select2:select', event => {
        const data = event.params.data;
        if (platform) state.tenant = data.manufacturer || state.tenant;
        else { const member = state.context.memberships.find(m => m.manufacturer.slug === data.id); state.tenant = member.manufacturer; state.role = member.role; applyManufacturerBrand(state.tenant); $id('workspace-name').textContent = state.tenant.name; $id('workspace-role').textContent = state.role === 'admin' ? 'Manufacturer Admin' : 'Employee'; }
        if (!platform && !grant(state.view)) state.view = 'overview';
        state.page = 1; $id('search').value = ''; renderView();
      });
      const requestedView = new URLSearchParams(location.search).get('view') || 'overview';
      const allowedViews = platform ? ['overview','manufacturers','accounts','workflows','settings'] : ['overview','orders','workflows', ...(state.role === 'admin' ? ['settings'] : [])];
      state.view = allowedViews.includes(requestedView)&&grant(requestedView) ? requestedView : 'overview';
      enhance(); await renderView();
    } catch (error) { notice(error.message); }
  }
  start();
})();
