/* Locally hosted calendar controls and private, on-demand file previews. */
'use strict';
(() => {
 const urls=new Map(),pickers=new Map();
 const announce=(text)=>window.notify?notify(text,'error'):console.error(text);
 function picture(file,url,name){
   const section=document.createElement('section');section.className='upload-preview';section.setAttribute('aria-label','File preview');
   const label=document.createElement('p');label.textContent=name;section.append(label);
   if(file.type.startsWith('image/')){const image=document.createElement('img');image.src=url;image.alt=name;section.append(image);}
   else if(file.type==='application/pdf'){const frame=document.createElement('iframe');frame.src=url;frame.title=name;section.append(frame);}
   else{const note=document.createElement('p');note.textContent='Preview is unavailable for this file format. Download to inspect it.';section.append(note);}
   return section;
 }
 function clear(input){const previous=urls.get(input);if(previous){previous.node.remove();URL.revokeObjectURL(previous.url);urls.delete(input);}}
 document.addEventListener('change',event=>{const input=event.target;if(!input.matches('input[type=file]'))return;clear(input);const file=input.files?.[0];if(!file)return;
   if(file.size>10*1024*1024){announce('Preview supports files up to 10 MB. This selection has not been uploaded.');return;}
   if(!['application/pdf','image/png','image/jpeg'].includes(file.type)){announce('Preview supports PDF, PNG and JPEG. Server upload validation still applies.');return;}
   const url=URL.createObjectURL(file),node=picture(file,url,`${file.name} — selected, not uploaded yet`);input.insertAdjacentElement('afterend',node);urls.set(input,{url,node});
 });
 async function preview(link){
   let dialog=document.getElementById('private-file-preview');if(!dialog){dialog=document.createElement('dialog');dialog.id='private-file-preview';const close=document.createElement('button');close.type='button';close.textContent='Close preview';close.className='secondary';close.onclick=()=>dialog.close();dialog.append(close);document.body.append(dialog);}
   dialog.querySelector('.upload-preview')?.remove();let url;
   try{const response=await fetch(link.href,{credentials:'same-origin',cache:'no-store',headers:{Accept:'*/*'}});if(response.status===401)location.assign(window.manufacturerSignInURL?manufacturerSignInURL(new URLSearchParams(location.search).get('manufacturer')):'/accounts/login/');if(!response.ok)throw Error(response.status===401?'Your session expired. Sign in again.':'The file cannot be opened with your current access.');const file=await response.blob();if(!['application/pdf','image/png','image/jpeg'].includes(file.type))throw Error('This file format cannot be previewed. Use the original download link.');url=URL.createObjectURL(file);dialog.append(picture(file,url,link.textContent.trim()));dialog.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});dialog.showModal();}catch(error){if(url)URL.revokeObjectURL(url);announce(error.message);}
 }
 function scan(){
   for(const [input] of urls)if(!input.isConnected)clear(input);
   for(const [input,picker] of pickers)if(!input.isConnected){picker.destroy();pickers.delete(input);}
   document.querySelectorAll('input[type=date],input[type=datetime-local]').forEach(input=>{if(input._flatpickr||input.disabled||input.readOnly)return;const picker=flatpickr(input,{enableTime:input.type==='datetime-local',dateFormat:input.type==='datetime-local'?"Y-m-d\\TH:i":'Y-m-d',allowInput:true,disableMobile:true,appendTo:input.closest('dialog')||undefined,minDate:input.min||undefined,maxDate:input.max||undefined,locale:{firstDayOfWeek:1},onChange:()=>input.dispatchEvent(new Event('input',{bubbles:true}))});pickers.set(input,picker);});
   document.querySelectorAll('a[href]').forEach(link=>{if(link.dataset.previewAdded)return;const target=new URL(link.href,location.href);if(target.origin!==location.origin||!/^\/api\/.*\/(attachments|drawings|evidence|documents)\/\d+\/(?:download\/)?$/.test(target.pathname))return;link.dataset.previewAdded='true';const button=document.createElement('button');button.type='button';button.className='table-action file-preview-button';button.textContent='Preview';button.onclick=()=>preview(link);link.insertAdjacentElement('afterend',button);});
 }
 new MutationObserver(scan).observe(document.body,{childList:true,subtree:true});scan();window.addEventListener('pagehide',()=>{for(const [input] of urls)clear(input);});
})();
