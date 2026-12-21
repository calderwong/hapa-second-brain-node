"""Admit visible turns from existing, local, owner-selected conversations.

Use a registered, local source inventory. No automatic discovery of other
accounts, no connector access, no new data warehouse and no model invocation.
"""
import collections
import contextlib
import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time

import second_brain as brain
from contribution_sources import Message, Pair, digest, normalized, prompt_class, ro


def visible(value):
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        return ''
    return '\n'.join(x if isinstance(x,str) else x.get('text','')
                     for x in value if isinstance(x,str) or isinstance(x,dict)
                     and x.get('type',x.get('content_type','text')) in ('text','input_text','output_text','audio_transcription')
                     and isinstance(x.get('text',''),str))


def timestamp(v):
    if isinstance(v,(int,float)):
        return brain.iso_from_epoch_maybe_ms(v)
    return v or None


def source_time(owner, value):
    """For the private skills timeline, preserve the native fraction if present.

    The contribution report's historical second-resolution pins stay intact.
    """
    if (getattr(owner, 'precise_clocks', False) and not isinstance(value, bool)
            and isinstance(value, (int, float))):
        secs = value/1000 if value > 100_000_000_000 else value
        return datetime.datetime.fromtimestamp(secs,datetime.timezone.utc).isoformat(timespec='microseconds')
    return timestamp(value)


def chain(pages):
    heads=[r for r in pages if not r[2]['request'].get('cursor')]
    if not heads:
        raise ValueError('missing_head')
    cursor=max(heads,key=lambda r:(r[2]['response']['thread'].get('updatedAt') or 0,r[0].stat().st_mtime_ns))
    used=set()
    while True:
        if cursor[1] in used:
            raise ValueError('inbox_cycle')
        used.add(cursor[1])
        yield cursor
        block=cursor[2]['response']['page']
        n=block.get('nextCursor')
        if not n and not block.get('hasMore'):
            break
        options=[r for r in pages if n and r[2]['request'].get('cursor')==n]
        if not options:
            raise ValueError('missing_page')
        cursor=max(options,key=lambda r:r[0].stat().st_mtime_ns)


def inbox_pages(root, *, thread=None):
    groups=collections.defaultdict(list)
    if thread is not None and not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',thread):
        raise ValueError('wrong_connector_selector')
    files=sorted(root.glob((thread or '*')+'/*.json'))
    if sum(f.stat().st_size for f in files)>128*1024**2:
        raise ValueError('inbox_limit')
    for f in files:
        if f.resolve()!=f or f.stat().st_size>4*1024**2:
            raise ValueError('page_limit')
        raw=f.read_bytes()
        sha=hashlib.sha256(raw).hexdigest()
        page=json.loads(raw)
        if (sha!=f.stem or page['schema']!='hapa.chatgpt-connector-page.v1'
                or page['request']['threadId']!=f.parent.name or page['response']['thread']['id']!=f.parent.name):
            raise ValueError('invalid_page')
        groups[f.parent.name].append((f,sha,page))
    return groups


def select_chat(owner, config, *, connector_only=False, thread=None, version=None, versions=None):
    # Native IDs, including edits and branches, are the keys. When a short
    # connector excerpt and an exact item coexist, keep the full occurrence.
    by_key={}
    stats=owner.counts['chatgpt']
    def put(tid, path, rev, origin, pair, clipped=False):
        key=(tid,pair.user.key)
        prev=by_key.get(key)
        if prev:
            stats['sharedOccurrences']+=1
            if normalized(prev[4].user.body)!=normalized(pair.user.body):
                stats['alternateRepresentations']+=1
            if prev[4].user.body.strip() and not pair.user.body.strip():
                return
            if prev[4].user.body.strip() and (not pair.replies or (prev[4].replies and (clipped or not prev[5]))):
                return
            if prev[4].user.body.strip() and pair.replies and not prev[4].replies and not prev[5]:
                if normalized(prev[4].user.body).startswith(normalized(pair.user.body)):
                    pair.user=prev[4].user
        by_key[key]=(tid,path,rev,origin,pair,clipped)

    for root in (() if connector_only else (Path(config['openai_export']),brain.HAPA_ARTIFACTS_ROOT)):
        for f in sorted(root.glob('conversations-*.json') if root!=brain.HAPA_ARTIFACTS_ROOT
                        else root.glob('*/conversations-*.json')):
            if f.is_symlink() or not f.resolve().is_relative_to(root.resolve()) or f.stat().st_size>256*1024**2:
                raise ValueError('export_path')
            raw=f.read_bytes()
            sha=hashlib.sha256(raw).hexdigest()
            if (version and sha!=version) or (versions is not None and sha not in versions):
                continue
            stats['sourceFiles']+=1
            for conv in json.loads(raw):
                tid=conv.get('conversation_id') or conv.get('id')
                if thread and tid!=thread:
                    continue
                if not tid:
                    stats['noNativeConversation']+=1
                    continue
                graph=conv.get('mapping') or {}
                marked=set()
                node=conv.get('current_node')
                while node and node in graph and node not in marked:
                    marked.add(node)
                    node=graph[node].get('parent')
                # Place a user once, and prefer the current response to an alternate.
                asks={}
                answers=collections.defaultdict(list)
                for nid,point in graph.items():
                    m=point.get('message') or {}
                    role=(m.get('author') or {}).get('role')
                    if role not in ('user','assistant'):
                        continue
                    meta=m.get('metadata') or {}
                    c=m.get('content') or {}
                    if (meta.get('is_visually_hidden_from_conversation') or
                         m.get('channel') in ('analysis','tool') or m.get('recipient') not in (None,'all')
                         or c.get('content_type') not in ('text','multimodal_text')):
                        continue
                    body=visible(c.get('parts'))
                    if not body.strip():
                        if role!='user':
                            continue
                        stats['noVisibleText']+=1
                        if not (meta.get('attachments') or
                                any(isinstance(part,dict) and part.get('content_type') in
                                    ('image_asset_pointer','audio_asset_pointer','video_container_asset_pointer',
                                     'real_time_user_audio_video_asset_pointer')
                                    for part in c.get('parts') or [])):
                            continue
                    msg=Message(m.get('id') or nid,source_time(owner, m.get('create_time')),body,
                                'conversation='+tid+'&message='+nid,meta.get('model_slug') or '')
                    if role=='user':
                        if getattr(owner, 'precise_clocks', False):
                            parent=point.get('parent')
                            seen={nid}
                            while parent in graph and parent not in seen:
                                seen.add(parent)
                                pm=graph[parent].get('message') or {}
                                if (pm.get('author') or {}).get('role')=='user':
                                    msg.parent_key=pm.get('id') or parent
                                    break
                                parent=graph[parent].get('parent')
                        asks[nid]=msg
                    else:
                        parent=point.get('parent')
                        loop=set()
                        while parent in graph and parent not in loop:
                            loop.add(parent)
                            pm=graph[parent].get('message') or {}
                            if (pm.get('author') or {}).get('role')=='user':
                                answers[parent].append((nid in marked, msg))
                                break
                            parent=graph[parent].get('parent')
                for uid,msg in asks.items():
                    items=answers[uid]
                    selected=[m for active,m in items if active]
                    if not selected and items:
                        # A single branch's visible reply, never combine alternate regenerations.
                        selected=[max(items,key=lambda a:a[1].stamp or '')[1]]
                        stats['alternatePath']+=1
                    put(tid,f,sha,'openai_export',Pair(msg,selected,prompt_class(msg.body) if msg.body.strip() else 'mediaOnly',bool(selected)))
    groups={} if version or versions is not None else inbox_pages(Path(config['chatgpt_connector']),thread=thread)
    for tid,pages in sorted(groups.items()):
        selected=list(chain(pages))
        stats['inboxThreads']+=1
        stats['inboxPages']+=len(selected)
        turns=[(x,f,sha) for f,sha,p in selected for x in p['response']['turns']]
        for t,f,sha in reversed(turns):
            if t.get('nextItemCursor'):
                raise ValueError('incomplete_turn')
            pairs=[]
            clipped=False
            for i in t.get('items',[]):
                role=i.get('type')
                if role not in ('userMessage','agentMessage'):
                    continue
                if role=='agentMessage' and i.get('phase') not in (None,'final_answer','commentary'):
                    continue
                truncated=i.get('truncated') or any(j.get('truncated') for j in (i.get('content') or []) if isinstance(j,dict))
                if truncated:
                    stats['connectorClips']+=1
                    clipped=True
                body=visible(i.get('content') if role=='userMessage' else i.get('text'))
                if not body.strip():
                    continue
                stamp=source_time(owner, i.get('createdAt'))
                # A conversation turn interval is weaker than a native item time.
                if not stamp:
                    stamp=source_time(owner, t.get('startedAt') if role=='userMessage' else t.get('completedAt'))
                m=Message(str(i['id']),stamp,body,'turn='+str(t['id'])+'&item='+str(i['id']),phase=i.get('phase') or '')
                if role=='userMessage':
                    m.interval = str(t['id']) if not i.get('createdAt') else None
                    pairs.append(Pair(m,disposition=prompt_class(body)))
                elif pairs:
                    pairs[-1].replies.append(m)
                    pairs[-1].terminal=True
            for pair in pairs:
                put(tid,f,sha,'connector_interval',pair,clipped)
    for tid,path,rev,origin,pair,clipped in by_key.values():
        if clipped:
            origin+='_partial'
            stats['retainedPartial']+=1
        yield 'chatgpt',tid,path,rev,origin,pair


@contextlib.contextmanager
def read_db(p):
    # Immutable reads are safe only on a static base with no WAL. Reject
    # replacement or concurrent growth rather than using a stale base.
    if p.is_symlink():
        raise ValueError('source_alias')
    wal=Path(str(p)+'-wal')
    stamp=lambda f: (f.stat().st_ino,f.stat().st_mtime_ns,f.stat().st_size) if f.exists() else None
    before=(stamp(p),stamp(wal))
    if not before[0]:
        raise ValueError('source_missing')
    if not before[1] or not before[1][2]:
        conn=sqlite3.connect(p.resolve(strict=True).as_uri()+'?mode=ro&immutable=1',uri=True)
        conn.row_factory=sqlite3.Row
        conn.execute('pragma query_only=on')
    else:
        conn=ro(p)
    with contextlib.closing(conn) as db:
        db.execute('begin')
        yield db
    if (stamp(p),stamp(wal))!=before:
        raise ValueError('source_changed_during_read')


def inherited_pair(tid,parents,index,pair):
    # Compression creates a new CLI session with some of the original turns.
    # Repeated short user prompts can be genuine. Check their response too.
    visited=set()
    who=digest(normalized(pair.user.body))
    what={digest(normalized(m.body)) for m in pair.replies if m.body.strip()}
    if not what:
        return False
    while tid in parents and tid not in visited:
        visited.add(tid)
        tid=parents[tid]
        if what & index.get((tid,who),set()):
            return True
    return False


def hermes(owner,config):
    stats=owner.counts['hermes']
    for p in brain.hermes_state_db_paths():
        if not p.resolve().is_relative_to(Path(config['hermes_state']).resolve()):
            raise ValueError('unregistered_hermes')
        profile,_=brain.hermes_profile_from_state_db(p)
        with read_db(p) as db:
            parents={profile+':'+str(s[0]):profile+':'+str(s[1]) for s in db.execute("""
                     select s.id,p.id from sessions s join sessions p on s.parent_session_id=p.id
                     where s.source='cli' and p.source='cli' and p.end_reason='compression'""")}
            q="""select m.id,m.session_id,m.role,m.content,m.timestamp,s.source,s.parent_session_id,s.model
                 from messages m join sessions s on m.session_id=s.id
                 where m.role in ('user','assistant') order by m.session_id,m.timestamp,m.id"""
            seen=collections.defaultdict(set)
            pairs=[]
            current=None
            sig=hashlib.sha256()
            for r in db.execute(q):
                if r['parent_session_id'] and profile+':'+str(r['session_id']) not in parents:
                    if r['role']=='user':
                        stats['childSession']+=1
                    continue
                body=r['content'] or ''
                if not isinstance(body,str):
                    continue
                tid=profile+':'+str(r['session_id'])
                native=tid+':'+str(r['id'])
                sig.update(digest(json.dumps([native,r['role'],r['timestamp'],body])).encode())
                m=Message(native,source_time(owner, r['timestamp']),body,'message-'+str(r['id']),r['model'] or '')
                if r['role']=='user':
                    kind=prompt_class(body)
                    if re.match(r'(?i)^\s*[\[<](system|automated|context|compaction|assistant|agent|tool|'
                                r'session|memory|summary|instructions|interrupted|task|subagent|prior|'
                                r'tool_call|background|resume|session_summary|conversation)\b',body):
                        kind='context'
                    if r['source'] in ('cron','api_server') or str(r['source']).startswith('codex-'):
                        kind='noninteractive'
                    current=Pair(m,disposition=kind)
                    pairs.append((tid,current))
                    seen[body].add(tid)
                elif current and pairs[-1][0]==tid and body.strip():
                    current.replies.append(m)
                    current.terminal=True
        index=collections.defaultdict(set)
        for tid,pair in pairs:
            index[tid,digest(normalized(pair.user.body))].update(
                digest(normalized(m.body)) for m in pair.replies if m.body.strip())
        for tid,pair in pairs:
            if inherited_pair(tid,parents,index,pair):
                pair.disposition='compressionReplay'
            elif len(seen[pair.user.body])>100:
                pair.disposition='repeatedSessionSetup'
            elif tid in parents and not pair.replies:
                pair.disposition='unsourcedContinuation'
            yield 'hermes',tid,p,sig.hexdigest(),'hermes_local',pair


def pi(owner,config):
    root=Path(config['pi_session'])
    for f in sorted(root.glob('**/*.jsonl')):
        if f.is_symlink() or not f.resolve().is_relative_to(root.resolve()):
            raise ValueError('pi_alias')
        tid=None
        pairs=[]
        current=None
        sig=hashlib.sha256()
        with f.open('rb') as stream:
            for n,line in enumerate(stream,1):
                sig.update(line)
                r=json.loads(line)
                if r.get('type')=='session':
                    tid=r.get('id')
                m=r.get('message') or {}
                if not isinstance(m,dict) or m.get('role') not in ('user','assistant'):
                    continue
                body=visible(m.get('content'))
                msg=Message(str(r.get('id') or n),source_time(owner, r.get('timestamp')),body,'line:'+str(n),m.get('model') or '')
                if m['role']=='user':
                    current=Pair(msg,disposition=prompt_class(body))
                    pairs.append(current)
                elif current and body.strip():
                    current.replies.append(msg)
                    current.terminal=True
        if not tid:
            raise ValueError('pi_session_missing')
        for pair in pairs:
            yield 'pi',tid,f,sig.hexdigest(),'pi_local',pair


def bionic(owner,config):
    root=Path(config['bionic_store'])
    files=list(root.glob('projects/*/.internal/ng-sessions.sqlite'))+list(root.glob('.internal/ng-sessions.sqlite'))
    events={}
    stats=owner.counts['bionic']
    for p in sorted(files):
        if not p.resolve().is_relative_to(root.resolve()):
            raise ValueError('bionic_alias')
        with read_db(p) as db:
            entries={}
            for r in db.execute("""select id,previous_id,json_extract(entry_json,'$.message.role') role,
                                        json_extract(entry_json,'$.createdTimestamp') stamp,
                                        json_type(entry_json,'$.source') injected,
                                        json_extract(entry_json,'$.message.noAssistantResponse') skip
                                   from chat_entries"""):
                entries[r['id']]=dict(r)
            for r in db.execute("""select c.id,part.atom body from chat_entries c,
                                   json_each(c.entry_json,'$.message.parts') p,
                                   json_each(p.value) part
                                   where json_extract(c.entry_json,'$.message.role') in ('user','assistant')
                                   and json_extract(p.value,'$.type')='text' and part.key='text'
                                   and part.type='text' order by c.id,p.key"""):
                entries[r['id']].setdefault('text',[]).append(r['body'])
            sessions=list(db.execute('select session_id,committed_head_entry_id from sessions order by session_id'))
        identity=digest(json.dumps(entries,sort_keys=True))
        for s in sessions:
            k=s['committed_head_entry_id']
            visited=set()
            links=[]
            while k and k in entries and k not in visited:
                visited.add(k)
                links.append(k)
                k=entries[k]['previous_id']
            if k:
                stats['truncatedPaths']+=1
            current=None
            for k in reversed(links):
                row=entries[k]
                body='\n'.join(row.get('text',[]))
                msg=Message(k,source_time(owner, row['stamp']),body,'entry:'+k)
                if row['role']=='user':
                    if row['injected']=='object' or row['skip']:
                        current=None
                        stats['nonInteractivePlacements']+=1
                        continue
                    if k in events:
                        current=events[k][-1]
                        if current.user.body!=body:
                            raise ValueError('incompatible_shared_entry')
                        stats['sharedPlacements']+=1
                    else:
                        current=Pair(msg,disposition=prompt_class(body))
                        events[k]=('bionic',s['session_id'],p,identity,'bionic_entry',current)
                elif current and row['role']=='assistant' and body.strip():
                    if not any(x.key==k for x in current.replies):
                        current.replies.append(msg)
                        current.terminal=True
    yield from events.values()


def current_sources(owner,args,end):
    config=json.loads(args.library.read_text())
    for collect in [select_chat,hermes,pi,bionic]:
        if collect is select_chat and owner.apply:
            import second_brain
            if second_brain.current_chatgpt_archive(owner.c):
                owner.stats['chatgptVerifiedArchivePreserved']+=1
                continue
        for platform,tid,path,rev,origin,pair in collect(owner,config):
            if time.monotonic()+60>end:
                raise TimeoutError('stop_before_next_record')
            if owner.apply and not owner.c.in_transaction:
                owner.c.execute('BEGIN IMMEDIATE')
            owner.accept(platform,tid,path,rev,origin,pair)
            if len(owner.seen)%100==0:
                owner.finish_unit()
        owner.finish_unit()


# Application placement outranks a generic 'user' message label. These are
# reviewed contribution classifications, separate from the archived Turns.
HERMES_STATUS=re.compile(
    r'(?i)^\s*\[(?:your active task list was preserved across|important:\s*(?:background process|the user has)|'
    r'async delegation batch|context compaction|system:|still in progress\b)')
HERMES_CHECK=re.compile(
    r'(?i)^\s*(?:work kanban task t_|smoke test the configured|reply (?:with )?exactly'
    r'|use delegate_task exactly once|create one production-ready svg illustration for)')

def hermes_placement(text,channel,counts,compressed_greeting=False,automated=None):
    if automated in ('model_switch','async_delegation_complete') or HERMES_STATUS.search(text):
        return 'runtimeNotice'
    if channel=='cli':
        if compressed_greeting:
            return 'repeatedSessionSetup'
        if HERMES_CHECK.search(text):
            return 'toolRequest'
        if counts<2:
            return 'unresolvedCLI'
    return 'person'


def hermes_sides(config,targets):
    for p in brain.hermes_state_db_paths():
        if not p.resolve().is_relative_to(Path(config['hermes_state']).resolve()):
            raise ValueError('unregistered_hermes')
        profile,_=brain.hermes_profile_from_state_db(p)
        prefix=profile+':'
        with read_db(p) as db:
            parents={r[0]:r[1] for r in db.execute("""select s.id,s.parent_session_id from sessions s
                         join sessions p on s.parent_session_id=p.id where s.source='cli' and
                         p.source='cli' and p.end_reason='compression'""")}
            columns={r[1] for r in db.execute("pragma table_info(messages)")}
            q='''select m.id,m.session_id,m.content,s.source,m.timestamp,'''+(
                'm.display_kind' if 'display_kind' in columns else 'null')+'''
                 from messages m join sessions s on m.session_id=s.id
                 where m.role='user' order by m.timestamp,m.id'''
            batches=collections.defaultdict(list)
            for mid,session,text,channel,ts,automatic in db.execute(q):
                native=prefix+session+':'+str(mid)
                if native not in targets:
                    continue
                seen=set()
                root=session
                while root in parents:
                    if root in seen:
                        raise ValueError('cyclic_session')
                    seen.add(root)
                    root=parents[root]
                batches[root].append((native,session,text,channel,automatic))
        for root,rows in batches.items():
            count=sum(1 for k,_,t,_,_ in rows if targets[k]['disposition'] in ('input','answer') and not HERMES_STATUS.search(t))
            greetings={sid for _,sid,t,_,_ in rows if t.strip().casefold()=='hello'}
            for key,sid,t,channel,automatic in rows:
                recurrent=sid!=root and t.strip().casefold()=='hello' and root in greetings and len(greetings)>=4
                yield key,t,prefix+root,hermes_placement(t,channel,count,recurrent,automatic)


def bionic_sides(config,targets):
    root=Path(config['bionic_store'])
    files=list(root.glob('projects/*/.internal/ng-sessions.sqlite'))+list(root.glob('.internal/ng-sessions.sqlite'))
    for f in sorted(files):
        if not f.resolve().is_relative_to(root.resolve()):
            raise ValueError('bionic_alias')
        with read_db(f) as db:
            items={k:(prior,role,raw,skip,source) for k,prior,role,raw,skip,source in db.execute("""
                  select id,previous_id,json_extract(entry_json,'$.message.role'),
                    json_type(entry_json,'$.rawMessage'),json_extract(entry_json,'$.message.noAssistantResponse'),
                    json_type(entry_json,'$.source') from chat_entries""")}
            text=collections.defaultdict(list)
            for k,v in db.execute("""select c.id,part.atom from chat_entries c,
                           json_each(c.entry_json,'$.message.parts') p,json_each(p.value) part
                         where json_extract(c.entry_json,'$.message.role') in ('user','assistant')
                          and json_extract(p.value,'$.type')='text' and part.key='text'
                          and part.type='text' order by c.id,p.key"""):
                text[k].append(v)
            roots=list(db.execute("""select session_id,committed_head_entry_id from sessions
                  where parent_session_id is null and coalesce(is_transient,0)=0
                  and coalesce(is_temporary,0)=0 and companion_session_as is null"""))
        active={}
        for session,key in roots:
            chain=[]
            found=set()
            while key and key in items and key not in found:
                found.add(key)
                chain.append(key)
                key=items[key][0]
            if key:
                raise ValueError('broken_primary_path')
            current=None
            for k in reversed(chain):
                _,role,raw,skip,source=items[k]
                if role=='user':
                    current=k if k in targets and raw and not skip and not source else None
                    if current:
                        if current in active:
                            raise ValueError('ambiguous_primary_path')
                        active[k]=(session,[])
                elif current and role=='assistant':
                    body='\n'.join(text[k])
                    if body.strip():
                        active[current][1].append(brain.scrub_sensitive_text(body))
        for k in items.keys() & targets.keys():
            reason='helperSession'
            sid=targets[k]['thread_ref']
            if k in active:
                sid,answers=active[k]
                reason='person' if digest(normalized('\n'.join(answers)))==targets[k]['response_digest'] else 'branchMismatch'
            yield k,'\n'.join(text[k]),sid,reason


def review_sides(owner,config):
    c=owner.c
    changes=[]
    has_table=c.execute("select 1 from sqlite_master where name='contribution_source_roles'").fetchone()
    for platform,adapter in [('hermes',hermes_sides),('bionic',bionic_sides)]:
        available=list(c.execute("""SELECT * FROM contribution_occurrences WHERE platform=?
                AND disposition IN ('answer','input','unanswered')""",(platform,)))
        targets={x['input_ref']:x for x in available}
        if len(targets)!=len(available):
            raise ValueError('ambiguous_source_reference')
        seen=set()
        for k,body,root,kind in adapter(config,targets):
            t=targets[k]
            if k in seen or digest(normalized(brain.scrub_sensitive_text(body)))!=t['prompt_digest']:
                raise ValueError('source_review_mismatch')
            seen.add(k)
            record=(t['event_key'],t['prompt_digest'],t['response_digest'],'primary-session-v1',kind,root)
            old=c.execute("""select event_key,prompt_digest,response_digest,rubric,classification,primary_thread
                from contribution_source_roles where event_key=? and prompt_digest=? and response_digest=?
                and rubric=?""",record[:4]).fetchone() if has_table else None
            if old and tuple(old)!=record:
                raise ValueError('actor_revision_required')
            if not old:
                changes.append(record)
            owner.counts[platform][('paired_' if t['disposition'] in ('input','answer') else 'pending_')+kind]+=1
        if seen!=targets.keys():
            raise ValueError('native_role_missing')
    if owner.apply:
        with c:
            c.execute('BEGIN IMMEDIATE')
            c.execute("""CREATE TABLE IF NOT EXISTS contribution_source_roles(
               event_key TEXT NOT NULL REFERENCES contribution_occurrences(event_key),
               prompt_digest TEXT NOT NULL, response_digest TEXT NOT NULL, rubric TEXT NOT NULL,
               classification TEXT NOT NULL, primary_thread TEXT NOT NULL, reviewed_utc TEXT NOT NULL,
               PRIMARY KEY(event_key,prompt_digest,response_digest,rubric))""")
            for r in changes:
                check=c.execute("""select prompt_digest,response_digest from contribution_occurrences
                             where event_key=?""",(r[0],)).fetchone()
                if not check or tuple(check)!=r[1:3]:
                    raise ValueError('source_changed_during_review')
                c.execute("insert into contribution_source_roles values(?,?,?,?,?,?,?)",(*r,brain.now_iso()))
