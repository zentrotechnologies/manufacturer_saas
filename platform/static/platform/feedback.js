/* Shared accessible notifications; SweetAlert2 is served locally. */
'use strict';
(() => {
  const seen=new WeakMap();
  window.notify=(text,icon='info')=>{if(!text)return;return Swal.fire({target:document.querySelector('dialog[open]')||document.body,toast:true,position:'top-end',icon,text:String(text),showConfirmButton:false,showCloseButton:true,timer:icon==='error'?10000:5000,timerProgressBar:true,customClass:{popup:'workspace-toast'},didOpen:toast=>{toast.addEventListener('mouseenter',Swal.stopTimer);toast.addEventListener('mouseleave',Swal.resumeTimer);}});};
  window.focusField=field=>{
    if(!field)return false;
    for(let parent=field.parentElement;parent;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;
    const target=field.classList.contains('select2-hidden-accessible')?field.nextElementSibling?.querySelector('.select2-selection'):field;
    target?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'center'});
    target?.focus({preventScroll:true});field.setAttribute('aria-invalid','true');return true;
  };
  let invalidPending=false;
  document.addEventListener('invalid',event=>{event.preventDefault();if(invalidPending)return;invalidPending=true;const field=event.target;focusField(field);notify(`${field.labels?.[0]?.textContent.trim()||field.getAttribute('aria-label')||'This field'}: ${field.validationMessage}`,'error');queueMicrotask(()=>invalidPending=false);},true);
  document.addEventListener('input',event=>event.target.removeAttribute('aria-invalid'));
  const selector='#message,#document-error,#action-error,.form-error[role="alert"]';
  const check=()=>document.querySelectorAll(selector).forEach(node=>{const text=node.textContent.trim();if(node.hidden||!text){seen.delete(node);return;}if(seen.get(node)===text)return;seen.set(node,text);notify(text,node.matches('.form-error')?'error':'info');node.classList.add('feedback-source');});
  new MutationObserver(check).observe(document.body,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['hidden']});check();
})();
