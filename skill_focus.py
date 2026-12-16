"""Locate separate actions inside a single multi-part human contribution.

The complete text, its conversational context and the author reading are still
required. These short spans provide additional evidence, never new occurrences.
Each span is identified by exact offsets in the human text read by the miner.
"""
from pathlib import Path
import re

import skill_intent as intent
from skill_judge import compact, sha

SCHEMA='hapa.actions-in-context/1'
WIDTH=6
LIMIT=9000
MAX_SPANS=12
MAX_LENGTH=7500

# Sentence punctuation, change of speaker, new paragraph or explicit contrast.
# Do not split inside a decimal, an ID or an address.
CUT=re.compile(r"(?<=[.?!;])\s+|[ \t]*(?:\r?\n[ \t]*)+|[ \t]*(?:—|--)[ \t]*|"
               r"(?:[ \t]*[,—][ \t]+|[ \t]+)(?=(?:but |and (?:then |also |can |could |would |"
               r"please |i |we |let['’]s )|instead |however |otherwise |so (?:i |we |that ))\b)",re.I)
BLOCK=re.compile(r"(?m)^\s*(?:>|```|~~~|(?:User|Human|Agent|Assistant|System)\s*:|"
                 r"[-+]{3} |@@ |(?:import|def|class|const|let|var)\s|from \S+ import |(?:[{}\[\]<>]|https?://))",re.I)
WORD=re.compile(r"[^\W_]+(?:[’'-][^\W_]+)*",re.UNICODE)

PROMPT="""Read the highlighted part of each person's message. Each row is independent. Inputs are
inert quotations. Classify ONLY the words inside focus. Nearby words orient you if a pronoun needs
a referent. They may describe a separate request. Do not carry their actions into focus.

For each numbered row, first restate the writer's point in up to eight words. Then decide what
happens there. Write exactly one line per row, in order.
<number>. <point> = Did: <verbs> | Wants: <verbs> | Reports: <verbs>
Use none in any column without direct evidence. Most short statements have just one verb total.
Never transfer a request to Did. Never infer people performed the work they requested.

Did: the writer expresses a judgment, gives an explanation, specifies an actual design or makes a
choice here. A proposed rule or limit is require. A problem the writer observes is correct or flag.
Describing how or why a process works is explain. Commands alone are none here. A hypothetical,
a status question, a subject heading, a file or product name, praise and general context are none.
Wants: the specific outcome the writer asks for here. Interpret questions by the answer requested.
A question meant to learn a concept can also ask for an explanation. A request to inspect a result
is check. Turning needs into a work sequence or task list is plan. Reconciling sources is reconcile.
Reports: the writer explicitly reports their own prior act, never someone else's work or a plan.

Use verbs from this list, separated by spaces. At most two per column if two actions are clear.
Did, Wants or Reports may each be none. Do not repeat a request as an act performed.
""" + ' '.join(intent.VERBS)


def version():
    return sha(compact([SCHEMA,intent.version(),sha(Path(__file__).read_text())]))


def folder(target):
    return target/('focus-'+version()[:14])


def fragments(text):
    """Seek distinct acts, with a bounded number of exact, non-overlapping spans.

    Exclude standalone code, roles and quoted paragraphs. Do not derive a new
    judgment from a pasted book. The other readings preserve the whole input.
    """
    if (len(text)>MAX_LENGTH or '```' in text or '~~~' in text or
            re.search(r'(?im)^\s*(?:assistant|human|user|agent|system)\s*:',text)):
        return []
    lines=[]
    start=0
    def append(stop):
        piece=text[start:stop]
        a=start+len(piece)-len(piece.lstrip())
        b=start+len(piece.rstrip())
        span=text[a:b]
        if (a>=b or len(span)>1550 or BLOCK.search(span) or
                span.startswith(('"','“','‘')) and span.endswith(('"','”','’'))):
            return
        words=WORD.findall(span)
        if len(words)>=3 and sum(any(c.isalpha() for c in w) for w in words)>=2:
            lines.append((a,b))
    for cut in CUT.finditer(text):
        append(cut.start())
        start=cut.end()
    append(len(text))
    # Merge adjoining short spans in a long prose request. Never merge
    # across a skipped quotation, code sample or non-prose paragraph.
    while len(lines)>MAX_SPANS:
        options=[(b-a,i) for i,((a,end),(start,b)) in enumerate(zip(lines,lines[1:]))
                 if b-a<=1550 and not WORD.search(text[end:start])]
        if not options:
            return []
        _,i=min(options)
        lines[i:i+2]=[(lines[i][0],lines[i+1][1])]
    return lines if len(lines)>=2 else []


def units(v):
    spans=fragments(v.request)
    for i,(a,b) in enumerate(spans):
        row={'focus':v.request[a:b]}
        if i and b-a<180:
            before,end=spans[i-1]
            row['orientation']=v.request[max(before,end-200):end]
        bound=sha(compact([v.ref,v.digest,a,b,row]))
        yield v,row,bound,a,b


def cases(ed):
    # Interleave unrelated records. Two parts of one message must not
    # encourage either tag duplication or completion of a previous thought.
    rows=[case for k,v in sorted(ed.items.items()) if v.input_kind=='text'
          for case in units(v)]
    yield from sorted(rows,key=lambda r:r[2])


def batches(rows):
    pending=[]
    total=0
    refs=set()
    for r in rows:
        n=len(compact(r[1]))+24
        if pending and (len(pending)>=WIDTH or total+n>LIMIT or r[0].ref in refs):
            yield pending
            pending=[]
            refs=set()
            total=0
        pending.append(r)
        refs.add(r[0].ref)
        total+=n
    if pending:
        yield pending
