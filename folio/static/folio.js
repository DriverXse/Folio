'use strict';
document.querySelector('[data-switch]')?.addEventListener('change',event=>location.assign(event.target.value));
document.querySelector('[data-print]')?.addEventListener('click',()=>window.print());
for(const form of document.querySelectorAll('form.write')){
  const status=form.querySelector('.feedback');
  let dirty=false;
  function guard(event){ if(dirty){event.preventDefault();event.returnValue='';} }
  window.addEventListener('beforeunload',guard);
  form.addEventListener('input',()=>{dirty=true;status.textContent='Unsaved changes';});
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    const button=form.querySelector('button[type=submit],button:not([type])');
    button.disabled=true;
    const data=new FormData(form);
    if(form.querySelector('[name=section]')) data.set('sections',data.getAll('section').join('|'));
    try{
      const response=await fetch(form.action,{method:'POST',body:data,headers:{Accept:'application/json'}});
      const result=await response.json();
      if(!response.ok) throw new Error(result.error||'Save failed.');
      dirty=false;
      location.assign(result.url);
    }catch(error){
      status.textContent=error instanceof TypeError?'Save unconfirmed. Your entries are here. Reconnect and retry.':'Changes not saved. '+error.message;
      button.disabled=false;
    }
  });
}
const search=document.querySelector('#search');
search?.addEventListener('submit',async event=>{
  event.preventDefault();
  const target=document.querySelector('#hits');
  try{
    const response=await fetch('/api/search?'+new URLSearchParams(new FormData(search)));
    if(!response.ok)throw new Error();
    const hits=await response.json();
    target.replaceChildren();
    for(const hit of hits){
      const a=document.createElement('a');
      a.className='row';a.href=hit.url;a.textContent=hit.client+' · '+hit.title;
      target.append(a);
    }
    if(!hits.length)target.textContent='No matching records.';
  }catch{target.textContent='Search unavailable. Try again.';}
});

document.addEventListener('submit', async event => {
  const form = event.target;
  const target = new URL(form.getAttribute('action') || location.href,location.href);
  if (form.method !== 'post' || !/^\/(practice|documents|access)\b/.test(target.pathname)) return;
  event.preventDefault();
  const button = event.submitter;
  let status = form.querySelector('.feedback');
  if (!status) {status = document.createElement('p'); status.className='feedback'; status.setAttribute('role','status'); form.append(status);}
  const fields = new FormData(form);
  if (button?.name) fields.set(button.name,button.value);
  if (!form.dataset.request) form.dataset.request = crypto.randomUUID();
  fields.set('_request',form.dataset.request);
  if (button) button.disabled=true;
  try {
    const logo=form.querySelector('[data-logo]')?.files[0];
    if (form.querySelector('[data-clear-logo]')?.checked) fields.set('logo','');
    else if (logo) {
      if (logo.type!=='image/png' || logo.size>70000) throw Error('Choose a PNG logo under 70 KB.');
      const url=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(logo);});
      fields.set('logo',url);
    }
    const res = await fetch(target,{method:'POST',headers:{Accept:'application/json'},body:fields});
    if (!res.ok) {const err=await res.json();throw Error(err.error||'Check your entries.');}
    if (res.redirected) {location.assign(res.url);return;}
    const html=new DOMParser().parseFromString(await res.text(),'text/html');
    const main=html.querySelector('main');
    if (!main) throw Error('Reopen the workspace to verify the saved record.');
    document.body.replaceChildren(main);
    window.scrollTo(0,0);
  } catch(error) {
    status.textContent=error instanceof TypeError?'Save unconfirmed. Your input is here. Reconnect and retry.':'Changes not saved. '+error.message;
    if(button) button.disabled=false;
  }
});

