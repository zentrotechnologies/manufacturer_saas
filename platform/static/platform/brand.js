'use strict';
// One manufacturer colour drives all interaction states; no saved extra colours.
window.manufacturerPalette = function(value) {
  const base=/^#[0-9a-f]{6}$/i.test(value||'')?value.toLowerCase():'#087f74';
  const rgb=hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16));
  const mix=(a,b,amount)=>'#'+rgb(a).map((v,i)=>Math.round(v*(1-amount)+rgb(b)[i]*amount).toString(16).padStart(2,'0')).join('');
  const luminance=hex=>rgb(hex).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;}).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
  const contrast=(a,b)=>(Math.max(luminance(a),luminance(b))+.05)/(Math.min(luminance(a),luminance(b))+.05);
  const foreground=colour=>contrast(colour,'#ffffff')>=contrast(colour,'#000000')?'#ffffff':'#000000';
  function readable(background,toward){let colour=base;for(let i=0;i<=20&&contrast(colour,background)<4.5;i++)colour=mix(base,toward,i/20);return colour;}
  const hover=mix(base,'#000000',.12),active=mix(base,'#000000',.22);
  return {'--teal':base,'--brand-primary':base,'--brand-hover':hover,'--brand-active':active,
    '--brand-on-primary':foreground(base),'--brand-on-hover':foreground(hover),'--brand-on-active':foreground(active),
    '--brand-soft':mix(base,'#ffffff',.93),'--brand-soft-active':mix(base,'#ffffff',.84),
    '--brand-border':mix(base,'#ffffff',.6),'--brand-text':readable('#ffffff','#000000'),
    '--brand-text-dark':readable('#223448','#ffffff'),'--brand-soft-dark':mix(base,'#192838',.8),
    '--brand-soft-active-dark':mix(base,'#192838',.65),'--brand-shadow':base+'26'};
};
window.applyBrandPalette = function(element, colour) {
  for(const [name,value] of Object.entries(window.manufacturerPalette(colour)))element.style.setProperty(name,value);
};
window.applyManufacturerBrand = function(tenant) {
  document.body.classList.toggle('tenant-branded', Boolean(tenant));
  window.applyBrandPalette(document.documentElement, tenant?.primary_color);
  document.title = tenant ? `${tenant.name} · Workspace` : 'Zentro · Platform Administration';
  for (const brand of document.querySelectorAll('.brand')) {
    brand.href = tenant ? '/?manufacturer=' + encodeURIComponent(tenant.slug) : '/';
    const mark = document.createElement('span'); mark.className = 'brand-mark';
    if (tenant?.logo_url) {
      const image = document.createElement('img'); image.src = tenant.logo_url; image.alt = `${tenant.name} logo`;
      image.addEventListener('error', () => { mark.textContent = tenant.name.slice(0, 1).toUpperCase(); });
      mark.append(image);
    } else mark.textContent = tenant ? tenant.name.slice(0, 1).toUpperCase() : 'Z';
    const text = document.createElement('span'); text.className = 'brand-name'; text.textContent = tenant?.name || 'ZENTRO';
    const sub = document.createElement('span'); sub.className = 'brand-sub';
    sub.textContent = tenant ? (tenant.brand_tagline || 'MANUFACTURING WORKSPACE') : 'MANUFACTURING CLOUD';
    text.append(sub); brand.replaceChildren(mark, text);
  }
  if (tenant) document.querySelectorAll('[data-module]').forEach(link => { link.href = '/' + link.dataset.module + '/?manufacturer=' + encodeURIComponent(tenant.slug); });
  const sidebarFoot = document.querySelector('.sidebar-bottom');
  if (sidebarFoot && tenant) { sidebarFoot.textContent = `${tenant.name} · Your manufacturing workspace`; }
  const storyFooter = document.querySelector('.login-story footer');
  if (storyFooter) storyFooter.textContent = tenant?.legal_name || tenant?.name || 'ZentroTechnologies LLP';
  const loginFoot = document.querySelector('.login-foot');
  if (loginFoot) loginFoot.textContent = tenant ? `${tenant.name} · Workspace access` : 'Zentro Manufacturing · Workspace access';
  document.body.classList.remove('brand-pending');
  if (tenant && location.pathname === '/') {
    const target = new URL(location.href);
    target.searchParams.set('manufacturer', tenant.slug);
    window.history.replaceState(null, '', target);
  }
};

window.applyBrandPalette(document.documentElement, null);
