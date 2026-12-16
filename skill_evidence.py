"""Reconcile the human evidence across independent questions about one input.

The broad activity inventory, context read and author/requester check use the
same local model. Agreement is useful for triage. It is not ground truth.
"""
from collections import Counter,defaultdict
import re

import skill_decisions as rules
import skill_mine as mine
import skill_actions as cue
import skill_rubric as vocab
from skill_intent import validate

REVISION='hapa.role-bound-actions/1'


def actions(records,spans):
    """Count one occurrence even if an action appears in many segments."""
    found={}
    for i,r in enumerate(records):
        validate(r['labels'])
        for j,tag in enumerate(r['labels']):
            family=vocab.CODES[tag[:2]][0]
            aligned=any(family==s[0] and r['a']<=s[3]<r['b'] for s in spans)
            if i and len(records)>1 and i<len(records)-1 and not aligned:
                continue
            key=(family,tag[2])
            priority=(int(aligned),int(i==0),-j)
            if key not in found or priority>found[key][0]:
                found[key]=(priority,tag)
    return [tag for _,tag in sorted(found.values(),key=lambda item:item[0],reverse=True)]


def subject(one,two,spans,human,related):
    if one or two:
        choice=rules.resolve_subject(one,two,spans)
        if choice not in ('none','other'):
            return choice
    terms={k for a in spans for k in a[5]}
    here={t[3] for t in map(rules.parsed,[*human,*related]) if t[3] not in ('none','other')}
    if len(terms)==1:
        return next(iter(terms))
    if len(terms&here)==1:
        return next(iter(terms&here))
    if len(here)==1 and not terms:
        return next(iter(here))
    return 'none'


def provenance(observation,selected,role_checks):
    evidence=dict(observation)
    family=selected[0]
    same=[c for c in role_checks if c[0]==family]
    evidence['actorCheck']=('exact' if selected[:3] in same else
                 'role' if any(t[2]==selected[2] for t in same) else 'activity' if same else 'absent')
    return evidence


def alternate_code(actor,p,c):
    """A tied interpretation of a verb is settled by the human-only action read."""
    votes=[record[1] for record in (p,c) if record]
    return votes[0] if len(votes)==2 and len(set(votes))==1 else actor[:2]


def reconcile(v,segments,context,acts,notes,review,records):
    tags,reasons,human,related=rules.resolve(v,segments,context,acts,notes,review)
    if v.input_kind!='text' or review:
        return tags,reasons,human,related
    if not records:
        raise ValueError('missing_intent_read')
    checks=actions(records,acts)
    text=cue.clean(v.request).strip()
    if not text or rules.STATUS.fullmatch(text):
        return tags,reasons,human,related
    early={rules.parsed(t)[0]:rules.parsed(t) for t in human}
    late={rules.parsed(t)[0]:rules.parsed(t) for t in related}
    raw=defaultdict(list)
    for a in acts:
        raw[a[0]].append(a)
    baseline={rules.parsed(t)[0]:(i,t,r) for i,(t,r) in enumerate(zip(tags,reasons))
              if rules.practice([t])}
    suggestions=defaultdict(list)
    for verb in checks:
        suggestions[vocab.CODES[verb[:2]][0]].append(verb)
    candidates={}
    for family in dict.fromkeys([*baseline,*suggestions]):
        p,c=early.get(family),late.get(family)
        local=raw[family]
        entry=baseline.get(family)
        proposals=suggestions[family]
        anchored={rules.ROLES_TO_CODE[a[1]] for a in local}
        modes=[x[2] for x in (p,c) if x]
        if entry:
            rank,t,basis=entry
            code,role,topic=t[:2],t[2],t[4:]
        else:
            rank,code,role,topic=3,None,None,None
            basis=None
        chosen=None
        for mode in ('d','q','r'):
            options=[x for x in proposals if x[2]==mode]
            if not options:
                continue
            actor=options[0]
            if mode=='r' and mode not in anchored and mode not in modes and not rules.SPEAKER.search(text):
                continue
            if mode=='d' and family in ('build','sync','debug','apply','generate','plan','map'):
                # The action must be observable in the writing. Credit for
                # delivery or running an operation cannot follow a direction.
                if not (modes==['d','d'] or mode in anchored and mode in modes):
                    continue
            if mode=='d' and family in ('research','explain') and mode not in modes and mode not in anchored:
                continue
            if (mode=='d' and not modes and mode not in anchored and
                (family not in ('decide','review','design') or len(text.split())<4)):
                continue
            if not entry and not modes and not local:
                if (len(records)>1 or rules.QUOTED.search(v.request) or
                    len(text.split())<3 or family in ('research','apply') and len(text.split())<6):
                    continue
            if mode=='d' and 'q' in anchored and 'q' in modes and mode not in anchored and (
                    family not in ('review','decide','design') or rules.QUESTION_ACTION.match(text)):
                continue
            chosen=actor
            break
        if not entry and not chosen:
            continue
        if chosen:
            best=chosen[2]
            # A direct comparison or choice expressed here is not merely
            # a request, even when the writer also asked for an adjustment.
            if (not entry or best==role or best in anchored or best in modes or
                  best=='d' and family in ('review','decide','design') and 'd' in anchored):
                role=best
                code=alternate_code(chosen,p,c)
                if not entry:
                    topic=subject(p,c,local,human,related)
                basis=rules.reason_for(family,role,p,c,local,role=='r')
                if not (p or c):
                    basis['support']='actor+clause' if basis['clause'] else 'actor-reading'
                    basis['agreement']='role'
        tag=code+role+'.'+topic
        counts=int(bool(p))+int(bool(c))+int(bool(chosen))
        score=counts*4+2*int(role in anchored)+int(bool(local))
        if chosen and chosen[2]==role:
            score+=1
        if role=='d' and family in ('review','decide','design'):
            score+=1
        if basis.get('support')=='inquiry+teaching':
            score+=4
        candidates[family]=(score,rank,tag,provenance(basis,tag,checks))
    ranked=sorted(candidates.values(),key=lambda z:(-z[0],z[1]))[:3]
    if ranked:
        ranked.sort(key=lambda z:z[1])
        tags=[x[2] for x in ranked]
        reasons=[x[3] for x in ranked]
    mine.verify_row(dict(tags=tags))
    return tags,reasons,human,related
