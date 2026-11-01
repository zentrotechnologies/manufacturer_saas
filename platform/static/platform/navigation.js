'use strict';
document.addEventListener('DOMContentLoaded', () => {
  const sidebar = document.querySelector('.sidebar');
  const header = document.querySelector('.topbar');
  if (!sidebar || !header) return;
  // Keep page-specific hooks alive inside a hidden legacy container, while
  // presenting one shared header on every authenticated workspace page.
  sidebar.querySelectorAll(':scope > .workspace-label,:scope > .workspace-identity').forEach(node=>{node.hidden=true;node.dataset.legacyIdentity='true';});
  const previous = document.createElement('div'); previous.hidden=true;previous.className='legacy-header';
  const logout=header.querySelector('#logout');
  const appearance=header.querySelector('#appearance-toggle');
  const menuButton=header.querySelector('#menu-toggle');
  [...header.childNodes].forEach(node=>previous.append(node));
  const breadcrumb=document.createElement('nav');breadcrumb.className='shared-breadcrumb';breadcrumb.setAttribute('aria-label','Breadcrumb');
  const home=document.createElement('a');home.textContent='Workspace';home.href='/';
  const separator=document.createElement('span');separator.textContent='/';separator.setAttribute('aria-hidden','true');
  const page=document.createElement('strong');page.textContent='Overview';page.setAttribute('aria-current','page');breadcrumb.append(home,separator,page);
  const actions=document.createElement('div');actions.className='shared-header-actions';
  const appearanceHost=document.createElement('div');appearanceHost.className='shared-appearance';if(appearance)appearanceHost.append(appearance);
  const identity=document.createElement('div');identity.className='shared-user';
  const avatar=document.createElement('span');avatar.className='shared-avatar';avatar.setAttribute('aria-hidden','true');avatar.textContent='…';
  const details=document.createElement('div');details.className='shared-user-details';
  const name=document.createElement('strong');name.textContent='Your account';const role=document.createElement('small');role.textContent='';details.append(name,role);identity.append(avatar,details);
  actions.append(appearanceHost,identity);if(logout){logout.textContent='Sign out';logout.classList.add('shared-signout');actions.append(logout);}
  header.replaceChildren(previous);if(menuButton)header.append(menuButton);header.append(breadcrumb,actions);header.classList.add('shared-topbar');
  // Appearance normally initializes first; support the alternate script order too.
  new MutationObserver(()=>{const button=header.querySelector(':scope > #appearance-toggle');if(button)appearanceHost.append(button);}).observe(header,{childList:true});
  let headerContext=null,headerGeneration=0;
  function renderHeader(){
    const current=globalMenu?.querySelector('[aria-current="page"] .navigation-label');
    page.textContent=current?.textContent||document.querySelector('main h1')?.textContent||'Overview';
    home.href='/'+(selectedTenant?'?'+new URLSearchParams({manufacturer:selectedTenant,view:'overview'}):'');
    if(!headerContext)return;
    const member=headerContext.memberships.find(m=>m.manufacturer.slug===selectedTenant)||(!selectedTenant?headerContext.memberships[0]:null);
    name.textContent=headerContext.display_name||headerContext.name||headerContext.username;
    const roleLabel=headerContext.platform_admin?'Zentro Admin':member?.custom_role?.name||(member?.role==='admin'?'Manufacturer Admin':member?'Employee':'No workspace assigned');
    role.textContent=member?.designation?roleLabel+' · '+member.designation:roleLabel;
    avatar.textContent=name.textContent.trim().split(/\s+/).slice(0,2).map(word=>word[0]).join('').toUpperCase();
    identity.title=name.textContent+' · '+role.textContent;
  }
  async function loadHeader(){const generation=++headerGeneration;try{const r=await fetch('/api/workspace/context/',{credentials:'same-origin'});if(!r.ok)return;const data=await r.json();if(generation!==headerGeneration)return;headerContext=data.data||data;renderHeader();}catch(_){/* Module pages retain their normal connection/error handling. */}}
  // Module buttons are page controls, not the global application menu. Move the
  // original nodes so their validation, unsaved-change and click handlers survive.
  const legacyMenus = [...sidebar.querySelectorAll('nav')];
  const localControls = document.createElement('nav');
  localControls.className = 'page-section-navigation';
  localControls.setAttribute('aria-label', 'Sections on this page');
  if (location.pathname !== '/') {
    legacyMenus.forEach(menu => menu.querySelectorAll('button').forEach(button => localControls.append(button)));
    if (localControls.children.length) {
      const heading = document.querySelector('main .page-heading');
      if (heading) heading.after(localControls); else document.querySelector('main')?.prepend(localControls);
    }
  }
  legacyMenus.forEach(menu => { menu.hidden = true; menu.dataset.legacyNavigation = 'true'; });
  const globalMenu = document.createElement('nav');
  globalMenu.className = 'workspace-menu'; globalMenu.setAttribute('aria-label', 'Application navigation');
  const bottom = sidebar.querySelector('.sidebar-bottom');
  if (bottom) sidebar.insertBefore(globalMenu, bottom); else sidebar.append(globalMenu);
  let selectedTenant = new URLSearchParams(location.search).get('manufacturer') || '';
  let currentView = new URLSearchParams(location.search).get('view') || 'overview';
  let generation = 0, loadedTenant = null, scrollKey = '';
  globalMenu.addEventListener('scroll', () => {
    if (scrollKey) { try { sessionStorage.setItem(scrollKey, String(globalMenu.scrollTop)); } catch (_) {} }
  }, {passive: true});
  function activeMenu() {
    const pathname = location.pathname === '/journal-print/' ? '/journals/' : location.pathname;
    const section = new URLSearchParams(location.search).get('section') || (pathname === '/commercial/' ? 'enquiry' : 'items');
    globalMenu.querySelectorAll('a[data-menu-id]').forEach(link => {
      const target = new URL(link.href, location.origin);
      const active = target.pathname === pathname && (pathname !== '/' || (target.searchParams.get('view') || 'overview') === currentView)
        && (!['/masters/', '/commercial/'].includes(pathname) || target.searchParams.get('section') === section);
      link.classList.toggle('active', active);
      if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
    });
    renderHeader();
  }
  async function loadMenu(force = false) {
    if (!force && loadedTenant === selectedTenant) { activeMenu(); return; }
    const request = ++generation;
    globalMenu.replaceChildren();
    const status = document.createElement('p'); status.className = 'navigation-status'; status.textContent = 'Loading your menu…';
    globalMenu.append(status); globalMenu.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch('/api/workspace/navigation/' + (selectedTenant ? '?' + new URLSearchParams({manufacturer: selectedTenant}) : ''), {credentials: 'same-origin'});
      if (!response.ok) throw new Error('Your navigation could not load.');
      const payload = await response.json();
      if (request !== generation) return;
      const data = payload.data || payload;
      loadedTenant = selectedTenant;
      scrollKey = 'workspace-menu-scroll:' + data.role + ':' + data.manufacturer;
      globalMenu.replaceChildren();
      let folds={};const foldKey='workspace-menu-groups:'+data.role+':'+data.manufacturer;
      try{folds=JSON.parse(sessionStorage.getItem(foldKey)||'{}');}catch(_){}
      let groupIndex=0;
      for (const group of data.groups) {
        const section = document.createElement('section'); section.className = 'navigation-group';
        const title = document.createElement('h2'); title.className = 'navigation-group-title';
        const control=document.createElement('button');control.type='button';control.className='navigation-group-toggle';
        const label=document.createElement('span');label.textContent=group.label;const arrow=document.createElement('span');arrow.className='navigation-group-arrow';arrow.textContent='⌄';arrow.setAttribute('aria-hidden','true');control.append(label,arrow);
        const contents=document.createElement('div');contents.className='navigation-group-items';contents.id='menu-group-'+(++groupIndex);control.setAttribute('aria-controls',contents.id);
        title.append(control);section.append(title,contents);
        let expanded=Object.prototype.hasOwnProperty.call(folds,group.label)?folds[group.label]===true:group.items.some(item=>{const target=new URL(item.href,location.origin);return target.pathname===location.pathname&&(location.pathname!=='/'||(target.searchParams.get('view')||'overview')===currentView)&&(!['/masters/','/commercial/'].includes(location.pathname)||target.searchParams.get('section')===(new URLSearchParams(location.search).get('section')||(location.pathname==='/commercial/'?'enquiry':'items')));});
        function expand(){control.setAttribute('aria-expanded',String(expanded));contents.hidden=!expanded;}
        control.addEventListener('click',()=>{expanded=!expanded;folds[group.label]=expanded;try{sessionStorage.setItem(foldKey,JSON.stringify(folds));}catch(_){}expand();});expand();
        for (const item of group.items) {
          const target = new URL(item.href, location.origin);
          if (target.origin !== location.origin || !item.href.startsWith('/')) continue;
          const link = document.createElement('a'); link.href = item.href; link.className = 'nav-link'; link.dataset.menuId = item.id;
          const icon = document.createElement('span'); icon.className = 'navigation-icon'; icon.textContent = item.icon; icon.setAttribute('aria-hidden', 'true');
          const label = document.createElement('span'); label.className = 'navigation-label'; label.textContent = item.label;
          link.append(icon, label);
          if (data.role === 'employee' && !item.permissions.manage && item.permissions.scope === 'manufacturer') {
            link.title = item.label + ' — view access';
          }
          contents.append(link);
        }
        globalMenu.append(section);
      }
      if (!data.groups.length) { status.textContent = 'No workspace access is assigned. Contact your administrator.'; globalMenu.append(status); }
      activeMenu();
      try { globalMenu.scrollTop = Number(sessionStorage.getItem(scrollKey)) || 0; } catch (_) {}
      const current = globalMenu.querySelector('[aria-current="page"]');
      if (current) {
        const box = current.getBoundingClientRect(), container = globalMenu.getBoundingClientRect();
        if (box.top < container.top || box.bottom > container.bottom) globalMenu.scrollTop += box.top - container.top - 50;
      }
    } catch (error) {
      if (request !== generation) return;
      status.textContent = 'Menu unavailable. Check your connection or sign in again.';
      const retry = document.createElement('button'); retry.type = 'button'; retry.className = 'nav-link'; retry.textContent = 'Retry menu'; retry.onclick = () => loadMenu(true);
      globalMenu.replaceChildren(status, retry);
    } finally { if (request === generation) globalMenu.removeAttribute('aria-busy'); }
  }
  globalMenu.addEventListener('click', event => {
    const link = event.target.closest('a[data-menu-id]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
    const target = new URL(link.href, location.origin);
    if (location.pathname === '/' && target.pathname === '/') {
      event.preventDefault(); currentView = target.searchParams.get('view') || 'overview';
      document.dispatchEvent(new CustomEvent('workspace-view-request', {detail: {view: currentView}}));
      activeMenu();
    }
  });
  document.addEventListener('workspace-navigation-context', event => {
    selectedTenant = event.detail.tenant?.slug || '';
    currentView = event.detail.view || 'overview';
    loadMenu(Boolean(event.detail.refresh));
  });
  document.addEventListener('workspace-section-changed', activeMenu);
  loadMenu();loadHeader();
  const mobile = window.matchMedia('(max-width: 760px)');
  sidebar.id ||= 'sidebar';
  let toggle = document.getElementById('menu-toggle');
  if (!toggle) {
    toggle = document.createElement('button'); toggle.id = 'menu-toggle';
    toggle.type = 'button'; toggle.className = 'text-button'; toggle.textContent = '☰ Menu';
    header.prepend(toggle);
  }
  toggle.setAttribute('aria-label', 'Open navigation');
  toggle.setAttribute('aria-controls', sidebar.id);
  const close = document.createElement('button');
  close.type = 'button'; close.className = 'navigation-close text-button'; close.textContent = 'Close navigation ×';
  sidebar.prepend(close);
  const backdrop = document.createElement('div');
  backdrop.className = 'navigation-backdrop'; backdrop.hidden = true; backdrop.setAttribute('aria-hidden', 'true');
  document.body.append(backdrop);
  let open = false;
  function render(restoreFocus = false) {
    const expanded = mobile.matches && open;
    sidebar.classList.toggle('open', expanded);
    sidebar.inert = mobile.matches && !expanded;
    if (mobile.matches) sidebar.setAttribute('aria-hidden', String(!expanded)); else sidebar.removeAttribute('aria-hidden');
    toggle.setAttribute('aria-expanded', String(expanded));
    toggle.setAttribute('aria-label', expanded ? 'Close navigation' : 'Open navigation');
    backdrop.hidden = !expanded;
    document.body.classList.toggle('navigation-visible', expanded);
    if (restoreFocus && mobile.matches) toggle.focus();
  }
  // Capture avoids double toggling from older module-specific click handlers.
  toggle.addEventListener('click', event => {
    event.preventDefault(); event.stopImmediatePropagation(); open = !open; render();
    if (open && mobile.matches) close.focus();
  }, true);
  function dismiss() { open = false; render(true); }
  close.addEventListener('click', dismiss); backdrop.addEventListener('click', dismiss);
  sidebar.addEventListener('click', event => {
    if (event.target.closest('a,button') && !event.target.closest('.navigation-close,.navigation-group-toggle')) { open = false; render(true); }
  });
  document.addEventListener('keydown', event => {
    if (!mobile.matches || !open) return;
    if (event.key === 'Escape') { event.preventDefault(); dismiss(); }
    if (event.key === 'Tab') {
      const controls = [...sidebar.querySelectorAll('a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),[tabindex="0"]')].filter(node => node.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      if (!controls.includes(document.activeElement) || (event.shiftKey && document.activeElement === first)) { event.preventDefault(); (event.shiftKey ? last : first)?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  });
  mobile.addEventListener('change', () => { open = false; render(); }); render();
});
