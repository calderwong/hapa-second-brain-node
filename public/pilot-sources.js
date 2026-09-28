'use strict';
const el=id=>document.getElementById(id);
const headers={'Content-Type':'application/json','X-Hapa-Pilot-Intent':'owner-read'};
el('query').value=new URLSearchParams(location.search).get('q')||'';
let selected=null, sequence=0;
async function session(){
  const r=await fetch('/v1/pilots/session',{method:'POST',headers,credentials:'same-origin',cache:'no-store'});
  if(!r.ok)throw Error('Owner session unavailable. Open this page at http://127.0.0.1:8767.');
}
async function read(data,retry=true){
  const r=await fetch('/v1/pilots/read',{method:'POST',headers,credentials:'same-origin',cache:'no-store',body:JSON.stringify(data)});
  const result=await r.json();
  if(r.status===401&&result.pre_dispatch&&retry){await session();return read(data,false);}
  if(!r.ok||!result.ok)throw Error(result.error||'Read failed');return result;
}
async function search(){
  el('feedback').textContent='Searching the private archive…';
  try{
    const result=await read({op:'search',query:el('query').value,limit:100});
    el('results').replaceChildren();
    for(const item of result.items){
      const button=document.createElement('button');button.className='note';
      const title=document.createElement('strong');title.textContent=item.title||'Untitled';
      const detail=document.createElement('span');detail.textContent=item.fidelity+' · '+item.excerpt.slice(0,100);
      button.append(title,detail);button.onclick=()=>{for(const b of el('results').children)b.removeAttribute('aria-current');button.setAttribute('aria-current','true');show(item.source_id);};el('results').append(button);
    }
    el('feedback').textContent=result.items.length+' results shown (maximum 100).';
  }catch(e){el('feedback').textContent=e.message;}
}
async function show(source_id,revision_id){
  const request=++sequence;el('body').textContent='Loading preserved source…';el('assets').replaceChildren();
  try{
    const {item}=await read({op:'item',source_id,...(revision_id?{revision_id}:{})});
    if(request!==sequence)return;selected=source_id;
    el('title').textContent=item.title||'Untitled';el('body').textContent=item.text;el('body').scrollTop=0;
    if(window.matchMedia('(max-width:780px)').matches)el('inspector').scrollIntoView({behavior:'instant',block:'start'});
    const s=item.metadata.source;
    el('meta').textContent=(s.folder_path||[]).join(' / ')+' · Created: '+(s.created_at||'unknown')+' · Modified: '+(s.modified_at||'unknown');
    el('fidelity').textContent='Capture: '+item.fidelity+' · Exact source ID: '+source_id;
    el('revision').replaceChildren();el('revision').disabled=false;
    item.revisions.forEach(id=>{const o=document.createElement('option');o.value=id;o.textContent=id;o.selected=id===item.id;el('revision').append(o);});
    item.metadata.assets.forEach((a,index)=>{const li=document.createElement('li');li.textContent=(a.name||a.id)+' — '+a.status+(a.bytes!=null?' · '+a.bytes+' bytes':'');
      if(a.status==='saved'){const b=document.createElement('button');b.textContent='Save attachment';b.onclick=()=>download(source_id,item.id,index,a.name,b);li.append(b);}el('assets').append(li);});
    if(!item.metadata.assets.length){const li=document.createElement('li');li.textContent=item.metadata.attachment_inventory_complete?'No attachments reported by Notes.':'Attachment inventory is pending; preserved text is available.';el('assets').append(li);}
  }catch(e){if(request===sequence)el('body').textContent=e.message;}
}
async function download(source_id,revision_id,asset_index,name,button,retry=true){
  button.disabled=true;button.textContent='Loading…';
  try{
    const r=await fetch('/v1/pilots/read',{method:'POST',headers,credentials:'same-origin',cache:'no-store',body:JSON.stringify({op:'asset',source_id,revision_id,asset_index})});
    if(!r.ok){const d=await r.json();if(r.status===401&&d.pre_dispatch&&retry){await session();return await download(source_id,revision_id,asset_index,name,button,false);}throw Error(d.error||'Attachment read failed');}
    const url=URL.createObjectURL(await r.blob()),a=document.createElement('a');a.href=url;a.download=name||'attachment';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    button.textContent='Save attachment';
  }catch(e){button.textContent='Retry attachment';el('feedback').textContent=e.message;}
  finally{button.disabled=false;}
}
async function refresh(){
  el('status').textContent='Checking archive status…';
  try{const data=await read({op:'status'});const c=data.coverage||{},r=data.latest_run||{};el('status').textContent=data.counts.sources+' sources · '+data.counts.revisions+' capture revisions'+(c.saved_attachments!=null?' · '+c.saved_attachments+' saved attachments':'')+(c.unavailable_attachments?' · '+c.unavailable_attachments+' attachments unavailable':'')+' · Latest import: '+(r.status||'none')+(r.processed!=null?' ('+r.processed+'/'+r.total+')':'');await search();}
  catch(e){el('status').textContent=e.message;}
}
el('search').onsubmit=e=>{e.preventDefault();search();};el('refresh').onclick=refresh;
el('revision').onchange=()=>show(selected,el('revision').value);
session().then(refresh).catch(e=>{el('status').textContent=e.message;});
