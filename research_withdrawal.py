"""Exact, explicit research-projection withdrawal. No erasure or worker dispatch."""
import argparse,hashlib,json,re,sqlite3,time
from datetime import datetime,timezone
from pathlib import Path

CONTRACT='hapa.research-withdrawal/v1'

def sha(value):return hashlib.sha256(value.encode() if isinstance(value,str) else value).hexdigest()

def document(request):
    fields={'contract','owner','article','source_root','source_path','delivery_run','author','reason','requested_at'}
    if set(request)!=fields or request['contract']!=CONTRACT or request['owner']!='hapa-dreamer':raise ValueError('invalid withdrawal request')
    for k,n in [('source_root',1024),('source_path',200),('delivery_run',200),('author',200),('reason',1000),('requested_at',80)]:
        if not isinstance(request[k],str) or not 1<=len(request[k].strip())<=n:raise ValueError('invalid '+k)
    a=request['article']
    if set(a)!={'slug','article_id','revision','body_sha256','article_type'} or a['article_type']!='research':raise ValueError('exact research identity required')
    if not re.fullmatch(r'hapa-dreamer-research-[a-z0-9-]+',a['slug']):raise ValueError('invalid research slug')
    if a['article_id']!='article:'+hashlib.sha1(a['slug'].encode()).hexdigest()[:16]:raise ValueError('article identity mismatch')
    if any(not re.fullmatch('[a-f0-9]{64}',a[k]) for k in ['revision','body_sha256']):raise ValueError('exact revision required')
    title='Withdrawn research · '+a['slug']
    body='\n'.join(['# Withdrawn research','','This current research projection was explicitly withdrawn. It is not an active knowledge finding.',
        '', 'Reason: '+request['reason'],'Requested by: '+request['author'],'Requested at: '+request['requested_at'],
        'Delivery: '+request['delivery_run'],'Original revision: '+a['revision'],
        '', 'The native owner retains prior revision history. This notice is not deletion, canon, or permission to reuse restricted source content.'])+'\n'
    meta={'manager':CONTRACT,'owner':request['owner'],'source_root':request['source_root'],'source_path':request['source_path'],
          'body_sha256':sha(body),'article_type':'research','withdrawal':request}
    revision=sha(json.dumps([a['slug'],title,body,meta],sort_keys=True,ensure_ascii=False))
    return {'slug':a['slug'],'article_id':a['article_id'],'article_type':'research','revision':revision,'body_sha256':sha(body),'title':title,'body':body,'metadata':meta}

def withdraw(con,request,apply=False):
    d=document(request);a=request['article'];con.row_factory=sqlite3.Row
    con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
    try:
        size=con.execute('SELECT length(CAST(body_md AS BLOB)),length(CAST(related_json AS BLOB)) FROM wiki_articles WHERE slug=?',(a['slug'],)).fetchone()
        if not size or any(n is None or n>262144 for n in size):raise ValueError('existing bounded article required')
        old=con.execute('SELECT * FROM wiki_articles WHERE slug=?',(a['slug'],)).fetchone();m=json.loads(old['related_json'])
        actual=sha(json.dumps([old['slug'],old['title'],old['body_md'],{k:v for k,v in m.items() if k!='digest'}],sort_keys=True,ensure_ascii=False))
        if actual!=m.get('digest') or old['article_id']!=a['article_id'] or old['article_type']!='research':raise ValueError('article changed outside owner')
        if m.get('manager')==CONTRACT:
            if m.get('withdrawal')!=request or actual!=d['revision']:raise ValueError('different withdrawal already owns this article')
        else:
            if (m.get('manager'),m.get('owner'),m.get('source_root'),m.get('source_path'),actual,m.get('body_sha256'))!=('hapa.protocol-index/v1',request['owner'],request['source_root'],request['source_path'],a['revision'],a['body_sha256']):
                raise ValueError('original article revision or source ownership changed')
            retained=con.execute('SELECT substr(body_md,1,262145),substr(metadata_json,1,262145) FROM protocol_document_revisions WHERE revision_id=? AND slug=?',(a['revision'],a['slug'])).fetchone()
            if not retained or retained[0]!=old['body_md'] or json.loads(retained[1])!=m:raise ValueError('exact prior revision history required')
        summary='Withdrawn research projection. Reason and attribution retained; prior revision remains owner-held.'
        fts=con.execute('SELECT title,summary,body_md FROM article_fts WHERE article_id=? LIMIT 2',(a['article_id'],)).fetchall()
        if len(fts)>1:raise ValueError('duplicate search projections need owner reconciliation')
        changed=actual!=d['revision'] or len(fts)!=1 or tuple(fts[0])!=(d['title'],summary,d['body'])
        if apply and changed:
            at=datetime.now(timezone.utc).isoformat();meta={**d['metadata'],'digest':d['revision']}
            con.execute('INSERT OR IGNORE INTO protocol_document_revisions VALUES(?,?,?,?,?,?,?)',(d['revision'],d['slug'],request['owner'],d['title'],d['body'],json.dumps(meta),at))
            con.execute('UPDATE wiki_articles SET title=?,summary=?,body_md=?,related_json=?,updated_at=? WHERE slug=?',(d['title'],summary,d['body'],json.dumps(meta),at,d['slug']))
            con.execute('DELETE FROM article_fts WHERE article_id=?',(a['article_id'],))
            con.execute('INSERT INTO article_fts(article_id,title,summary,body_md) VALUES(?,?,?,?)',(a['article_id'],d['title'],summary,d['body']))
        con.commit()
        return {'ok':True,'contract':CONTRACT,'applied':apply,'changed':int(changed),'fresh':bool(apply or not changed),
                'documents':[{k:d[k] for k in ['slug','article_id','article_type','revision','body_sha256']}],
                'state':'withdrawn' if apply or not changed else 'withdrawal_ready','history_retained':True,'erasure':False}
    except BaseException:con.rollback();raise

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-root',required=True);p.add_argument('--manifest',required=True);p.add_argument('--db',required=True);p.add_argument('--apply',action='store_true');p.add_argument('--check',action='store_true');a=p.parse_args()
    if a.apply and a.check:p.error('choose apply or check')
    root=Path(a.source_root);manifest=Path(a.manifest);db=Path(a.db)
    for path in [root,manifest,db]:
        if not path.is_absolute() or path.resolve()!=path:raise ValueError('exact absolute paths required')
    if manifest.parent!=root or not manifest.is_file() or manifest.stat().st_size>8192 or not db.is_file():raise ValueError('existing bounded request/database required')
    request=json.loads(manifest.read_text());d=document(request);notice=root/'dossier.md'
    if notice.resolve()!=notice or not notice.is_file() or notice.stat().st_size>8192 or notice.read_text()!=d['body']:raise ValueError('prepared notice differs')
    with sqlite3.connect(db.as_uri()+('?mode=rw' if a.apply else '?mode=ro'),uri=True,timeout=3) as con:
        deadline=time.monotonic()+15;con.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
        if not a.apply:con.execute('PRAGMA query_only=ON')
        report=withdraw(con,request,a.apply)
    print(json.dumps(report));return 2 if a.check and not report['fresh'] else 0

if __name__=='__main__':raise SystemExit(main())
