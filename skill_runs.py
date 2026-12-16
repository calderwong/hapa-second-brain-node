"""Bind an input to the recorded Codex run, independently of a conversation interval.

Preserve the owner's complete, ordered member links. An autonomous follow-up
needs its own explicit link to the selected turn before it can supply context.
"""
from collections import Counter, defaultdict
from itertools import groupby
import json
from skill_judge import compact
import re

import contribution_sources as cs
import second_brain as brain
import skill_sources as src


VERSION='hapa.codex-run-windows/2'
IDENTIFIER=re.compile(r'[a-zA-Z0-9_.:-]{1,180}')


def identity(value):
    if value is None or value=='':
        return None
    if not isinstance(value,str) or not IDENTIFIER.fullmatch(value):
        raise ValueError('unexpected_codex_run_key')
    return value


class Markers:
    """A single streaming tap on the already-filtered owner reader."""
    def __init__(self):
        self.by_line={}
        self.roots={}
        self.closed={}
        self.input_profiles=defaultdict(set)
        self.active=None

    def watch(self,events):
        for n,stamp,kind,p in events:
            action=p.get('type')
            if kind=='turn_context' or (kind=='event_msg' and action=='task_started'):
                run=identity(p.get('turn_id'))
                if run or kind=='event_msg':
                    self.active=run
                # An explicit turn context establishes the configured model,
                # even if this particular human input never receives a reply.
                # No inheritance from a previous run or attribution from text.
                model=p.get('model')
                if (kind=='turn_context' and run and isinstance(model,str) and
                        re.fullmatch(r'[a-zA-Z0-9_.:+/-]{1,100}',model)):
                    self.input_profiles[run].add(model)
                root=identity(p.get('root_turn_id'))
                if run and root and self.roots.setdefault(run,root)!=root:
                    raise ValueError('ambiguous_native_root')
            if kind=='event_msg' and action in ('task_complete','turn_aborted'):
                end=identity(p.get('turn_id')) or self.active
                if end:
                    self.closed[end]='finished' if action=='task_complete' else 'aborted'
                if end==self.active:
                    self.active=None
            if ((kind=='event_msg' and action=='user_message') or
                    (kind=='response_item' and action=='message' and p.get('role') in ('user','assistant'))):
                self.by_line[n]=identity(p.get('turn_id')) or self.active
            yield n,stamp,kind,p

    def window(self,pair):
        run=self.by_line[pair.user.line]
        rows=[self.by_line[m.line] for m in pair.replies]
        groups=[]
        end=0
        for k,g in groupby(rows):
            end+=sum(1 for _ in g)
            root=self.roots.get(k)
            relation=(
                'same' if run and k==run else
                'child' if run and k and root==run else
                'interval' if not run and not k and not any(rows) else
                'unknown' if not k or not run else 'other')
            groups.append([end,k,root,relation])
        return dict(turn=run,root=self.roots.get(run),state=self.closed.get(run),
                    groups=groups,inputProfiles=sorted(self.input_profiles.get(run,())))

    def table(self,pairs):
        data={}
        for pair in pairs:
            if pair.disposition not in ('input','answer'):
                continue
            # Pin order and message boundaries, never keep another text corpus.
            bodies=[brain.scrub_sensitive_text(m.body) for m in pair.replies]
            positions=[(src.checksum(x),len(x)) for x in bodies]
            data[str(pair.user.line)]=dict(
                input=src.checksum(brain.scrub_sensitive_text(pair.user.body)),
                parts=src.key(positions),perMessage=src.key([d for d,n in positions]),
                count=len(bodies),window=self.window(pair),
                joined=cs.digest('\n'.join(bodies)))
        return data


def positions(window,size):
    if not window:
        return list(range(size))
    start=0
    keep=[]
    for end,run,root,relation in window['groups']:
        head=window['turn']
        if type(end)!=int or not start<end<=size:
            raise ValueError('invalid_codex_window')
        if relation=='same' and head and run==head:
            keep.extend(range(start,end))
        elif relation=='child' and head and run and run!=head and root==head:
            keep.extend(range(start,end))
        elif relation=='interval' and not head and not run and len(window['groups'])==1:
            # Older sources without any run markers retain the ordered owner
            # reply membership. Never present these as native turn-ID proof.
            keep.extend(range(start,end))
        elif relation not in ('unknown','other'):
            raise ValueError('invalid_codex_relationship')
        start=end
    if start!=size:
        raise ValueError('incomplete_codex_window')
    return keep


def select(row,bodies):
    trace=row.get('runWindow')
    if not trace:
        return '\n'.join(bodies)
    if cs.digest('\n'.join(bodies))!=trace['archiveHash']:
        return None
    return '\n'.join(bodies[i] for i in positions(trace,len(bodies)))


def lines(v):
    pos=0
    out=[]
    for i,(_,expected,size) in enumerate(v.reply_parts):
        if i:
            if v.response[pos:pos+1]!='\n':
                raise ValueError('different_reply_separator')
            pos+=1
        body=v.response[pos:pos+size]
        if src.checksum(body)!=expected or len(body)!=size:
            raise ValueError('different_reply_body')
        pos+=size
        out.append(body)
    if pos!=len(v.response):
        raise ValueError('different_reply_end')
    return out


def bind(v,entry,counts):
    if not entry or v.digest!=entry['input']:
        raise ValueError('different_run_anchor')
    trace=dict(entry['window'])
    trace.update(archiveHash=entry['joined'],archiveCount=entry['count'])
    if trace['turn']:
        counts['codexRunId']+=1
    else:
        counts['codexNoRunId']+=1
    v.run_window=trace
    if not v.paired:
        # The owner may be withholding an incomplete, still-running answer.
        return
    if (len(v.reply_parts)!=entry['count'] or
            src.key([d for _,d,_ in v.reply_parts])!=entry['perMessage']):
        raise ValueError('different_run_members')
    if cs.digest(v.response)!=entry['joined']:
        # Some old imports trim outer whitespace. Require the original ordered
        # owner IDs and normalized digest at EVERY position, and continue to
        # revalidate the exact bytes of the corresponding owner edition.
        if not v.base_refs or list(v.base_refs)!=[k for k,_,_ in v.reply_parts]:
            raise ValueError('different_run_members')
        trace['nativeHash']=entry['joined']
        trace['archiveHash']=cs.digest(v.response)
        counts['codexOwnerWhitespace']+=1
    elif src.key([(d,n) for _,d,n in v.reply_parts])!=entry['parts']:
        raise ValueError('different_run_members')
    take=positions(trace,len(v.reply_parts))
    n=0
    for end,_,_,rel in trace['groups']:
        counts['codexParts.'+rel]+=end-n
        n=end
    if len(take)==len(v.reply_parts):
        return
    counts['codexScopedIntervals']+=1
    # Keep full base_refs and reply_refs for the owner's revision check. Only
    # the selected positions can contribute to skills, model ID and retrieval.
    bodies=lines(v)
    v.response='\n'.join(bodies[i] for i in take) or None
    v.paired=bool(take)
    v.reply_digest=src.checksum(v.response) if take else None
    v.reply_parts=tuple(v.reply_parts[i] for i in take)
    v.reply_phases=''.join(v.reply_phases[i] for i in take)
    v.models=tuple(v.models[i] if i<len(v.models) else None for i in take)
    v.complete=bool(take and (trace['state']=='finished' or 'F' in v.reply_phases))
    v.owner_reply_state=('linked' if v.complete else 'nonterminal' if take else 'later-run-only')
    if not take:
        counts['codexLaterRunOnly']+=1
        v.actor_label=None
        v.alignment='native-input'


class History:
    """Small owner-private receipts for closed, unchanged native prefixes only."""
    def __init__(self,target):
        self.target=target
        self.records=defaultdict(dict)
        self.schema=src.key(VERSION,cs.digest(implementation()))

    def path(self,key):
        return self.target/('skills-run-'+key+'.json')

    def check(self):
        if (self.target/'STOP').exists():
            raise ValueError('owner_hold')

    def restore(self,tid,entry,proof):
        from skill_inventory import owner_file
        self.check()
        key=src.key(self.schema,entry,proof)
        p=self.path(key)
        owner_file(p)
        if not p.exists():
            return False
        if p.stat().st_size>4*1024**2:
            raise ValueError('oversize_run_receipt')
        doc=json.loads(p.read_bytes())
        if doc['key']!=key or doc['seal']!=src.key(key,compact(doc['runs'])):
            raise ValueError('invalid_run_receipt')
        self.records[tid]=doc['runs']
        return True

    def add(self,tid,entry,proof,watch,pairs,*,cache):
        from skill_inventory import store
        self.check()
        table=json.loads(compact(watch.table(pairs)))
        self.records[tid]=table
        if cache:
            key=src.key(self.schema,entry,proof)
            doc=dict(runs=table,key=key,seal=src.key(key,compact(table)))
            data=compact(doc).encode()
            if len(data)>4*1024**2:
                raise ValueError('oversize_run_receipt')
            store(self.path(key),data)

    def apply(self,items,counts):
        shared=Counter()
        for v in items.values():
            if v.platform!='codex':
                continue
            bind(v,self.records[v.native_thread].get(v.input_id),counts)
            if v.run_window['turn']:
                shared[v.native_thread,v.run_window['turn']]+=1
        counts['codexSharedRuns']=sum(n>1 for n in shared.values())
        counts['codexInputsOnSharedRuns']=sum(n for n in shared.values() if n>1)


def implementation():
    from pathlib import Path
    return Path(__file__).read_text()
