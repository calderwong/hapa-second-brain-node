"""Compile a sealed, owner-only turn catalog. No transcripts or media in the catalog."""
from collections import Counter,defaultdict
from contextlib import closing
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys

import contribution_sources as cs
import contribution_metrics as cm
import skill_actions as sa
import skill_decisions as rules
import skill_evidence as evidence_rules
import skill_paths as paths
import skill_purpose as purpose
import skill_ids as ids
import skill_readings as reading
import skill_sources as src
import skill_study as study
from skill_judge import compact,sha

SCHEMA='hapa.owner-skill-index/2'
MIB=1024*1024
MAX=128*MIB
MAX_INDEX=96*MIB
MAX_ON_DISK=38*MIB
KINDS=('luna','ornith','sol','sol61','chapter','volume')


def reference_items(db, ed):
    """Exact authored-input joins only. An inferred link is a lead, never causal proof."""
    out=defaultdict(lambda:dict(cards=[],wisdom=[],learning=0,results=0,examples=0))
    links={}
    for v in ed.items.values():
        tid=v.owner_turn or v.turn
        if not tid or not v.message:
            continue
        if tid in links:
            raise ValueError('ambiguous_owner_turn')
        links[tid]=v
    for tid,mid,body in db.execute("""select t.turn_id,t.user_message_id,m.content_text
                         from ai_chat_turns t join ai_chat_messages m on m.message_id=t.user_message_id
                         where m.role='user' and t.platform=m.platform and t.thread_id=m.thread_id"""):
        v=links.get(tid)
        if v and v.message==mid and src.checksum(body or '')==v.digest:
            out[v.ref]
    links={k:v.ref for k,v in links.items() if v.ref in out}
    for table,name in (('turn_result_links','results'),('turn_learning_links','learning'),('turn_skill_examples','examples')):
        for tid,num in db.execute('select turn_id,count(*) from '+table+' group by turn_id'):
            if tid in links:
                out[links[tid]][name]=num
    for tid,cid in db.execute('select turn_id,card_id from hapa_turn_cards order by card_id'):
        if tid in links:
            out[links[tid]]['cards'].append(cid)
    for cid,tids in db.execute('select wisdom_card_id,source_turn_ids_json from turn_wisdom_cards order by wisdom_card_id'):
        for tid in sorted(set(json.loads(tids or '[]'))):
            if tid in links:
                out[links[tid]]['wisdom'].append(cid)
    return dict(out)


def placements(ed):
    rows={}
    for conversation,group in ids.by_source(ed):
        for i,v in enumerate(group):
            if v.ref in rows:
                raise ValueError('repeated_message')
            rows[v.ref]=(conversation,i+1,len(group))
    return rows


def anchors_for(v,project_match):
    acts=rules.direct(v.request,projects=project_match) if v.request else []
    direct=sorted(project_match.match(sa.clean(v.request))) if v.request else []
    return acts,direct


def mention_group(row):
    """One group per input. Human mentions take precedence over linked replies."""
    return 'inputs' if row['projects'] else 'responses' if row['replyProjects'] else 'other'


def note_packet(material):
    """Visible interpretation data for both the reader and its offline verifier."""
    return [dict(lane=n.kind,id=n.identifier,source=n.source,
                 basis=n.basis,chapter=n.chapter,revision=n.revision,signals=list(n.signals),
                 text=reading.brain.scrub_sensitive_text(n.text)) for n in material]


def note_print(notes):
    # Only these fields are rendered. Original interpretation pins remain separate.
    return cs.digest(json.dumps([[v[k] for k in ('lane','basis','text','id','source','chapter','revision')]
                      for v in note_packet(notes)],separators=(',',':'),ensure_ascii=False)) if notes else None


def lineage(notes):
    groups=defaultdict(set)
    marks=defaultdict(set)
    signs=rules.signal_map(notes)
    for n in notes:
        if n.kind not in KINDS:
            raise ValueError('unsupported_reading_lane')
        marks[n.kind].add(n.basis)
        if n.kind in ('chapter','volume'):
            groups[n.kind].add(n.identifier)
    return dict(sources={k:sorted(v) for k,v in sorted(marks.items())},
                signals=signs,groups={k:sorted(v) for k,v in sorted(groups.items())},
                displayDigest=note_print(notes),
                interpretation=src.key(sorted(n.pin() for n in notes)))


def create_row(item,place,notes,linked,project_match,primary,context,review,*,actor_records=None,previous=None,statements=()):
    acts,projects=anchors_for(item,project_match)
    readings=(item,primary,context,acts,notes,review)
    if actor_records is None:
        tags,basis,first,later=rules.resolve(*readings)
    else:
        tags,basis,first,later=evidence_rules.reconcile(*readings,actor_records,statements=statements)
    reply=item.response or ''
    # Reported activity on the assistant side is a context cue. Never a human tag.
    responses=sorted({a[0] for a in sa.analyze(reply,speaker='assistant')}) if reply else []
    reply_projects=sorted(project_match.match(reply)-set(projects)) if reply else []
    r=ids.locator(item)
    r.update(conversation=place[0],position=place[1],conversationLength=place[2],
             words=cs.count_words(item.request),replyWords=cs.count_words(reply),
             replyCount=len(item.reply_parts),responseHash=cs.digest(reply) if reply else None,
             tags=tags,attribution=basis,primary=first,contextual=later,
             previous=previous,actorChecks=evidence_rules.actions(actor_records or (),acts),
             actorWindows=[p['window'] for p in actor_records or ()],
             inputCharacters=len(item.request or ''),
             statements=[dict(start=u['a'],end=u['b'],labels=u['labels'],window=u['window'])
                         for u in statements],
             sourceWindows=[p['window'] for p in primary],
             contextWindow=context['window'] if context else None,
             sourceLabels=sorted({x[0] for x in acts}),
             projects=projects,replyProjects=reply_projects,reportedByAssistant=responses,
             matches=linked,reading=lineage(notes),ownerReview=review['id'] if review else None)
    if item.paired and (not r['replyCount'] or not r['responseHash']):
        raise ValueError('missing_reply_boundaries')
    return r


def evidence(rows,record,ed,methods):
    tally=Counter()
    for row in rows:
        text=row['inputKind']=='text'
        tally['placements']+=1
        tally['roleRead']+=int(bool(row.get('actorWindows')))
        tally['statementInputs']+=int(bool(row.get('statements')))
        tally['statementsRead']+=len(row.get('statements',()))
        tally['statementLabels']+=sum(bool(a.get('unit')) for a in row['attribution'])
        tally['anchoredLabels']+=sum(bool(a.get('unit') or a.get('clause')) for a in row['attribution'])
        tally['linkedPrevious']+=int(bool(row.get('previous')))
        tally['textInputs']+=int(text)
        tally['nontext']+=int(not text)
        tally['inputWords']+=row['words']
        tally['textReplyWords']+=row['replyWords'] if text else 0
        tally['visibleReplyWords']+=row['replyWords']
        tally['textPairs']+=int(row['paired'] and text)
        tally['referencePairs']+=int(row['paired'] and not text)
        tally['dated']+=int(bool(row['at']))
        tally['intervals']+=int(row['timeBasis']=='interval')
        tally['replyParts']+=row['replyCount']
        tally['finalParts']+=row['replyPhases'].count('F')
        tally['commentaryParts']+=row['replyPhases'].count('C')
        tally['withSignals']+=int(bool(row['reading']['signals']))
        tally['withReadings']+=int(bool(row['reading']['sources']))
        tally['withFullReading']+=int(any('linked' in v for v in row['reading']['sources'].values()))
        tally['overlappingPasses']+=int(len(row['reading']['sources'].keys()&{'sol','sol61','luna','ornith'})>1)
        tally['hasCard']+=int(bool(row['matches'] and row['matches']['cards']))
        tally['directActs']+=int(bool(row['sourceLabels']))
        tally['reportedByAssistant']+=int(bool(row['reportedByAssistant']))
    tally['conversations']=len({r['conversation'] for r in rows})
    tally['textConversations']=len({r['conversation'] for r in rows if r['inputKind']=='text'})
    tally['pairedConversations']=len({r['conversation'] for r in rows if r['paired'] and r['inputKind']=='text'})
    return dict(measured=dict(tally),sources=record,methods=methods,labels=dict(ed.count),
                reconciliation=getattr(ed,'reconciliation',None),
                reading=dict(ed.reading.coverage),scopes=ed.reading.scopes,
                stages=dict(Counter(r['ownerReplyState'] for r in rows)),
                agency=dict(Counter(r['agentBasis'] for r in rows)),
                clocks=dict(Counter(r['timeBasis'] for r in rows)),
                support=dict(Counter(a['support'] for r in rows for a in r['attribution'])),
                lanes={k:sum(k in r['reading']['sources'] for r in rows) for k in KINDS})


def methods():
    base=Path(__file__).resolve().parent
    files=('skill_sources.py','skill_readings.py','skill_alignment.py','skill_study.py','skill_actions.py',
           'skill_grammar.py','skill_decisions.py','skill_ids.py','skill_mine.py','skill_refresh.py',
           'skill_purpose.py','skill_intent.py','skill_focus.py','skill_evidence.py','skill_paths.py',
           'skill_topics.json','skill_runs.py','skill_scaffold.py','skill_judge.py','skill_rubric.py','skill_inventory.py',
           'contribution_metrics.py','contribution_sources.py','contribution_report.py')
    return dict(first=study.first.version(),context=study.context_version(),decisions=rules.SCHEMA,
                roles=purpose.intent.version(),statements=purpose.focus.version(),evidence=evidence_rules.REVISION,
                implementation={f:reading.file_pin(base/f) for f in files})


def compile_index(cfg,ed,previous=None,progress=None):
    human,related=study.aligned(ed,cfg['target'])
    actor=purpose.aligned(ed,cfg['target'])
    parts=purpose.aligned(ed,cfg['target'],spans=True)
    ancestors=paths.links(ed)
    place=placements(ed.items)
    changed=rules.corrections(cfg.get('corrections'),ed.items)
    with closing(cs.ro(cfg['database'])) as db:
        db.execute('BEGIN')
        proof=reference_items(db,ed)
    match=cm.Names(ed.projects)
    rows=[]
    for ref,v in sorted(ed.items.items(),key=lambda item:ids.handle(item[1])):
        row=create_row(v,place[ref],ed.reading.notes.get(ref,()),proof.get(ref),match,
                       human.get(ref,()),related.get(ref),changed.get(ref),
                       actor_records=actor.get(ref,()),previous=ancestors.get(ref),statements=parts.get(ref,()))
        row['noteRoute']=reading.route(ed.reading,ref)
        rows.append(row)
        if progress and len(rows)%2000==0:
            progress({'indexed':len(rows)})
    aliases=ids.alias_table(rows,previous['rows'] if previous else ())
    for row in rows:
        row['aliases']=aliases.get(row['occurrence'],[])
    report=evidence(rows,ed.pins,ed,methods())
    stamp=max(r['at'] for r in rows if r['at'])
    holds=sorted(ed.reading.withheld)
    edition=src.key(SCHEMA,ed.pins,report['methods'],holds,[sha(compact(r)) for r in rows])
    doc=dict(schema=SCHEMA,edition=edition,rows=rows,report=report,readingHolds=holds,
             through=stamp,scopeAt=ed.scope['at'],legend=ids.legend(rows),
             catalog=[r['key'] for r in ed.projects])
    validate(doc)
    return doc


def validate_statements(row):
    units=row['statements']
    if units and (row['inputKind']!='text' or not 2<=len(units)<=12):
        raise ValueError('wrong_statement_count')
    windows=set()
    end=0
    for unit in units:
        a,b=unit['start'],unit['end']
        if not end<=a<b<=row['inputCharacters'] or not re.fullmatch('[0-9a-f]{64}',unit['window']):
            raise ValueError('wrong_statement_position')
        purpose.intent.validate(unit['labels'])
        windows.add((a,b))
        end=b
    for check in row['attribution']:
        if check.get('unit') and tuple(check['unit']) not in windows:
            raise ValueError('unverified_statement')


def validate(doc):
    if doc['schema']!=SCHEMA or not re.fullmatch('[0-9a-f]{64}',doc['edition']):
        raise ValueError('wrong_index_version')
    prior=''
    known={}
    labels=set()
    for row in doc['rows']:
        if row['id']<=prior:
            raise ValueError('wrong_chronology')
        prior=row['id']
        ref=row['occurrence']
        if ref in known:
            raise ValueError('duplicate_row')
        known[ref]=row
        for label in [row['id'],*row['aliases']]:
            m=ids.ID.fullmatch(label)
            if label in labels or not m or m[1]!=ref[:24]:
                raise ValueError('ambiguous_label')
            labels.add(label)
        study.first.verify_row(row)
        if 'statements' in doc['report'].get('methods',{}):
            validate_statements(row)
        trace=row.get('runWindow')
        if trace:
            import skill_runs
            n=len(skill_runs.positions(trace,trace['archiveCount']))
            if row['harness']!='codex' or row['paired'] and n!=row['replyCount']:
                raise ValueError('inconsistent_turn_relationship')
        if (len(row['tags'])!=len(row['attribution']) or
                bool(row['paired'])!=bool(row['replyCount']) or
                len(row['replyPhases'])!=row['replyCount'] or
                set(row['replyPhases'])-set('CFU') or
                row['inputKind']!='text' and rules.practice(row['tags'])):
            raise ValueError('wrong_evidence_scope')
    if 'roles' in doc['report'].get('methods',{}):
        if any((r['inputKind']=='text')!=bool(r.get('actorWindows')) for r in doc['rows']):
            raise ValueError('wrong_role_coverage')
        paths.downstream(doc['rows'])
    if len(known)!=doc['report']['measured']['placements']:
        raise ValueError('row_coverage_mismatch')


def approved(cfg, pins):
    """Reading policy must remain current at both compilation and retrieval."""
    sys.path.insert(1,str(cfg['registry'].resolve(strict=True).parents[1]))
    sys.path.insert(2,str(cfg['ledger'].resolve(strict=True)))
    with reading.gateway(cfg['registry']) as g:
        if pins['policy']!=g.pin or pins['registry']!=reading.file_pin(cfg['registry']):
            raise ValueError('source_policy_changed')


def owner_file(path):
    cm.require_home(path)
    if path.is_symlink() or (path.exists() and (path.stat().st_mode&0o077 or not path.is_file())):
        raise ValueError('invalid_private_target')


def size(root):
    return sum(f.stat().st_size for f in root.rglob('*') if not f.is_symlink() and f.is_file())


def store(path,raw,*,replace=False):
    owner_file(path)
    if path.exists() and not replace:
        if path.read_bytes()!=raw:
            raise ValueError('would_replace_different_content')
        return
    if size(path.parent)+len(raw)>MAX:
        raise ValueError('private_workspace_limit')
    tmp=path.with_name('.'+path.name+'.pending')
    owner_file(tmp)
    with tmp.open('xb') as f:
        os.chmod(tmp,0o600)
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    if replace:
        os.replace(tmp,path)
    else:
        os.link(tmp,path)
        tmp.unlink()


def content_hash(data):
    return hashlib.sha256(data).hexdigest()


def pack(index):
    raw=compact(index).encode()
    if len(raw)>MAX_INDEX:
        raise ValueError('index_expansion_limit')
    packed=gzip.compress(raw,compresslevel=5,mtime=0)
    if len(packed)>MAX_ON_DISK:
        raise ValueError('compressed_index_limit')
    return packed


def pointer(cfg):
    p=cfg['target']/'current-skills.private.json'
    owner_file(p)
    return p


def versioned(cfg,edition,suffix='json.gz'):
    if not re.fullmatch('[0-9a-f]{64}',edition):
        raise ValueError('wrong_edition')
    return cfg['target']/('skills-'+edition[:18]+'.private.'+suffix)


def current(cfg, *, check=True):
    p=pointer(cfg)
    if p.stat().st_size>32768:
        raise ValueError('invalid_pointer')
    head=json.loads(p.read_bytes())
    path=versioned(cfg,head['edition'])
    owner_file(path)
    if path.stat().st_size>MAX_ON_DISK:
        raise ValueError('owner_index_limit')
    data=path.read_bytes()
    if content_hash(data)!=head['sha256']:
        raise ValueError('owner_index_integrity')
    with gzip.GzipFile(fileobj=io.BytesIO(data),mode='rb') as f:
        raw=f.read(MAX_INDEX+1)
    if len(raw)>MAX_INDEX:
        raise ValueError('owner_index_expansion')
    doc=json.loads(raw)
    if doc['edition']!=head['edition']:
        raise ValueError('edition_change')
    validate(doc)
    if check:
        approved(cfg,doc['report']['sources'])
    return doc, head
