"""Immutable owner occurrence keys and readable, chronologically sortable handles.

Time and model observations can be corrected. The suffix never includes them.
Each published private index keeps the previous handle as a resolvable alias.
"""
from collections import defaultdict
from datetime import datetime, timezone
import re
from skill_sources import key

# These describe the product actor recorded by the owner, never an adopted persona.
CLIENT_ACTORS = {
    'codex':('CDX','OpenAI Codex'),'chatgpt':('GPT','OpenAI ChatGPT'),
    'windsurf':('CAS','Windsurf Cascade'),'notebooklm':('NLM','Google NotebookLM'),
    'pi':('PI','Pi'),'bionic':('BIO','Bionic'),'hermes':('HER','Hermes Agents'),
    'grok':('GRK','xAI Grok'),'claude':('CLD','Anthropic Claude')
}
MODELS = {
    'bidi':'BIDI','research':'RSCH','text-davinci-002-render-sha':'D2R',
    'text-davinci-002-render-sha-mobile':'D2RM','o3-pro':'O3P','o4-mini-high':'O4MH',
    'qwen38-flash-next':'Q38F','qwen38-flash-next:coding':'Q38FC',
    'qwen38-flash-next:fast':'Q38FF','qwen3.8-flash-next-ud-q4_k_xl':'Q38Q4',
    'grok-build':'GRB','grok-4.6':'GR46','gpt-reserve':'GRES',
    'anthropic/claude-fable-5':'CF5','mtplx-qwen36-27b-optimized-speed':'Q3627',
    'gpt-6-astra-wm':'G6W','gpt-5.6-sol-wm':'G56W','gpt-5-t-mini':'G5TM',
    'gpt-5-6-auto-thinking':'G56AT',
}


HARNESSES = {
    'codex':'CX','chatgpt':'CG','windsurf':'WS','notebooklm':'NL',
    'pi':'PI','bionic':'BI','hermes':'HM','grok':'GR',
    'claude':'CC',
}
AGENTS = {
    'sol':'SOL','astra':'AST','luna':'LUN','ornith':'ORN','terra':'TER',
    'loom':'LOM','linden':'LIN','spark':'SPK','chatgpt':'GPT'
}
UNKNOWN = {'unknown','unavailable','undefined','assistant','n/a','not recorded','default',
           'notebooklm','codex','pi','grok','hermes','chatgpt','bionic','windsurf','auto',''}
ID = re.compile(r'^(?:[0-9]{8}T[0-9]{6}\.[0-9]{6}Z~?|UNDATED(?:[.][a-f0-9]{8}[.][0-9]{9})?)-[A-Z0-9]{1,7}-'
                r'[A-Z0-9]{1,12}-[A-Z0-9]{2}-([0-9a-f]{24})$')


def instant(v, *, native=True):
    stamp = (v.clock if native else None) or v.input_stamp
    if not stamp or (v.clock_basis if native and v.clock_basis else v.time_basis) == 'undated':
        return None
    try:
        d = datetime.fromisoformat(stamp.replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def model_code(name):
    name=(name or '').strip().casefold().removeprefix('openai/')
    if name in MODELS:
        return MODELS[name]
    if name in UNKNOWN:
        return 'UNK'
    if ' / ' in name or ' + ' in name:
        # The imported thread lists possible models. No proof of a hand-off.
        return 'SET'
    match = re.fullmatch(r'gpt[- ]?([0-9]+)(?:[.-]([0-9]))?(o)?(?:-(.+))?', name)
    if match:
        suffix = match[4] or ''
        variant = {'mini':'M','nano':'N','thinking':'T','pro':'P','codex':'C','codex-spark':'CS',
                   'instant':'I','chat-latest':'L','high':'H','low':'LO'}.get(suffix,'')
        if suffix and suffix not in AGENTS and not variant:
            variant = 'X'+key(name)[:3].upper()
        return 'G'+match[1]+(match[2] or '')+('O' if match[3] else '')+variant
    # Claude names its line first and its version after it, sometimes with a date.
    match = re.fullmatch(r'claude-(fable|opus|sonnet|haiku)-([0-9]{1,2})(?:-([0-9]))?(?:-[0-9]{8})?', name)
    if match:
        return 'C'+match[1][0].upper()+match[2]+(match[3] or '')
    if re.fullmatch(r'o[1-9](-mini)?', name):
        return name[:2].upper()+('M' if 'mini' in name else '')
    # Distinct stable short-surrogate codes for other exact recorded model IDs.
    return 'Z'+key(name)[:6].upper()


def parts(v):
    if not v.paired:
        trace=v.run_window or {}
        observed=trace.get('inputProfiles',()) if v.platform=='codex' and trace.get('turn') else ()
        if v.platform=='chatgpt' and v.input_profile:
            return 'GPT',model_code(v.input_profile['model']),'input-message-product'
        profiles={m.casefold() for m in observed if m.casefold() not in UNKNOWN}
        if len(profiles)>1:
            return 'MIX','MIX','multiple-input-profiles'
        if profiles:
            model=next(iter(profiles))
            agent=AGENTS.get(model.removesuffix('-wm').split('-')[-1])
            return agent or 'CDX',model_code(model),'input-run-family' if agent else 'input-run-product'
        return 'NA','NA','no-linked-text'
    values = [(m or '').strip().casefold() for m in v.models]
    distinct = sorted(set(m for m in values if m not in UNKNOWN))
    if len(distinct)>1:
        model = 'MIX'
    elif not distinct:
        model = 'UNK'
    elif len(distinct)==1 and any(x in UNKNOWN for x in values):
        model = 'PART'
    else:
        model = model_code(distinct[0])
    # A model-family marker helps identify Sol/Astra etc., without asserting
    # the identity of an individual session, account or adopted persona.
    if v.agent:
        a = v.agent.casefold()
        return AGENTS.get(a, 'Z'+key(a)[:5].upper()), model, v.agent_basis or 'explicit-agent'
    families = [AGENTS.get(m.removesuffix('-wm').split('-')[-1]) for m in distinct]
    if len(set(families)) > 1:
        return 'MIX', model, 'mixed-families'
    if families and families[0] and model != 'PART':
        return families[0], model, 'recorded-model-family'
    if v.platform in CLIENT_ACTORS and v.actor_label == CLIENT_ACTORS[v.platform][1]:
        return CLIENT_ACTORS[v.platform][0], model, 'recorded-product'
    return 'UNK', model, 'unrecorded-agent'


def public_time(v, *, native=True):
    when = instant(v, native=native)
    return when.strftime('%Y%m%dT%H%M%S.%fZ') if when else 'UNDATED'


def handle(v):
    agent, model, _ = parts(v)
    stamp=public_time(v)
    if stamp!='UNDATED' and (v.clock_basis or v.time_basis)=='interval':
        stamp+='~'
    # This is a sequence under one source, never a guessed day.
    if stamp=='UNDATED' and isinstance(v.source_order,int) and 0<=v.source_order<10**9:
        stamp+=f'.{v.conversation[:8]}.{v.source_order:09d}'
    ident = '-'.join((stamp, agent, model, HARNESSES[v.platform], v.ref[:24]))
    if not ID.fullmatch(ident):
        raise ValueError('invalid_turn_id')
    return ident


def lookup(items):
    output, suffixes = {}, set()
    for v in items.values():
        ident = handle(v)
        if ident in output or v.ref[:24] in suffixes:
            raise ValueError('turn_id_collision')
        output[ident] = v
        suffixes.add(v.ref[:24])
    return output


def position(v):
    # Within a source use actual date when available, then native order.
    recorded = v.prompt_order
    if v.platform == 'codex' and (v.input_id or '').isdigit():
        recorded = int(v.input_id)
    return public_time(v, native=False), recorded if recorded is not None else v.order, v.ref


def ordered(items):
    groups = defaultdict(list)
    for v in items.values():
        groups[v.conversation].append(v)
    return [(conversation, sorted(rows,key=position)) for conversation,rows in sorted(groups.items())]


def locator(v):
    """Private rehydration, distinct from the supports for semantic inference."""
    return dict(id=handle(v), occurrence=v.ref, revision=v.revision, harness=v.platform,
                agentBasis=parts(v)[2], timeBasis=(v.clock_basis or v.time_basis) if instant(v) else 'undated',
                agentCode=parts(v)[0], modelCode=parts(v)[1], harnessCode=HARNESSES[v.platform],
                actor=v.actor_label, originalStamp=v.input_stamp, inputKind=v.input_kind,
                at=instant(v).isoformat() if instant(v) else None,
                inputProfile=v.input_profile,
                runWindow=v.run_window, nativeThread=v.native_thread, nativeInput=v.input_id, inputDigest=v.digest,
                inputMessage=v.message, ownerTurn=v.owner_turn, sourceVersion=v.native_source,
                sourceOrder=v.prompt_order, paired=v.paired, complete=v.complete,
                replyDigest=v.reply_digest, replyMessages=list(v.base_refs),
                nativeReplies=list(v.reply_refs), models=list(v.models), replyParts=list(v.reply_parts),
                replyPhases=v.reply_phases,
                rawKey=v.raw_key, nativeOrder=v.source_order, alignment=v.alignment, origin=v.origin,
                channel=v.source, ledger=v.ledger_link,
                ownerReplyState=v.owner_reply_state, bodyKey=v.body_hash, parent=v.branch_parent,
                interval=v.interval, label=v.context_class, currentSource=v.edition_source)


def by_source(items):
    """Conversation order does not pretend undated sources happened after dated ones."""
    groups=defaultdict(list)
    for v in items.values():
        groups[v.conversation].append(v)
    for thread, group in sorted(groups.items()):
        local_order = all(v.source_order is not None for v in group) and (
            len({v.source_order for v in group})==len(group))
        # For mixed channels, base message indexes are only local to their SQL
        # thread. Use them for order only when the source itself supplies them.
        only_sequence = local_order and all(v.platform in ('grok','windsurf','notebooklm','codex','bionic')
                                           for v in group)
        if only_sequence:
            ordered_rows = sorted(group, key=lambda x:x.source_order)
        else:
            ordered_rows = sorted(group, key=lambda x:(public_time(x),position(x)))
        yield thread, ordered_rows


def alias_table(locators, previous=(), *, reviewed_attachments=()):
    """Preserve old full IDs, never infer identity from a timestamp or a prefix."""
    old={}
    current={}
    suffixes={}
    reviewed={r['ref']:r for r in reviewed_attachments}
    if len(reviewed)!=len(reviewed_attachments):
        raise ValueError('duplicate_attached_revision')
    for loc in locators:
        ref=loc['occurrence']
        label=loc['id']
        if not ID.fullmatch(label) or ID.fullmatch(label)[1] != ref[:24]:
            raise ValueError('invalid_identifier')
        if ref in current or ref[:24] in suffixes:
            raise ValueError('turn_id_collision')
        suffixes[ref[:24]]=ref
        current[ref]=loc
    for prior in previous:
        ref=prior['occurrence']
        if ref not in current:
            continue
        loc=current[ref]
        label,digest=loc['id'],loc['inputDigest']
        if digest!=prior['inputDigest']:
            proof=reviewed.pop(ref,None)
            if (not proof or proof['previous']!=prior['inputDigest'] or proof['current']!=digest
                or proof['alias']!=prior['id'] or proof['source']!=prior['sourceVersion']
                or prior['harness']!='chatgpt' or loc['harness']!='chatgpt'
                or not prior['origin'].startswith('connector_interval') or loc['origin']!='openai_export'
                or not proof['body'] or proof['body']!=prior['bodyKey'] or proof['body']!=loc['bodyKey']
                or prior['inputKind']!=loc['inputKind'] or any(
                    not proof[k] or prior[k]!=proof[k] or loc[k]!=proof[k]
                    for k in ('nativeThread','nativeInput'))):
                raise ValueError('changed_input_revision')
        for alias in [prior['id'], *prior.get('aliases',[])]:
            match=ID.fullmatch(alias)
            if not match or match[1]!=ref[:24]:
                raise ValueError('prior_alias_not_bound')
            if alias!=label:
                old.setdefault(ref,set()).add(alias)
    if reviewed:
        raise ValueError('unmatched_attached_revision')
    return {ref:sorted(v) for ref,v in old.items()}


def input_profiles(row):
    if row.get('inputProfile'):
        return [row['inputProfile']['model']]
    return (row.get('runWindow') or {}).get('inputProfiles',[])


def legend(locators):
    agents={v:k.title() for k,v in AGENTS.items()}
    agents.update(dict(CLIENT_ACTORS.values()))
    agents.update(UNK='Agent not recorded', NA='No reply or known run profile',
                  MIX='Several families or an ambiguous agent')
    models=defaultdict(set)
    for x in locators:
        for m in (x['models'] if x['paired'] else input_profiles(x)):
            if m and str(m).strip().casefold() not in UNKNOWN:
                models[x['modelCode']].add(m)
    definitions={k:' or '.join(sorted(v)) for k,v in models.items()}
    definitions.update(NA='No reply or known run profile', UNK='Model not recorded',
                       MIX='Several recorded models', PART='Some message models missing',
                       SET='Model list at conversation level only')
    return {'harness':{v:k for k,v in HARNESSES.items()}, 'agent':agents, 'model':definitions}
