"""Reconcile two views of one human utterance, preserving alternatives privately.

All decisions are interpretations unless an explicit owner correction is supplied.
The counts measure interaction and articulation, never proficiency or delivery.
"""
from collections import defaultdict
import json
import re

import skill_actions as cue
import skill_mine as mine
from skill_judge import parse_tag,compact,sha
from skill_rubric import CODES,ROLES

SCHEMA='hapa.turn-interpretation/2'
ROLES_TO_CODE={v:k for k,v in ROLES.items()}
BY_FAMILY=defaultdict(list)
for code,(family,name) in CODES.items():
    BY_FAMILY[family].append(code)

# The written target may be an open question even if the reply offers an implementation.
CONCEPT=re.compile(r"(?i)\b(why|how (?:do(?:es)?|would|can|might|did|is|are|come)|"
                   r"what (?:does|makes|causes|happens|is the (?:logic|reason|difference))|"
                   r"walk me through|explain|teach me|help me understand|derive|break (?:it|this) down)\b")
DIRECT_REVIEW=re.compile(r"(?i)\b(you (?:missed|misread|forgot|assumed|left out|overlooked)|"
    r"i (?:disagree|noticed|found a (?:bug|mistake)|still see)|this (?:still |just )?(?:doesn't|isn't|looks|feels)|"
    r"(?:that|this|it|the answer) (?:is )?(?:wrong|incorrect|inaccurate|missing|incomplete)|"
    r"(?:doesn't|does not|didn't) (?:make sense|work|match)|(?:over|under)count(?:ed|s|ing)?|too (?:large|slow|small|abstract))\b")
DECISION=re.compile(r"(?i)\b(i (?:choose|decide|prefer|approve|authorize|decline|reject)|"
                    r"(?:let's|lets|we will) (?:take|use|go with)|go with|do not|must (?:always|never|stay)|"
                    r"make sure (?:you|we|it)|keep (?:it|them|that|this) (?:public|private)|"
                    r"(?:yes|no),? (?:please|let's|go)|approved?|authorized?)\b")
SPEAKER=re.compile(r"(?i)\b(i|we)\s+(?:(?:have|had|already|just|actually|also)\s+){0,2}"
                   r"(built|fixed|created|made|implemented|ran|used|tested|wrote|installed|tried|found|"
                   r"searched|looked up|recorded|saw|noticed|decided|chose|reviewed|compared)\b")
QUOTED=re.compile(r'(?m)^\s*(?:[>]|(?:[A-Z][A-Za-z]{1,15}|assistant|agent|user):\s)|```|(?:^|\n)#{1,4} ')
QUESTION_ACTION=re.compile(r"(?i)^(?:ok(?:ay)?[ ,]*)?(?:please |can you |could you |would you |i want you to |"
                            r"i'd like you to |we need you to |i need you to )")
CONSTRUCTION=re.compile(r"(?i)\b(?:build|compile|implement|integrate|install|develop|port|deploy|create|extend|rewrite|add|modify)\b")
FINISHED=re.compile(r"(?i)\b(?:i|we) (?:have |had |already |just |actually )?(?:built|deployed|implemented|shipped|coded|installed|integrated)\b")
STATUS=re.compile(r"(?i)^\s*(?:(?:ok|hey|hi)[ ,]+)?(?:(?:what(?:'s| is) (?:the |your )?|can (?:i|we) get (?:a |an )?)?"
                  r"(?:status|progress|eta|update|time left)(?: update)?|how (?:far (?:along )?are (?:we|you)|is it going|much longer)|"
                  r"are (?:you|we) (?:done|finished|still working))[\W_]*$")


def parsed(t):
    code,role,topic=parse_tag(t)
    return CODES[code][0],code,role,topic


def practice(tags):
    return [t for t in tags if t[0] not in 'CX']


def signal_map(notes):
    return sorted({signal for n in notes if n.basis=='linked' for signal in n.signals})


def direct(raw,projects=None):
    """Only a filtered human clause can establish a local evidence span."""
    return cue.analyze(raw,projects=projects)


def lead(segments, spans):
    """Unify multiple segments of the same request; never multiply a long paste."""
    if not segments:
        raise ValueError('primary_read_required')
    candidates={}
    flow=sorted(segments,key=lambda p:p['from'])
    for ix,part in enumerate(flow):
        for rank,tag in enumerate(part['tags']):
            family,_,mode,subject=parsed(tag)
            support=any(x[0]==family and part['from']<=x[3]<part['to'] for x in spans)
            weight=(int(support),int(ix==0),int(ix==len(flow)-1),-rank,-ix)
            if family not in candidates or weight>candidates[family][0]:
                candidates[family]=(weight,tag)
    by_priority=[v for w,v in sorted(candidates.values(),reverse=True)]
    return practice(by_priority)[:3] or by_priority[:1]


def resolve_subject(one,two,local):
    # Unrelated root-topic hints never supply a skill. A directly aligned
    # phrase can disambiguate two readings but cannot add an action.
    named=[v[3] for v in (one,two) if v and v[3] not in ('none','other')]
    if not named:
        return 'other' if any(v and v[3]=='other' for v in (one,two)) else 'none'
    if len(set(named))==1:
        return named[0]
    supported={k for _,_,_,a,b,terms,projects in local for k in terms}
    if len(supported.intersection(named))==1:
        return next(k for k in named if k in supported)
    return named[-1]


def choose_role(family, reading, other, acts, text, structured):
    if reading[2]=='c':
        return 'c'
    anchored={ROLES_TO_CODE[a[1]] for a in acts}
    if 'r' in anchored and SPEAKER.search(text):
        return 'r'
    if family=='review' and DIRECT_REVIEW.search(text) and not QUESTION_ACTION.match(text):
        return 'd'
    if family=='decide' and (structured or DECISION.search(text)):
        return 'd'
    if family in ('design','review','decide','research','explain') and 'd' in anchored:
        return 'd'
    if family=='build':
        if FINISHED.search(text) and not QUESTION_ACTION.match(text):
            return 'r'
        if 'q' in anchored or QUESTION_ACTION.match(text):
            return 'q'
    if 'q' in anchored and not 'd' in anchored and (reading[2]=='q' or (other and other[2]=='q')):
        return 'q'
    if other and (other[2]==reading[2] or other[2] not in anchored):
        return reading[2]
    if other and other[2] in anchored:
        return other[2]
    return reading[2]


def reason_for(family,mode,one,two,spans,reported=False):
    match=next((x for x in spans if ROLES_TO_CODE[x[1]]==mode),None)
    if reported and match:
        basis='human-report'
    elif one and two:
        basis='both-reads+clause' if match else 'both-reads'
    elif match:
        basis='reading+clause' if one or two else 'human-clause'
    else:
        basis='context-reading' if two else 'human-reading'
    return {'support':basis,'agreement':('exact' if one==two and one else
             'family' if one and two else 'single' if one or two else 'rule'),
            'clause':list(match[2:5]) if match else None}


def resolve(v, segments, context, acts, notes=(), verdict=None):
    if v.input_kind!='text':
        tag='C1c.none' if v.input_kind=='media' else 'X0c.none'
        return [tag],[{'support':'source-placement','agreement':'structural','clause':None}],[],[]
    if not segments or not context:
        raise ValueError('both_reads_required')
    human=lead(segments,acts)
    related=context['tags']
    mine.verify_row(dict(tags=human))
    mine.verify_row(context)
    primary={parsed(t)[0]:parsed(t) for t in human}
    secondary={parsed(t)[0]:parsed(t) for t in related}
    local=defaultdict(list)
    for signal in acts:
        local[signal[0]].append(signal)
    text=cue.clean(v.request).strip()
    if not text:
        text=v.request[:200]
    perspectives=signal_map(notes)
    order=[]
    for rank in range(3):
        for seq in (related,human):
            if len(seq)>rank:
                fam=parsed(seq[rank])[0]
                if fam not in order:
                    order.append(fam)
    finalists={}
    for priority,family in enumerate(order):
        if family in ('coordinate','unresolved'):
            continue
        p,c=primary.get(family),secondary.get(family)
        best=c or p
        score=(6 if p and c else 3 if c else 2)
        if local[family]:
            score+=3
        if family=='research' and 'question' in perspectives:
            score+=1
        if family=='decide' and 'decision' in perspectives:
            score+=1
        mode=choose_role(family,best,p if c else None,local[family],text,v.structured)
        if not (p and c) and not local[family]:
            if 'coordinate' in secondary or 'unresolved' in secondary:
                # Do not manufacture activity on a continuation or a copied passage.
                continue
            if not c and (len(text.split())<5 or len(segments)>1 or QUOTED.search(v.request)):
                continue
        topic=resolve_subject(p,c,local[family])
        reasons=reason_for(family,mode,p,c,local[family])
        if mode=='d' and family in ('build','sync','debug','apply','generate','plan','map') and not (
                p and c and p[2]==c[2]=='d'):
            if 'asked' in {a[1] for a in local[family]} or QUESTION_ACTION.match(text):
                mode='q'
            elif SPEAKER.search(text):
                mode='r'
            else:
                # Preserve a single uncertain interpretation for review only.
                continue
            reasons=reason_for(family,mode,p,c,local[family])
        finalists[family]=(score,priority,best[1]+mode+'.'+topic,reasons)

    # Recover a concrete self-report both readings mistook for an acknowledgment.
    for f,signals in local.items():
        if f in finalists or not signals or f not in BY_FAMILY:
            continue
        if (any(s[1]=='reported' for s in signals) and SPEAKER.search(text)
                and not QUOTED.search(v.request) and not QUESTION_ACTION.match(text)):
            code=BY_FAMILY[f][0]
            if f=='build' and not FINISHED.search(text):
                continue
            match=next(s for s in signals if s[1]=='reported')
            topic=match[5][0] if len(match[5])==1 else 'none'
            finalists[f]=(7,0,code+'r.'+topic,reason_for(f,'r',None,None,signals,True))

    # A concrete request for a causal explanation or a derivation is both
    # inquiry and communication. Require semantic support for either act.
    if 'research' in finalists and 'explain' not in finalists:
        _,_,tag,_=finalists['research']
        _,code,role,topic=parsed(tag)
        if (role=='q' and code in ('R2','R4') and CONCEPT.search(text) and
                ('inquiry' in {a[2] for a in local['research']} or
                 any(a[1]=='asked' for a in local['explain'])) and not STATUS.fullmatch(text)):
            e='E3' if re.search(r"(?i)deriv(?:e|ation)|step[- ]by[- ]step|proof|through the (?:math|algebra)",text) else 'E1'
            why=reason_for('explain','q',None,None,local['explain'] or local['research'])
            why['support']='inquiry+teaching'
            finalists['explain']=(5,1,e+'q.'+topic,why)
    if 'explain' in finalists and 'research' not in finalists:
        _,_,tag,_=finalists['explain']
        _,code,role,topic=parsed(tag)
        if (role=='q' and code in ('E1','E3') and CONCEPT.search(text) and
                ('inquiry' in {a[2] for a in local['research']} or
                 re.search(r"(?i)\b(?:help me understand|teach me|explain (?:why|how|the)|derive)\b",text))):
            why=reason_for('research','q',None,None,local['research'] or local['explain'])
            why['support']='inquiry+teaching'
            finalists['research']=(5,1,'R2q.'+topic,why)
    if STATUS.fullmatch(text):
        finalists.clear()
        fallback='C2c.none'
    else:
        fallback=next((t for t in related+human if t[0] in 'CX'),'X0c.none')
    ranked=sorted(finalists.values(),key=lambda s:(-s[0],s[1],s[2]))[:3]
    ranked.sort(key=lambda s:s[1])
    selected=[r[2] for r in ranked] or [fallback]
    provenance=[r[3] for r in ranked] or [{'support':'context-or-unclear','agreement':
            'exact' if human==related else 'single','clause':None}]
    if verdict:
        mine.verify_row(verdict)
        selected=verdict['tags']
        provenance=[{'support':'owner-review','agreement':'reviewed','clause':None}
                    for tag in selected]
    mine.verify_row(dict(tags=selected))
    return selected,provenance,human,related


def corrections(source, items, *, heads=None):
    """Append-only owner reviews. Stale citations never transfer to a different revision."""
    live={}
    previous={}
    if not source:
        return live
    if source.is_symlink() or source.stat().st_size>4*1024**2 or source.stat().st_mode&0o077:
        raise ValueError('untrusted_review_source')
    for line in source.read_text().splitlines():
        c=json.loads(line)
        if set(c)!={'id','occurrence','revision','reviewer','supersedes','tags','reason'}:
            raise ValueError('bad_review_fields')
        if c['id']!=sha(compact({k:x for k,x in c.items() if k!='id'})):
            raise ValueError('bad_review_digest')
        ref=c['occurrence']
        if ref not in items or items[ref].revision!=c['revision'] or items[ref].input_kind!='text':
            raise ValueError('stale_review')
        if c['supersedes']!=previous.get(ref):
            raise ValueError('forked_review')
        if not c['reviewer'] or c['reason'] not in ('actor','subject','intent','quotation','scope','withdraw'):
            raise ValueError('bad_review_reason')
        if c['reason']=='withdraw':
            if c['tags']!=[]:
                raise ValueError('unexpected_withdrawal_tags')
            live.pop(ref,None)
        else:
            mine.verify_row(c)
            live[ref]=c
        previous[ref]=c['id']
    if heads is not None:
        heads.update(previous)
    return live
