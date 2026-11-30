/* Export-only JXA bridge. No shell, network, recursive workers or Notes mutations.
 * Called sequentially by pilot_sources.py with a 90-second process deadline.
 */
function run(argv) {
  ObjC.import('Foundation');
  const app = Application('Notes');
  const op = argv[0];
  function iso(d) { return d ? d.toISOString() : null; }
  function meta(n) {
    const folder = n.container();
    return {id:n.id(), title:n.name(), folder_id:folder.id(),
      created_at:iso(n.creationDate()), modified_at:iso(n.modificationDate()),
      locked:n.passwordProtected(), shared:n.shared()};
  }
  if (op === 'accounts') return JSON.stringify(app.accounts().map(a => ({id:a.id(), name:a.name(), upgraded:a.upgraded()})));
  const account = app.accounts.byId(argv[1]);
  if (!account.exists()) throw new Error('account_not_found');
  if(op==='attachment-counts'){
    const values=account.notes.attachments.id();
    return JSON.stringify({notes:values.length,with_attachments:values.filter(a=>a.length).length,attachments:values.reduce((sum,a)=>sum+a.length,0)});
  }
  if(op==='attachment-inventory'){
    const ids=account.notes.id(), locks=account.notes.passwordProtected();
    if(locks.some(Boolean))throw new Error('bulk_locked_notes_refused');
    const dates=account.notes.modificationDate().map(iso),aid=account.notes.attachments.id(), names=account.notes.attachments.name(), cid=account.notes.attachments.contentIdentifier();
    const afterIds=account.notes.id();
    if(JSON.stringify(ids)!==JSON.stringify(afterIds)||[aid,names,cid].some(a=>a.length!==ids.length))throw new Error('unstable_attachment_inventory');
    return JSON.stringify(ids.map((id,i)=>({id:id,modified_at:dates[i],attachments:aid[i].map((a,j)=>({id:a,name:names[i][j],content_id:cid[i][j]}))})));
  }
  if(op==='save-attachment-batch'){
    const jobs=JSON.parse(ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError(argv[2],$.NSUTF8StringEncoding,null)));
    if(jobs.length>8)throw new Error('asset_batch_too_large');
    const result=[];
    const parents={};
    for(const job of jobs){
      let status='unavailable', errorCode=null;
      try{
        if(!parents[job.note_id]){const parent=account.notes.byId(job.note_id);if(parent.passwordProtected())throw new Error('locked');parents[job.note_id]=parent;}
        // Qualify the attachment through its inventoried parent and account.
        // This avoids repeated global attachment scans without widening scope.
        const a=parents[job.note_id].attachments.byId(job.id);
        app.save(a,{in:Path(job.output)});status='saved';
      }catch(e){const match=String(e).match(/\((-?\d+)\)/);errorCode=match?match[1]:'export_error';}
      result.push({id:job.id,status:status,error_code:errorCode});
      $(JSON.stringify(result)).writeToFileAtomicallyEncodingError(argv[3],true,$.NSUTF8StringEncoding,null);
    }
    return JSON.stringify(result);
  }
  if(op==='save-attachment'){
    const a=app.attachments.byId(argv[2]);
    if(!a.exists()||a.container().id()!==argv[3])throw new Error('attachment_owner_mismatch');
    app.save(a,{in:Path(argv[4])});
    return JSON.stringify({ok:true});
  }
  if (op === 'html-batch') {
    const ids=JSON.parse(ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError(argv[2],$.NSUTF8StringEncoding,null)));
    if(!ids.length||ids.length>16)throw new Error('invalid_batch_size');
    // A single-note fallback must avoid the multi-object whose/body descriptor:
    // Notes can reject that descriptor with errAEBufferTooSmall (-1741).
    // Keep the same source identity, lock and before/after checks.
    if(ids.length===1){
      const note=account.notes.byId(ids[0]);
      if(!note.exists()||note.passwordProtected())throw new Error('single_note_missing_or_locked');
      const before=iso(note.modificationDate()),html=note.body(),after=iso(note.modificationDate());
      if(before!==after||note.id()!==ids[0])throw new Error('unstable_batch');
      return JSON.stringify([{id:ids[0],html:html,before:before,after:after}]);
    }
    const notes=account.notes.whose({_or:ids.map(id=>({id:id}))});
    const actual=notes.id(), locks=notes.passwordProtected();
    if(locks.some(Boolean)||actual.length!==ids.length||actual.some(id=>ids.indexOf(id)<0))throw new Error('batch_scope_mismatch');
    const before=notes.modificationDate().map(iso), html=notes.body(), after=notes.modificationDate().map(iso), afterIds=notes.id();
    if(JSON.stringify(actual)!==JSON.stringify(afterIds)||html.length!==ids.length)throw new Error('unstable_batch');
    return JSON.stringify(actual.map((id,i)=>({id:id,html:html[i],before:before[i],after:after[i]})));
  }
  if (op === 'text-snapshot') {
    const ids=account.notes.id(), locked=account.notes.passwordProtected();
    if(locked.some(Boolean))throw new Error('bulk_locked_notes_refused');
    const before=account.notes.modificationDate().map(iso);
    const texts=account.notes.plaintext();
    const after=account.notes.modificationDate().map(iso), afterIds=account.notes.id();
    if(JSON.stringify(ids)!==JSON.stringify(afterIds)||texts.length!==ids.length)throw new Error('unstable_inventory');
    return JSON.stringify(ids.map((id,i)=>({id:id,text:texts[i],before:before[i],after:after[i]})));
  }
  if (op === 'inventory') {
    const folders = [], seen = {}, folderByNote = {};
    function walk(f, path, depth) {
      if (depth > 30) throw new Error('folder_depth_exceeded');
      const id=f.id(); if (seen[id]) return; seen[id]=true;
      const names=path.concat([f.name()]);
      folders.push({id:id, path:names, shared:f.shared()});
      f.notes.id().forEach(noteId=>{folderByNote[noteId]=id;});
      f.folders().forEach(child=>walk(child,names,depth+1));
    }
    account.folders().forEach(f=>walk(f,[],0));
    // Batch property reads avoid one Apple Event per field per note.
    const ids=account.notes.id(), titles=account.notes.name(), created=account.notes.creationDate(),
      modified=account.notes.modificationDate(), locked=account.notes.passwordProtected(), shared=account.notes.shared();
    if ([titles,created,modified,locked,shared].some(a=>a.length!==ids.length)) throw new Error('unstable_inventory');
    const notes=ids.map((id,i)=>({id:id,title:titles[i],folder_id:folderByNote[id]||null,
      created_at:iso(created[i]),modified_at:iso(modified[i]),locked:locked[i],shared:shared[i]}));
    return JSON.stringify({account:{id:account.id(),name:account.name()},folders:folders,notes:notes});
  }
  if (op === 'capture') {
    const n=account.notes.byId(argv[2]);
    if (!n.exists()) throw new Error('note_not_found');
    if(n.passwordProtected())return JSON.stringify({status:'locked',source:{id:argv[2],locked:true}});
    const inventory=JSON.parse(ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError(argv[4],$.NSUTF8StringEncoding,null)));
    let before=inventory.notes.find(row=>row.id===argv[2]);
    if(!before)throw new Error('inventory_identity_missing');
    if(before.modified_at!==iso(n.modificationDate()))before=meta(n);
    if (before.locked) return JSON.stringify({status:'locked',source:before});
    const plaintext=n.plaintext(), attachments=[];
    const afterDate=iso(n.modificationDate());
    const result={status:before.modified_at===afterDate?'captured':'unstable',source:before,
      html:null,text:plaintext,attachments:attachments,attachment_inventory_complete:false};
    function checkpoint() {
      const ok=$(JSON.stringify(result)).writeToFileAtomicallyEncodingError(argv[3]+'/capture.json',true,$.NSUTF8StringEncoding,null);
      if(!ok)throw new Error('checkpoint_failed');
    }
    checkpoint();
    try { result.html=n.body(); } catch (_) { result.html=null; }
    checkpoint();
    const list=n.attachments();
    list.forEach((a,i)=>{
      const record={id:a.id(),name:a.name(),content_id:a.contentIdentifier(),
        created_at:iso(a.creationDate()),modified_at:iso(a.modificationDate()),
        path:'asset-'+String(i).padStart(5,'0'),status:'unavailable'};
      try { record.url=a.url(); } catch (_) { record.url=null; }
      attachments.push(record); checkpoint();
      try { app.save(a,{in:Path(argv[3]+'/'+record.path)}); record.status='saved'; }
      catch (_) { record.status='unavailable'; }
      checkpoint();
    });
    result.attachment_inventory_complete=true;
    if(iso(n.modificationDate())!==before.modified_at)result.status='unstable';
    checkpoint();
    return JSON.stringify(result);
  }
  throw new Error('unknown_operation');
}
