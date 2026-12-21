"""Read the verified ChatGPT projection from the registered owner, including unpaired inputs.

Keep titles, files, text, credentials, restricted messages and actor secrets out of the response.
This is a local Python and CLI reader. It does not introduce an HTTP route.
"""
from contextlib import closing
import json
import re

import contribution_sources as cs
import skill_find as find
import skill_ids as ids
import skill_inventory as inv

COHORTS={
    'all':'1',
    'text':"i.disposition IN ('input','answer','unanswered')",
    'paired':"i.disposition IN ('input','answer') AND i.paired",
    'unpaired':"i.disposition='unanswered'",
    'media':"i.disposition='mediaOnly'",
    'withheld':'i.eligible=0',
    'alternate':'i.active=0',
    'prior':'i.active IS NULL',
}


def register(sub):
    a=sub.add_parser('archive',help='Inspect verified account inputs, receipt coverage and branch references')
    a.add_argument('--cohort',choices=list(COHORTS),default='all')
    a.add_argument('--query',help='Exact phrase within the indexed field of eligible inputs')
    a.add_argument('--field',choices=('title','prompt','response'),default='prompt')
    a.add_argument('--ref',help='Resolve a submission, projection, skill-reader handle or retained alias')
    a.add_argument('--conversation',help='Exact native conversation ID')
    a.add_argument('--offset',type=int,default=0)
    a.add_argument('--limit',type=int,default=12)


def summary(db):
    rows=db.execute('SELECT * FROM chatgpt_current_activity').fetchall()
    if len(rows)!=1:
        raise ValueError('single_verified_account_required')
    totals=dict(rows[0])
    edition=totals['edition']
    totals['inventory']=db.execute('SELECT count(*) FROM chatgpt_archive_threads WHERE edition=?',
                                   (edition,)).fetchone()[0]
    totals['provider_history_complete']=None
    return totals


def select(db,totals,*,cohort='all',query=None,field='prompt',ref=None,conversation=None,offset=0,limit=12):
    if (not 0<=offset<=1000000 or not 1<=limit<=50 or cohort not in COHORTS or
            field not in ('title','prompt','response') or (ref and offset)):
        raise ValueError('invalid_selection')
    params=[totals['edition']]
    parts=['i.edition=?',COHORTS[cohort]]
    if query is not None:
        if not query.strip() or len(query)>256 or '\0' in query or not re.search(r'\w',query):
            raise ValueError('use_a_specific_phrase')
        parts.append("i.eligible=1 AND i.projection IN (SELECT projection FROM chatgpt_input_fts "
                     "WHERE chatgpt_input_fts MATCH ?)")
        params.append(field+' : "'+query.replace('"','""')+'"')
    if ref is not None:
        if not ref or len(ref)>180:
            raise ValueError('invalid_reference')
        parts.append('(i.anchor_id=? OR i.projection=? OR i.occurrence=?)')
        params.extend((ref,ref,ref))
    if conversation is not None:
        if not conversation or len(conversation)>180:
            raise ValueError('invalid_conversation')
        parts.append('i.native_thread=?')
        params.append(conversation)
    tail=' FROM chatgpt_current_inputs i WHERE '+' AND '.join(parts)
    count=db.execute('SELECT count(*)'+tail,params).fetchone()[0]
    if ref and count!=1:
        raise ValueError('exact_reference_not_found')
    rows=db.execute('SELECT i.*'+tail+' ORDER BY i.sent DESC,i.projection LIMIT ? OFFSET ?',
                    (*params,limit,offset)).fetchall()
    return count,rows


def search(cfg,*,ref=None,**kwargs):
    index,head=inv.current(cfg)
    if ref and ids.ID.fullmatch(ref):
        row=find.get(index,ref)
        if row['harness']!='chatgpt':
            raise ValueError('not_an_account_input')
        ref=row['occurrence']
    with closing(cs.ro(cfg['database'])) as db:
        db.execute('BEGIN')
        totals=summary(db)
        count,rows=select(db,totals,ref=ref,**kwargs)
        verified=db.execute('SELECT verified FROM chatgpt_archive_heads WHERE edition=?',
                            (totals['edition'],)).fetchone()[0]
        pins=index['report']['sources']
        current=bool(pins.get('archive')==totals['edition'] and pins.get('projection')==verified)
        by_ref={r['occurrence']:r for r in index['rows'] if r['harness']=='chatgpt'} if current else {}
        answer=[]
        for r in rows:
            data=json.loads(r['evidence'])
            graph=data['graph']
            reader=by_ref.get(r['occurrence'])
            if current and (bool(reader)!=bool(r['eligible']) or (reader and (
                    reader['nativeThread']!=r['native_thread'] or reader['nativeInput']!=r['native_input']
                    or reader['bodyKey']!=data['selection']['authored_hash'] or
                    reader['replyMessages']!=data['reply_messages']))):
                raise ValueError('unresolved_reader_binding')
            entry=dict(anchor=r['anchor_id'],revision=r['projection'],conversation=r['native_thread'],
                  sent=r['sent'],eligible=bool(r['eligible']),kind=r['disposition'],paired=bool(r['paired']),
                  replyCount=len(data['reply_messages']),branch=r['basis'],currentPath=r['active'],
                  paths=len(graph['paths']) if graph else None,readerId=reader['id'] if reader else None)
            if ref:
                entry['resolution']=dict(input=r['message_id'],parent=r['parent'],
                    selectedMessages=data['reply_messages'],path=graph['selection'] if graph else None,
                    visibleCandidates=graph['alternates'] if graph else None,
                    assets=dict(db.execute('SELECT status,count(*) FROM chatgpt_archive_assets '
                        'WHERE edition=? AND message_id=? GROUP BY status',(totals['edition'],r['message_id']))),
                    prior=r['occurrence'] if data['prior_event'] else None,change=data['selection']['change'],
                    availableTurn=r['turn_id'],priorLabels=reader['aliases'] if reader else None)
            answer.append(entry)
    inv.approved(cfg,pins)
    if json.loads(inv.pointer(cfg).read_bytes())!=head:
        raise ValueError('changed_owner_head')
    return dict(coverage=totals,matched=count,inputs=answer,reader=head['edition'] if current else None)
