"""A compact private text index. Store reference postings, not transcripts."""
from __future__ import annotations

from array import array
from collections import Counter,defaultdict
from contextlib import closing
from datetime import datetime,timezone
import hashlib
import math
import re
import struct
import unicodedata

import skill_decisions as rules
import skill_ids as ids
import skill_inventory as inv
import skill_rubric as vocab
import skill_paths as paths

MAGIC=b'HTURN2.0'
HEADER=struct.Struct('>8s32sII')
TERM=struct.Struct('>12sII')
POST=struct.Struct('>I')
TIER={'human':1,'response':2,'reading':4,'chapter':8}
MAX_BYTES=40*inv.MIB
STOP=frozenset(('the a an on an as about at was is of for through do i me my can you this that and or '
                'in to please could how from it be what with if by are where').split())
TOKEN=re.compile(r"[^\W_]{2,48}",re.UNICODE)


def tokens(text):
    return {w for w in TOKEN.findall(unicodedata.normalize('NFKC',text).casefold())
            if w not in STOP and (not w.isdigit() or len(w)<=5)}


def fingerprint(edition,word):
    # Compartmentalize the postings by edition. This is not encryption.
    return hashlib.blake2s(word.encode(),digest_size=12,key=bytes.fromhex(edition)).digest()


def build(ed,index):
    if len(index['rows'])>=2**28:
        raise ValueError('posting_format_limit')
    records={}
    cache={}
    num=0
    for i,row in enumerate(index['rows']):
        ref=row['occurrence']
        v=ed.items[ref]
        fields=Counter()
        def add(values,mask):
            for t in values:
                fields[t]|=mask
        add(tokens(v.request or ''),1)
        add(tokens(v.response or ''),2)
        for n in ed.reading.notes.get(ref,()):
            if n.basis=='partial':
                continue
            pin=n.pin()
            if n.kind in ('volume','chapter'):
                if pin not in cache:
                    cache[pin]=tokens(n.text)
                add(cache[pin],8)
            else:
                add(tokens(n.text),4)
        for t,bits in fields.items():
            if t not in records:
                records[t]=array('I')
            records[t].append((i<<4)|bits)
        num+=len(fields)
        if HEADER.size+TERM.size*len(records)+POST.size*num>MAX_BYTES:
            raise ValueError('private_search_budget')
    total=HEADER.size+TERM.size*len(records)+POST.size*num
    data=bytearray(total)
    HEADER.pack_into(data,0,MAGIC,bytes.fromhex(index['edition']),len(records),len(index['rows']))
    start=HEADER.size+TERM.size*len(records)
    offset=HEADER.size
    previous=b''
    for digest,t in sorted((fingerprint(index['edition'],w),w) for w in records):
        if digest==previous:
            raise ValueError('term_collision')
        previous=digest
        hits=records.pop(t)
        TERM.pack_into(data,offset,digest,start,len(hits))
        offset+=TERM.size
        for v in hits:
            POST.pack_into(data,start,v)
            start+=POST.size
    if start!=len(data):
        raise ValueError('posting_count_mismatch')
    return bytes(data)


class Terms:
    def __init__(self,raw,index):
        if len(raw)<HEADER.size or len(raw)>MAX_BYTES:
            raise ValueError('wrong_postings_length')
        header,key,self.n,self.rows=HEADER.unpack_from(raw,0)
        if (header!=MAGIC or key.hex()!=index['edition'] or self.rows!=len(index['rows']) or
                HEADER.size+self.n*TERM.size>len(raw)):
            raise ValueError('different_term_edition')
        self.raw=raw
        self.key=key.hex()

    def find(self,word):
        digest=fingerprint(self.key,word)
        lo,hi=0,self.n
        while lo<hi:
            mid=(lo+hi)//2
            k,p,q=TERM.unpack_from(self.raw,HEADER.size+mid*TERM.size)
            if k<digest:
                lo=mid+1
            elif k>digest:
                hi=mid
            else:
                if p<HEADER.size+self.n*TERM.size or p+q*POST.size>len(self.raw):
                    raise ValueError('invalid_posting_offsets')
                last=-1
                for off in range(p,p+q*POST.size,POST.size):
                    n=POST.unpack_from(self.raw,off)[0]
                    i=n>>4
                    if not last<i<self.rows or not n&15:
                        raise ValueError('invalid_posting')
                    yield i,n&15
                    last=i
                return

    def rank(self,q,*,side='any',match='all'):
        words=tokens(q)
        if len(q)>500 or not 1<=len(words)<=24:
            raise ValueError('use_1_to_24_specific_terms')
        mask=15 if side=='any' else TIER[side]
        scores,matched=Counter(),Counter()
        labels=defaultdict(Counter)
        for token in sorted(words):
            found={i:flags&mask for i,flags in self.find(token) if flags&mask}
            weight=1+math.log((self.rows+1)/(len(found)+1))
            for i,bits in found.items():
                matched[i]+=1
                scores[i]+=weight*(4*bool(bits&1)+1.4*bool(bits&2)+1.15*bool(bits&4)+.45*bool(bits&8))
                labels[i].update(k for k,m in TIER.items() if bits&m)
        return {i:(round(n,6),dict(labels[i])) for i,n in scores.items()
                if match=='any' or matched[i]==len(words)}


def term_file(cfg,index,head):
    p=inv.versioned(cfg,index['edition'],'postings')
    inv.owner_file(p)
    if p.stat().st_size>MAX_BYTES:
        raise ValueError('oversize_search_file')
    raw=p.read_bytes()
    if inv.content_hash(raw)!=head['postings']:
        raise ValueError('postings_integrity')
    return Terms(raw,index)


def get(index,label):
    if not label or not ids.ID.fullmatch(label):
        raise ValueError('exact_turn_id_required')
    result=[r for r in index['rows'] if label==r['id'] or label in r['aliases']]
    if len(result)!=1:
        raise ValueError('unknown_or_ambiguous_turn_id')
    return result[0]


def relation(a,b):
    if a['occurrence']==b['occurrence']:
        return 0,[]
    def facts(r):
        tags=[rules.parsed(t) for t in rules.practice(r['tags'])]
        return ({x[1] for x in tags},{x[3] for x in tags}-{'none','other'},set(r['projects']),
                {i for group in r['reading']['groups'].values() for i in group})
    reasons=[]
    total=0
    for left,right,(label,unit) in zip(facts(a),facts(b),(
            ('same activity',1),('subject',3),('project',6),('linked reading',8))):
        overlap=left&right
        if overlap:
            reasons.append(label)
            total+=unit*min(len(overlap),2)
    if a['conversation']==b['conversation']:
        distance=abs(a['position']-b['position'])
        total+=3+8/(distance+1)
        reasons.append('same conversation')
    return (round(total,4),reasons) if total>1 else (0,[])


def select_tags(row,family=None,code=None,role=None,topic=None,area=None):
    # All facets must target the SAME tag on an input.
    return [tag for tag in row['tags'] for f,c,r,t in [rules.parsed(tag)]
            if (not family or f==family) and (not code or c==code)
            and (not role or role==vocab.ROLES[r]) and (not topic or t==topic)
            and (not area or ('general' if t in ('none','other') else vocab.SUBJECTS[t]['area'])==area)]


def summary(row):
    fields=('id','at','timeBasis','agentBasis','harness','tags','inputKind','ownerReplyState',
            'words','replyWords','replyCount','position','conversationLength','projects')
    return {**{k:row[k] for k in fields},'notes':row['reading']['sources'],
            'evidence':[b['support'] for b in row['attribution']]}


def lookup(index, query=None, terms=None, *, offset=0,limit=25, match='all',side='any',near=None,
           project=None,agent=None,model=None,harness=None,since=None,until=None,source=None,
           status=None,order='recent',thread=None,run=None,mention=None,also=None,then=None,same_subject=False, **facets):
    if not 1<=limit<=100 or offset<0:
        raise ValueError('bad_window')
    if project and project not in index['catalog']:
        raise ValueError('unknown_project')
    if mention and mention not in ('inputs','responses','other'):
        raise ValueError('unknown_mention_group')
    if also and (also not in set(vocab.TRACK)-{'coordinate','unresolved'} or
                 not facets.get('family') or also==facets['family']):
        raise ValueError('distinct_activity_required')
    if same_subject and not then:
        raise ValueError('missing_next_activity')
    if then and then not in set(vocab.TRACK)-{'coordinate','unresolved'}:
        raise ValueError('unknown_next_activity')
    following=paths.downstream(index['rows']) if then else None
    continuations={}
    selected=(get(index,near) if near else None)
    conversation=get(index,thread)['conversation'] if thread else None
    ranking=terms.rank(query,side=side,match=match) if query else None
    for value in (since,until):
        if value:
            datetime.strptime(value,'%Y-%m-%d')
    if since and until and since>until:
        raise ValueError('invalid_date_range')
    result=[]
    dated=0
    threads=set()
    for i,r in enumerate(index['rows']):
        if ranking is not None and i not in ranking:
            continue
        if conversation and conversation!=r['conversation']:
            continue
        if run is not None and (not run or (r.get('runWindow') or {}).get('turn')!=run):
            continue
        if project and project not in r['projects']:
            continue
        if mention and (r['inputKind']!='text' or inv.mention_group(r)!=mention):
            continue
        if status and status!=r['ownerReplyState']:
            continue
        if harness and harness not in (r['harnessCode'],r['harness']):
            continue
        if agent and agent!=r['agentCode'] or model and model!=r['modelCode']:
            continue
        if source and source not in r['reading']['sources']:
            continue
        day=(r['at'] or '')[:10]
        if (since or until) and (not day or since and day<since or until and day>until):
            continue
        tags=select_tags(r,**facets)
        # --also is an independent activity on this *same* human message.
        # The starting tag alone supplies role, subject and follow-up facets.
        if not tags or (also and not select_tags(r,family=also)):
            continue
        if then:
            subjects=({rules.parsed(t)[3] for t in rules.practice(tags)}-{'none','other'}
                      if same_subject else None)
            found=next(paths.subsequent(following.get(r['occurrence'],()),then,topics=subjects),None)
            if not found:
                continue
            step,other,tag=found
            continuations[i]=dict(steps=step,id=other['id'],tag=tag,at=other['at'])
        if selected:
            score,why=relation(selected,r)
            if not score:
                continue
        else:
            score,why=0,[]
        if ranking is not None:
            score+=ranking[i][0]
        threads.add(r['conversation'])
        dated+=bool(r['at'])
        result.append((score,why,tags,i))
    if thread:
        result.sort(key=lambda entry:index['rows'][entry[-1]]['position'])
    else:
        result.sort(key=lambda x:(-x[0],not bool(index['rows'][x[-1]]['at']),
                                  x[-1] if order=='earliest' else -x[-1]))
    hits=[]
    for score,why,tags,i in result[offset:offset+limit]:
        hit=summary(index['rows'][i])
        hit['matches']=tags
        if then:
            hit['following']=continuations[i]
        if selected:
            hit['relatedBy']=why
        if ranking is not None:
            hit['termMatches']=ranking[i][1]
        hits.append(hit)
    return dict(edition=index['edition'],total=len(result),conversations=len(threads),dated=dated,
                undated=len(result)-dated,offset=offset,next=(
                    offset+limit if offset+limit<len(result) else None),hits=hits)


def from_selection(index,selection,**filters):
    """Apply a public map selection to this exact private edition, without an external resolver."""
    if (not isinstance(selection,str) or len(selection)>240 or
            not re.fullmatch(r'hpt1:[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+){6}',selection)):
        raise ValueError('invalid_map_selection')
    _,family,role,area,topic,relation,n,edition=selection.split(':')
    if not re.fullmatch('[0-9a-f]{64}',edition) or edition!=index['edition']:
        raise ValueError('different_map_edition')
    actions=set(vocab.TRACK)-{'coordinate','unresolved'}
    if (family not in actions or role not in ('all','q','d','r') or
            area not in {'all','general',*(v['area'] for v in vocab.SUBJECTS.values())} or
            topic not in ({'all',*vocab.SUBJECTS}-{'other'}) or
            (area!='all' and topic!='all') or not re.fullmatch(r'0|[1-9][0-9]{0,8}',n)):
        raise ValueError('invalid_map_selection')
    args={'family':family}
    for k in ('limit','offset','order'):
        if k in filters:
            args[k]=filters.pop(k)
    if (filters.pop('side','any')!='any' or filters.pop('match','all')!='all' or
            any(x is not None and x is not False for x in filters.values())):
        raise ValueError('use_map_selection_without_extra_filters')
    if area!='all':
        args['area']=area
    if topic!='all':
        args['topic']=topic
    if role!='all':
        args['role']=vocab.ROLES[role]
    if relation!='all':
        mode,_,other=relation.partition('-')
        if (other not in actions or area!='all' or topic!='all' or
                mode not in ('then','same','also') or mode=='also' and
                (role!='all' or other==family)):
            raise ValueError('invalid_map_relation')
        args['also' if mode=='also' else 'then']=other
        args['same_subject']=mode=='same'
    result=lookup(index,**args)
    if result['total']!=int(n):
        raise ValueError('map_selection_count_mismatch')
    return dict(result,selection=selection)
