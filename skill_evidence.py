"""Reconcile the human evidence across independent questions about one input.

The broad activity inventory, context read and author/requester check use the
same local model. Agreement is useful for triage. It is not ground truth.
"""
from collections import defaultdict
import re

import skill_decisions as rules
import skill_mine as mine
import skill_actions as cue
import skill_rubric as vocab
from skill_intent import validate

REVISION='hapa.role-bound-actions/4'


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


# Treat a status question as logistics even when one read says "summarize".
# Require the whole message to be about status. A substantive extra question
# ("what failed and why?") prevents that shortcut.
CHECK_IN=re.compile(
    r"(?ix)^\s*(?:ok[ ,]+)?(?:can|could|would|will)\s+you\s+(?:please\s+)?"
    r"(?:give\s+(?:me|us)\s+|share\s+|send\s+(?:me|us)\s+)?(?:a\s+|an\s+)?"
    r"(?:(?:quick|short|brief|current|latest)\s+)?"
    r"(?:(?:update|read\s*out|report|check)\s+(?:on|of)\s+)?"
    r"(?:(?:our|your|the)\s+)?(?:status|progress|eta)(?:\s+(?:so\s+far|update|report))?"
    r"(?:[ ,]+(?:and\s+)?(?:what(?:'s|\s+is)\s+)?(?:is\s+)?(?:left|remaining)(?:\s+to\s+(?:go|do))?)?[\W_]*$")

FAILURE=re.compile(
    r"\b(?:(?:(?:has|have|does|did|is|are|was|were)(?:n't| not)|is still|still)"
    r" (?:work(?:ing)?|match(?:ing)?|chang(?:ed?|ing)|updat(?:ed?|ing)|mov(?:ed?|ing)|"
    r"shown?|showing|load(?:ing)?|visible|missing|correct|stuck|open(?:ing)?|included)|"
    r"(?:too|very|so|excessively|unusually|unexpectedly) (?:slow|fast|small|large|abstract|low|high|confusing|hard)|"
    r"(?:gets?|is|are|seems?) (?:stuck|broken|clipped|cut off|incorrect|wrong|overlapping|incomplete)|"
    r"(?:you|the (?:app|output|answer|result)) (?:missed|overlooked|left out|forgot|misunderstood)|"
    r"(?:you|we) .{0,100}\b(?:cut|dropped|lost|omitted|removed) .{1,90}\b(?:without|but|when|from)|"
    r"(?:over|under)count(?:ed|s|ing)?|(?:is|are|looks?|feels?) (?:a |an )?(?:much )?"
    r"(?:older|earlier|outdated|wrong) (?:version|revision|source|build))\b")

DELIVER=re.compile(
    r"^(?:ok[, ]+)?(?:(?:can|could|would|will) you |i (?:want|need) you to |let's )?(?:please )?"
    r"(?:push|deploy|publish|commit|release|ship|merge|package)\b")
DELIVERY_SCOPE=re.compile(r"\b(?:github|gitlab|remote|origin|repo(?:sitory)?|branch|build|release|code|"
                           r"app|commit|changes|site|pages|demo|production|package)\b")
AUDIT_QUESTION=re.compile(r"\b(?:audit|assess|critique|review|test|check|inspect|verify|evaluate|validate|"
                          r"compare|analyze|trace|explain|why|how|find|investigate|learn|look into)\b")


def observation(text,raw,readings):
    """Distinguish a concrete assessment from a request to look for one."""
    if not readings.intersection({'review','debug','decide','design','generate','build','research'}):
        return
    for start,line,_ in cue.clauses(text):
        clause=line.strip()
        if ('?' in clause or len(clause.split())<4 or
            re.match(r"^(?:if|whether|unless|suppose|why|what|when|could|is|are|did|do|can|"
                     r"check|verify|find|tell|please|would|it might|imagine)\b",clause) or
            re.search(r"\b(?:if|whether|in case|make sure|unless|ensure|avoid|so that|would|could|might)\b",clause) or
            re.match(r"^(?:look for|get rid of|remove|fix|prevent|correct|eliminate|address)\b",clause) or
            (re.search(r"\botherwise\b",clause) and not (
                raw['debug'] and raw['review'] and
                re.match(r"^otherwise (?:it|they|these|those|the \w+) (?:get|gets|is|are) stuck\b",clause)))):
            continue
        after=text[start+len(line):].lstrip()
        if after.startswith('?') or re.match(r"^(?:how|where|would|should|which)\b",clause):
            continue
        m=FAILURE.search(line)
        if not m:
            continue
        pos=start+m.start()
        existing=next((a for a in raw['review'] if a[1]=='demonstrated' and a[3]<=pos<a[4]),None)
        # Numeric comparisons and unqualified sentiment alone are not reviews.
        if existing and (readings.intersection({'review','debug','decide','design'}) or
                         re.search(r"\b(?:result|previous|output|version|appears|screen|app|change|"
                                   r"still|table|count|file|shown|data)\b",clause)):
            return existing
        if not (readings.intersection({'review','debug'}) or
                re.search(r"\b(?:you|your|previous|again|still|anymore|before|expected)\b",clause)):
            continue
        lo,hi=max(0,m.start()-158),min(len(line),m.end()+208)
        terms=sorted({k for k,i,j in cue.anchors(line) if lo<=i and j<=hi})
        return ('review','demonstrated','observe',start+lo,start+hi,terms,[])


def stronger(candidates,family,code,mode,spans,human,related,early,late,checks,kind,weight):
    old=candidates.get(family)
    p,c=early.get(family),late.get(family)
    tag=code+mode+'.'+subject(p,c,spans,human,related)
    if old and old[2][2]==mode:
        if old[0]>=weight:
            return
        tag=old[2]
    why=rules.reason_for(family,mode,p,c,spans)
    why['support']=kind
    candidates[family]=(max(weight,old[0] if old else 0),old[1] if old else 2,tag,
                        provenance(why,tag,checks))


def check_clauses(v,raw,candidates,human,related,early,late,checks):
    if rules.QUOTED.search(v.request):
        return
    normalized=cue.clean(v.request)
    families=set(early)|set(late)|{vocab.CODES[k[:2]][0] for k in checks}
    witness=observation(normalized,raw,families)
    if witness:
        stronger(candidates,'review','V3','d',[witness],human,related,early,late,checks,
                 'review-observation',11)

    # Single-operation commands sometimes get read as fact questions because
    # they begin with "can you". Require a requested operation *and* object.
    text=normalized.strip()
    delivery=[a for a in raw['build'] if a[1:3]==('asked','deliver')]
    if (delivery and DELIVER.match(text) and DELIVERY_SCOPE.search(text)
            and not AUDIT_QUESTION.search(text) and len(text.split())<=28):
        if not raw['research']:
            candidates.pop('research',None)
        if 'decide' in candidates and not raw['decide'] and not rules.DECISION.search(text):
            candidates.pop('decide')
        stronger(candidates,'build','B4','q',delivery,human,related,early,late,checks,
                 'direct-command',12)


def statement_evidence(v,units,raw,candidates,human,related,early,late,checks):
    """Settle disagreements with the exact words of a separate statement.

    Never let a longer message collect more votes through repetition. A unit
    contributes at most once per family and role. The same local model reads
    all views, so a statement alone cannot establish personally performed work.
    """
    if not units:
        return
    text=cue.clean(v.request)
    proposals={}
    for part in units:
        validate(part['labels'])
        a,b=part['a'],part['b']
        if (a<0 or b<=a or b>len(v.request) or
                part['body']!=mine.sha(v.request[a:b]) or part['digest']!=v.digest):
            raise ValueError('statement_source_mismatch')
        line=text[a:b].strip()
        if (not line or rules.QUOTED.search(v.request[a:b]) or
                len(line)<.75*len(v.request[a:b].strip()) or
                rules.STATUS.fullmatch(line) or CHECK_IN.fullmatch(line)):
            continue
        question=rules.QUESTION_ACTION.match(line) or line.endswith('?')
        conditional=re.match(r"^(?:if|whether|unless|suppose|imagine)\b",line)
        for verb in part['labels']:
            role=verb[2]
            family=vocab.CODES[verb[:2]][0]
            p,c=early.get(family),late.get(family)
            peers=[x[1]+x[2] for x in (p,c) if x]
            peers.extend(k for k in checks if k[0]==verb[0])
            spans=[s for s in raw[family] if a<=s[3]<b]
            anchored={rules.ROLES_TO_CODE[s[1]] for s in spans}
            votes=sum(x[2]==role for x in peers)
            corroborated=role in anchored
            if role=='r' and not (rules.SPEAKER.search(line) and (votes or corroborated)):
                continue
            if role=='d':
                if family not in ('review','decide','design','explain','research'):
                    if not (votes>=2 and corroborated):
                        continue
                if family=='review' and (conditional or (question and not corroborated)):
                    continue
                if question and not votes and not corroborated:
                    continue
                if not votes and not corroborated:
                    # A single interpretation of an unanchored phrase cannot
                    # supply a demonstrated action. Allow an explicit limit
                    # when another read agrees on the activity or mode.
                    if not (family=='decide' and peers and rules.DECISION.search(line)):
                        continue
            if role=='q':
                if 'd' in anchored and not votes and not question and not corroborated:
                    continue
                if not (peers or corroborated):
                    continue
                if conditional and not (votes or corroborated):
                    continue
            # One clear statement can disambiguate a minor family in a
            # multi-part input. Multiple parts naming it cannot pile up.
            priority=(votes,int(corroborated),peers.count(verb),int(bool(spans)),-(b-a))
            key=family,role
            if key not in proposals or priority>proposals[key][0]:
                proposals[key]=(priority,verb,spans,[a,b],peers)
    for (family,role),(priority,verb,spans,interval,peers) in proposals.items():
        p,c=early.get(family),late.get(family)
        old=candidates.get(family)
        votes,anchor=priority[:2]
        if old and old[2][2]==role:
            weight,rank,tag,why=old
            # Keep an existing verified observation, including its role.
            if why.get('support')=='review-observation' and why.get('clause'):
                if not interval[0]<=why['clause'][1]<interval[1]:
                    continue
            why=dict(why,unit=interval,statement=verb)
            candidates[family]=(weight+3+anchor,rank,tag,why)
            continue
        if old:
            old_role=old[2][2]
            if old[3].get('support') in ('review-observation','direct-command','human-report'):
                continue
            if (old_role=='d' and role!='d' and
                    (old[3].get('clause') or any(x[2]=='d' for x in peers))):
                continue
            if not anchor and votes<=sum(x[2]==old_role for x in peers):
                continue
        weight=4*votes+3*anchor+3
        if role=='d' and family in ('review','decide','design'):
            weight+=1
        code=alternate_code(verb,p,c)
        topic=subject(p,c,spans,human,related)
        why=rules.reason_for(family,role,p,c,spans,role=='r')
        if not (p or c):
            why['support']='statement+clause' if anchor else 'statement+actor'
            why['agreement']='role' if votes else 'single'
        why.update(unit=interval,statement=verb)
        candidates[family]=(max(old[0] if old else 0,weight),old[1] if old else 3,
                            code+role+'.'+topic,provenance(why,code+role,checks))


# Questions can request a fact, a service, or the status of an assignment.
# Resolve only disagreements with a concrete clause and its speaker. A
# question mark, an artifact's subject, or an answer's length cannot decide.
OPERATION=re.compile(
    r"^(?:(?:please|now|ok|also|and|then|just|actually|first|so)\b[ ,:.-]*){0,5}"
    r"(?:(?:can|could|would|will) (?:you|we) |i (?:want|need) you to |i'd like you to |let's )?"
    r"(?:(?:please|now|also|just|actually|first)\s+){0,3}"
    r"(build|implement|make|integrate|extend|rewrite|update|create|generate|design|draw|render|"
    r"deploy|publish|write|add|edit|remove|move|compile|fix|run|open|install|package|"
    r"export|send|save|convert|resize|translate|continue)\b")
INQUIRY=re.compile(
    r"\b(?:why|what|how|which|whether|when|where|who|research|find|investigate|study|compare|"
    r"look (?:up|into|through|for)|learn|discover|teach|explain|evidence|understand|test|sources?|"
    r"data (?:on|about)|alternatives?|examples?|references?|report|overview|explore|analysis|"
    r"analyze|analyse|possib(?:le|ility)|options?|recommend|advice)\b")
JOB_COUNT=re.compile(
    r"^(?:ok[, ]+)?how (?:many|much)(?: [\w'-]+){0,7} (?:are (?:you|we) "
    r"(?:making|producing|doing|processing|building|running|planning|creating)|"
    r"have (?:you|we) (?:done|finished|completed|processed|run|made|built))\b")
EXPLICIT_REVIEW=re.compile(
    r"^(?:(?:ok|now|first|and|then|also|please|just|in addition|actually|so)\b[ ,:.-]*){0,6}"
    r"(?:(?:can|could|would|will) you |i (?:want|need) you to |let's )?"
    r"(?:please )?(review|evaluate|critique|inspect|audit|verify|validate|assess|test)\b"
    r"(?! (?:is|was|for|data|case|cases|file|suite|results?)\b)\s+\S+")
CHOICE=re.compile(
    r"\b(?:(?:we|i) (?:only (?:need|want)|need only|want only|prefer|choose|have decided|"
    r"require|want to (?:keep|limit|preserve|focus|prioriti[sz]e|exclude|restrict))\b|"
    r"(?:must|shall) (?:always |never |only )?(?:stay|be|remain|keep|include|exclude|have|use)\b|"
    r"(?:we|i) (?:need|want) (?:no more than|at most|at least|exactly|just)\b)")
ROLE_MODEL=re.compile(
    r"^(?:the )?[\w-]+(?: [\w-]+){0,6} (?:should|must|will) "
    r"(?:be (?:in charge of|responsible for|the (?:source|owner))|manage|own|hold|contain|"
    r"control|provide|coordinate|store|run|enforce|handle)\b")
HYPOTHETICAL=re.compile(
    r"\b(?:whether|if|might|could|suppose|imagine|perhaps|maybe|what|unless|"
    r"do you think|should we|do we|can you|decide (?:if|how)|tell me)\b")

def anchor_span(family,mode,reason,line,start):
    left=len(line)-len(line.lstrip())
    end=len(line.rstrip())
    return (family,mode,reason,start+left,start+end,sorted({k for k,_,_ in cue.anchors(line)}),[])


def instructions(v,raw,candidates,human,related,early,late,checks):
    if rules.QUOTED.search(v.request):
        return
    normalized=cue.clean(v.request)
    text=normalized.strip()
    lines=[]
    for start,line,_ in cue.clauses(normalized):
        if not line.strip() or len(line)>950:
            continue
        question=normalized[start+len(line):].lstrip().startswith('?') or '?' in line
        lines.append((start,line,question))
    def witness(f):
        return int(f in early)+int(f in late)+int(any(vocab.CODES[a[:2]][0]==f for a in checks))
    restrict=None
    blueprint=[]
    for start,line,question in lines:
        clause=line.strip()
        request=cue.REQUEST.search(clause)
        imperative=clause
        if (request and request.start()<85 and
                not HYPOTHETICAL.search(clause[:request.start()]) and
                not re.search(r"\b(?:said|says|asked|told|don't|not|example|pretend|write|quote)\b",
                              clause[:request.start()])):
            imperative=clause[request.start():]
        if ('review' not in candidates and EXPLICIT_REVIEW.match(imperative)
                and any(s[1]=='asked' and start<=s[3]<start+len(line) for s in raw['review'])
                and any(t[2]=='q' for _,_,t,_ in candidates.values())):
            anchor=anchor_span('review','asked','inspect',line,start)
            stronger(candidates,'review','V1','q',[anchor],human,related,early,late,checks,'direct-command',8)
        if question or HYPOTHETICAL.search(clause):
            continue
        if CHOICE.search(clause) and not restrict:
            restrict=anchor_span('decide','demonstrated','criterion',line,start)
        if ROLE_MODEL.match(clause):
            blueprint.append(anchor_span('design','demonstrated','model',line,start))
    if (restrict and (witness('decide') or raw['decide'] or (len(lines)>1 and JOB_COUNT.match(text)))
            and not any(t[0]=='D' and t[2]=='d' for _,_,t,_ in candidates.values())):
        stronger(candidates,'decide','D3','d',[restrict],human,related,early,late,checks,'specified-choice',11)
    if len(blueprint)>=2 and witness('design'):
        stronger(candidates,'design','T3','d',blueprint,human,related,early,late,checks,'specified-design',12)
    claim=candidates.get('research')
    if not claim or claim[2][:3]!='R2q':
        return
    count=JOB_COUNT.match(text)
    if count and not INQUIRY.search(text[count.end():]):
        if len(candidates)>1 or len(lines)==1:
            candidates.pop('research')
            return not candidates
    elif (OPERATION.match(text) and not INQUIRY.search(text) and not raw['research']
          and witness('research')<=1 and not claim[3].get('statement')
          and any(f in ('generate','build','design','apply','sync','debug') and witness(f)>=2
                  and record[2][2]=='q' for f,record in candidates.items())):
        candidates.pop('research')


def reconcile(v,segments,context,acts,notes,review,records,statements=()):
    tags,reasons,human,related=rules.resolve(v,segments,context,acts,notes,review)
    if v.input_kind!='text' or review:
        return tags,reasons,human,related
    if not records:
        raise ValueError('missing_intent_read')
    checks=actions(records,acts)
    text=cue.clean(v.request).strip()
    if CHECK_IN.fullmatch(text):
        return ['C2c.none'],[{'support':'context-or-unclear','agreement':'rule','clause':None}],human,related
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
            if mode=='d' and family=='review' and mode not in anchored and mode not in modes:
                # A single verb reading cannot turn an unperformed inspection
                # or conditional scenario into a critique. If the input
                # contains a direct request, retain the review as an ask.
                if 'q' in anchored and not rules.QUOTED.search(v.request):
                    chosen=actor[:2]+'q'
                    break
                if (not modes or 'q' in modes) and not rules.DIRECT_REVIEW.search(text):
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
        if chosen and chosen in checks and chosen[2]==role:
            score+=1
        if not p and not c and not local:
            # A lone verb hypothesis cannot displace a whole-message reading.
            score=min(score,2)
        if role=='d' and family in ('review','decide','design'):
            score+=1
        if basis.get('support')=='inquiry+teaching':
            score+=4
        candidates[family]=(score,rank,tag,provenance(basis,tag,checks))
    check_clauses(v,raw,candidates,human,related,early,late,checks)
    statement_evidence(v,statements,raw,candidates,human,related,early,late,checks)
    if instructions(v,raw,candidates,human,related,early,late,checks):
        return ['C2c.none'],[{'support':'context-or-unclear','agreement':'rule','clause':None}],human,related
    ranked=sorted(candidates.values(),key=lambda z:(-z[0],z[1]))
    # At most three labels. When two directly supported actions in the
    # author's own voice would be crowded out by requests, retain them
    # alongside the best-supported requested action.
    if len(ranked)>3:
        shown=[entry for entry in ranked if entry[2][2]=='d' and
               (entry[3]['support'] in ('specified-choice','specified-design','review-observation')
                or entry[3]['agreement'] in ('exact','family') and entry[0]>=9)]
        if len(shown)>=2:
            ranked=shown[:2]+[entry for entry in ranked if entry not in shown[:2]]
    ranked=ranked[:3]
    if ranked:
        ranked.sort(key=lambda z:z[1])
        tags=[x[2] for x in ranked]
        reasons=[x[3] for x in ranked]
    mine.verify_row(dict(tags=tags))
    return tags,reasons,human,related
