"""Parse the verified archive as inert evidence. A message graph is not a timeline.

An account-scoped archive observation includes every node. Exact source reads are
made by member receipt and native address. Only visible content enters the owner
text projection. Auxiliary group and task evidence has separate eligibility.
"""
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from time import monotonic
import argparse

from chatgpt_archive import (MIB, connection, digest, encode, guard, lock, measured,
                             member, now, opaque, original, parse, require, utc, write)
from second_brain import scrub_sensitive_text as scrub

POLICY = 'chatgpt/archive-parent-v1'
HIDDEN = frozenset(('thoughts', 'reasoning_recap'))
TEXT = frozenset(('text', 'multimodal_text'))


def native(v):
    require(type(v) is str and 0 < len(v) <= 512 and v.strip() == v and '\0' not in v, 'missing_native_key')
    return v


def parts(body):
    if body.get('content_type') in HIDDEN:
        return None
    require(body.get('content_type') in TEXT, 'unknown_message_kind')
    out = []
    for x in body['parts']:
        if type(x) is str:
            out.append(x)
        elif x.get('content_type') == 'audio_transcription':
            require(type(x.get('text')) is str, 'unreadable_transcription')
            out.append(x['text'])
        else:
            require(x.get('content_type') in ('image_asset_pointer', 'audio_asset_pointer',
                                              'real_time_user_audio_video_asset_pointer'), 'unclassified_part')
    return out or None


def pointers(obj, key='content.parts'):
    if isinstance(obj, list):
        for i, el in enumerate(obj):
            yield from pointers(el, key+'.'+str(i))
    elif isinstance(obj, dict):
        if type(obj.get('asset_pointer')) is str:
            yield key, obj
        for k, v in obj.items():
            if isinstance(v, (list, dict)):
                yield from pointers(v, key+'.'+k)


def assets(m, members):
    records = {}
    def add(key, path, x):
        name = key+'.dat'
        reg = members.get(name)
        info = records.setdefault(key, dict(id=key, locations=[], member=name if reg else None,
                                            receipt=reg['receipt'] if reg else None, sha=reg['sha'] if reg else None,
                                            size=reg['size'] if reg else None, declared=[], mime=None,
                                            width=None, height=None, kind=None))
        info['locations'].append(path)
        for k in ('width','height'):
            if type(x.get(k)) is int:
                info[k] = x[k]
        info['mime'] = x.get('mime_type') or info['mime']
        info['kind'] = x.get('content_type') or info['kind']
        size = x.get('size_bytes', x.get('size'))
        if type(size) is int and size not in info['declared']:
            info['declared'].append(size)
    for path, x in pointers(m['content'].get('parts', [])):
        scheme, sep, key = x['asset_pointer'].partition('://')
        require(sep and scheme in ('sediment','file-service') and '/' not in key, 'unchecked_pointer')
        add(native(key), path, x)
    for i, x in enumerate((m.get('metadata') or {}).get('attachments') or []):
        add(native(x['id']), 'metadata.attachments.'+str(i), x)
    return list(records.values())


def footprint(texts):
    if texts is None:
        return '', None, False
    raw = '\n'.join(texts)
    safe = scrub(raw)
    return safe, measured(texts), raw != safe


def node_record(k, n, members):
    require(n['id'] == k, 'node_identity_disagreement')
    m = n['message']
    if m is None:
        require(n['parent'] is None, 'null_non_root')
        return dict(id=k, role='root', parent=None)
    require(native(m['id']) == k, 'message_identity_disagreement')
    meta = m.get('metadata') or {}
    role = m['author']['role']
    kind = m['content']['content_type']
    require(role in ('user', 'assistant') and (role=='assistant' or kind in TEXT), 'unknown_role')
    require(not meta.get('is_visually_hidden_from_conversation') and m.get('recipient','all')=='all',
            'unclassified_visibility')
    strings = parts(m['content'])
    body, metrics, redacted = footprint(strings)
    attachments = assets(m, members) if kind not in HIDDEN else []
    state = ('restricted' if kind in HIDDEN else 'text' if body.strip() else 'media'
             if attachments else 'blank' if strings else 'not_observed')
    return dict(id=k, role=role, parent=n['parent'], reported_parent=meta.get('parent_id'),
                kind=kind, clock=utc(m.get('create_time')), model=meta.get('model_slug'),
                updated=utc(m.get('update_time')), state=state, body=body, exact=metrics,
                audio=any(type(p)==dict and p.get('content_type')=='audio_transcription'
                          for p in m['content'].get('parts',[])) if kind in TEXT else False,
                scrubbed=redacted, assets=attachments, envelope=digest(encode(m)),
                automatic=bool(meta.get('automation_title') or meta.get('is_async_task_result_message')),
                asynchronous=meta.get('async_task_original_message_id'))


def walk(nodes, head):
    """Use the exported mapping parent, never the separately reported metadata parent."""
    children = defaultdict(list)
    for i, r in nodes.items():
        require(r['parent'] is None or r['parent'] in nodes, 'missing_parent')
        children[r['parent']].append(i)
    require(len(children[None])==1 and head in nodes, 'unresolved_root_or_head')
    stack = [(children[None][0], None, 0)]
    order = []
    while stack:
        k, last_user, depth = stack.pop()
        r = nodes[k]
        r.update(depth=depth, order=len(order), owner=last_user, active=False,
                 children=children[k])
        order.append(k)
        for child in reversed(children[k]):
            stack.append((child, k if r['role']=='user' else last_user, depth+1))
    require(len(order)==len(nodes), 'cycle_or_unplaced_node')
    i = head
    while i is not None:
        nodes[i]['active'] = True
        i = nodes[i]['parent']
    require(not nodes[head]['children'], 'nonterminal_active_head')
    return order


def answer_paths(k, nodes):
    # Sibling user edits stop the preceding execution. They do not clone its reply.
    paths = []
    stack = [(k, ())]
    while stack:
        node, path = stack.pop()
        edges = [x for x in nodes[node]['children'] if nodes[x]['role'] != 'user']
        stop = len(edges) != len(nodes[node]['children'])
        if not edges or stop:
            paths.append(path)
        for x in reversed(edges):
            stack.append((x, path+(x,)))
    return paths


def anchor(k, nodes, raw):
    v = nodes[k]
    paths = answer_paths(k, nodes)
    eligible = [tuple(x for x in path if nodes[x]['state']=='text' and not nodes[x]['automatic'])
                for path in paths]
    if v['active']:
        picked = []
        p = k
        while True:
            child = next((x for x in nodes[p]['children'] if nodes[x]['active']), None)
            if child is None or nodes[child]['role']=='user':
                break
            picked.append(child)
            p = child
        ix = paths.index(tuple(picked))
        basis = 'export_current_path'
    elif len(paths)==1:
        ix = 0
        basis = 'unique_alternate'
    else:
        ix = None
        basis = 'ambiguous_alternate'
    output = list(eligible[ix]) if ix is not None else []
    exact = [s for i in output for s in parts(raw[i]['message']['content'])]
    state = 'visible' if output else 'ambiguous' if ix is None else 'no_visible_text_observed'
    return dict(input=k, sent=v['clock'], completed=None, parent=v['owner'], active=v['active'],
                state=state, paths=paths, selection=ix, basis=basis, replies=output,
                output=measured(exact or None), alternates=[list(x) for x in eligible],
                provenance='account_user_role', consumed=None)


def graph(t, members, offset):
    tid = native(t['id'])
    require(tid==t['conversation_id'] and not t.get('is_do_not_remember'), 'thread_scope')
    raw = t['mapping']
    # Some early exports use an empty string as the one null root key.
    nodes = {(k if k=='' and n['message'] is None else native(k)):node_record(k,n,members)
             for k,n in raw.items()}
    order = walk(nodes, t['current_node'])
    for k in order:
        if 'children' in raw[k]:
            require(set(raw[k]['children'])==set(nodes[k]['children']), 'disagreeing_edge')
    turns = [anchor(k,nodes,raw) for k in order if nodes[k]['role']=='user']
    return dict(thread=tid, offset=offset, title=scrub(t.get('title') or ''), created=utc(t.get('create_time')),
                updated=utc(t.get('update_time')), model=t.get('default_model_slug'),
                head=t['current_node'], order=order, nodes=nodes, turns=turns)


def side_records(kind, data, account):
    """No attribution by room membership. These cannot enter the personal denominator."""
    for offset,t in enumerate(data['chats'] if kind=='group' else data):
        thread=native(t['id'])
        source=t['messages' if kind=='group' else 'turns']
        seen=set()
        records=[]
        for pos,m in enumerate(source):
            key=native(m['id'])
            require(key not in seen,'duplicate_auxiliary_address')
            seen.add(key)
            r=dict(id=key, role=m['role'], envelope=digest(encode(m)), offset=pos,
                   sent=m.get('created_at'), updated=m.get('updated_at'), parent=m.get('previous_turn_id'))
            if kind=='group':
                text=m.get('text')
                r['body'], r['exact'], r['scrubbed']=footprint([text] if isinstance(text,str) else None)
                r['attachments']=[dict(kind=a.get('type'),target=a.get('target_id'),offset=i)
                                  for i,a in enumerate(m.get('attachments') or [])]
            else:
                r['items']=[item.get('type') for item in (m.get('input_items') or m.get('output_items') or [])]
                r['status']=m.get('turn_status')
            records.append(r)
        yield dict(thread=thread, offset=offset, eligible=False, reason='unknown_sender' if kind=='group'
                   else 'separate_task_scope', account_member=any(digest(u['id'])==account for u in t.get('members',[])),
                   messages=records)


def records(c, kind='conversation'):
    for r in c.execute('SELECT * FROM observations WHERE kind=? ORDER BY rowid',(kind,)):
        require(r['hash']==digest(r['body']), 'changed_observation')
        yield r,parse(r['body'])


def report(c):
    counts = Counter()
    for _,g in records(c):
        counts['threads']+=1
        counts['zero_user_threads']+=int(not g['turns'])
        counts['branched']+=int(any(len(x['children'])>1 for x in g['nodes'].values()))
        for r in g['nodes'].values():
            counts[r['role']]+=1
            if r['role']=='root':
                continue
            counts[r['role']+'_'+r['state']]+=1
            counts['scrubbed']+=int(r['scrubbed'])
            counts['asset_occurrences']+=len(r['assets'])
            counts['asset_resolved']+=sum(bool(x['member']) for x in r['assets'])
            counts['asset_length_disagreement']+=sum(bool(x['member'] and x['declared'] and x['size'] not in x['declared']) for x in r['assets'])
            if r['role']=='assistant':
                counts['automatic']+=int(r['automatic'])
                counts['no_user_parent']+=int(r['owner'] is None)
        for t in g['turns']:
            v=g['nodes'][t['input']]
            counts[t['basis']]+=1
            counts[t['state']]+=1
            counts['paired_text']+=int(bool(t['replies']) and v['state']=='text')
            counts['multiple_paths']+=int(len(t['paths'])>1)
            counts['paired_transcript']+=int(any(g['nodes'][x]['audio'] for x in t['replies']))
    for kind in ('group','codex'):
        for _,g in records(c,kind):
            counts[kind+'_threads']+=1
            counts[kind+'_entries']+=len(g['messages'])
    return dict(observed=counts, policy=POLICY, provider_history_complete=None)


def prepare(home, seconds=1800):
    deadline=monotonic()+min(1800,seconds)
    with lock(home),original(home) as (c,z,pin,ed),closing(connection(home/'observations.sqlite',cap=640*MIB)) as out:
        out.executescript('''
          CREATE TABLE IF NOT EXISTS observations(kind TEXT, thread TEXT, receipt TEXT NOT NULL, id TEXT UNIQUE NOT NULL,
            body TEXT NOT NULL, hash TEXT NOT NULL, PRIMARY KEY(kind,thread));
          CREATE TABLE IF NOT EXISTS accepted(receipt TEXT PRIMARY KEY,edition TEXT NOT NULL,policy TEXT NOT NULL,
            n INTEGER NOT NULL,at TEXT NOT NULL);
        ''')
        members={r['name']:r for r in c.execute('SELECT * FROM member')}
        files={n:'conversation' for n in pin['shards']}
        for name, kind in [('group_chats.json','group'),('codex.json','codex')]:
            if name in members:
                files[name]=kind
        accepted={r['receipt']:r for r in out.execute('SELECT * FROM accepted')}
        require(set(accepted)<={members[n]['receipt'] for n in files}, 'unexpected_receipt')
        for name,kind in files.items():
            guard(home,deadline)
            receipt=members[name]['receipt']
            if receipt in accepted:
                r=accepted[receipt]
                require((r['edition'],r['policy'])==(ed['id'],POLICY)
                        and out.execute('SELECT count(*) FROM observations WHERE receipt=?',(receipt,)).fetchone()[0]==r['n'],
                        'changed_checkpoint')
                continue
            data,_=member(c,z,name)
            seq=(graph(t,members,i) for i,t in enumerate(data)) if kind=='conversation' else side_records(kind,data,pin['account_pin'])
            with out:
                n=0
                for g in seq:
                    blob=encode(g)
                    out.execute('INSERT INTO observations VALUES(?,?,?,?,?,?)',
                                (kind,g['thread'],receipt,opaque('observation'),blob,digest(blob)))
                    n+=1
                out.execute('INSERT INTO accepted VALUES(?,?,?,?,?)',(receipt,ed['id'],POLICY,n,now()))
        packet=report(out)
        packet.update(edition=ed['id'],receipts=len(files),container=ed['container'])
        write(home/'observations.json',packet)
        return packet


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    print(encode(prepare(ap.parse_args().work)))
