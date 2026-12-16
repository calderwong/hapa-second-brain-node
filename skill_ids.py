"""Immutable owner occurrence keys and readable, chronologically sortable handles.

Time and model observations can be corrected. The suffix never includes them.
Each published private index keeps the previous handle as a resolvable alias.
"""
from collections import defaultdict
from datetime import datetime, timezone
import re
from skill_sources import key

HARNESSES = {
    'codex':'CX','chatgpt':'CG','windsurf':'WS','notebooklm':'NL',
    'pi':'PI','bionic':'BI','hermes':'HM','grok':'GR',
}
AGENTS = {
    'sol':'SOL','astra':'AST','luna':'LUN','ornith':'ORN','terra':'TER',
    'loom':'LOM','linden':'LIN','spark':'SPK','chatgpt':'GPT'
}
UNKNOWN = {'unknown','unavailable','undefined','assistant','n/a','not recorded','default',
           'notebooklm','codex','pi','grok','hermes','chatgpt','bionic','windsurf','auto',''}
ID = re.compile(r'^(?:[0-9]{8}T[0-9]{6}\.[0-9]{6}Z|UNDATED)-[A-Z0-9]{1,7}-'
                r'[A-Z0-9]{1,12}-[A-Z0-9]{2}-([0-9a-f]{24})$')


def instant(v):
    stamp = v.input_stamp
    if not stamp or v.time_basis == 'undated':
        return None
    try:
        d = datetime.fromisoformat(stamp.replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def model_code(name):
    if name in UNKNOWN:
        return 'UNK'
    if ' / ' in name or ' + ' in name:
        return 'MIX'
    match = re.fullmatch(r'gpt[- ]?([0-9]+)(?:[.-]([0-9]))?(o)?(?:-(.+))?', name)
    if match:
        suffix = match[4] or ''
        variant = {'mini':'M','nano':'N','thinking':'T','pro':'P','codex':'C','codex-spark':'CS',
                   'instant':'I','chat-latest':'L','high':'H','low':'L'}.get(suffix,'')
        if suffix and suffix not in AGENTS and not variant:
            variant = 'X'+key(name)[:3].upper()
        return 'G'+match[1]+(match[2] or '')+('O' if match[3] else '')+variant
    if re.fullmatch(r'o[1-9](-mini)?', name):
        return name[:2].upper()+('M' if 'mini' in name else '')
    # Distinct stable short-surrogate codes for other exact recorded model IDs.
    return 'Z'+key(name)[:6].upper()


def parts(v):
    if not v.paired:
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
        return AGENTS.get(a, 'Z'+key(a)[:5].upper()), model, 'explicit-agent'
    families = [AGENTS.get(m.split('-')[-1]) for m in distinct]
    if len(set(families)) > 1:
        return 'MIX', model, 'mixed-families'
    if families and families[0] and model != 'PART':
        return families[0], model, 'recorded-model-family'
    return 'UNK', model, 'unrecorded-agent'


def public_time(v):
    when = instant(v)
    return when.strftime('%Y%m%dT%H%M%S.%fZ') if when else 'UNDATED'


def handle(v):
    agent, model, _ = parts(v)
    ident = '-'.join((public_time(v), agent, model, HARNESSES[v.platform], v.ref[:24]))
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
    return public_time(v), recorded if recorded is not None else v.order, v.ref


def ordered(items):
    groups = defaultdict(list)
    for v in items.values():
        groups[v.conversation].append(v)
    return [(conversation, sorted(rows,key=position)) for conversation,rows in sorted(groups.items())]


def locator(v):
    """Private rehydration, distinct from the supports for semantic inference."""
    return dict(id=handle(v), occurrence=v.ref, revision=v.revision, harness=v.platform,
                agentBasis=parts(v)[2], timeBasis=v.time_basis if instant(v) else 'undated',
                at=instant(v).isoformat() if instant(v) else None,
                nativeThread=v.native_thread, nativeInput=v.input_id, inputDigest=v.digest,
                inputMessage=v.message, ownerTurn=v.owner_turn, sourceVersion=v.native_source,
                sourceOrder=v.prompt_order, paired=v.paired, complete=v.complete,
                replyDigest=v.reply_digest, replyMessages=list(v.base_refs),
                nativeReplies=list(v.reply_refs), models=list(v.models))
