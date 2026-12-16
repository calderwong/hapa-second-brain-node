"""Local activity rubric. Human inputs, personal reports and replies stay distinct.

Each match links a *particular* act to nearby subject terms in one clause.
Offsets refer to the selected original user input after authored_text, or to the
verified visible reply. No label is a score, proficiency or completion receipt.
"""
import json
from pathlib import Path
import re

TOPICS = json.loads(Path(__file__).with_name("skill_topics.json").read_text())
ACTIONS = ('research', 'build', 'review', 'decide', 'design', 'debug', 'plan',
           'sync', 'map', 'generate', 'explain', 'apply')
MODES = ('asked', 'demonstrated', 'reported', 'assistant')
REASONS = {
    'sources': 'Find sources or investigate a question',
    'inquiry': 'Ask for facts, explanation or method',
    'compare': 'Examine alternatives or compare evidence',
    'diagnose': 'Investigate causes or explain a failure',
    'synthesis': 'Draw a conclusion from stated evidence',
    'construct': 'Create a working artifact',
    'change': 'Change or connect an existing artifact',
    'deliver': 'Package or deliver a change',
    'correct': 'Identify a mismatch or give a correction',
    'observe': 'Describe an observed result',
    'choose': 'Make a specific choice',
    'reason': 'Give a reason for a choice',
    'criterion': 'State a concrete requirement or boundary',
    'model': 'Specify how parts interact',
    'inspect': 'Inspect or test work',
    'fix': 'Diagnose or fix a problem',
    'design': 'Design a structure or interaction',
    'plan': 'Set priorities or outline work',
    'update': 'Import, update or reconcile records',
    'relate': 'Connect or organize information',
    'author': 'Compose, illustrate or produce media',
    'explain': 'Describe, teach or summarize',
    'operate': 'Operate a tool or apply a technique',
    'evaluate': 'Seek a recommendation or decision',
    'reviewed': 'Reviewed by the owner',
}
TOKEN = re.compile(r"[^\W_]+(?:'[a-z]+)?", re.I)
TRIE = {}
for topic_id, topic in TOPICS.items():
    for phrase in topic['terms']:
        node = TRIE
        for part in TOKEN.findall(phrase):
            node = node.setdefault(part, {})
        node.setdefault('', set()).add(topic_id)


def anchors(text):
    """A phrase needs complete tokens. 'personal' and 'familiar' are not Avatars."""
    tokens = list(TOKEN.finditer(text))
    for i, first in enumerate(tokens):
        node = TRIE
        for j in range(i, min(i+9, len(tokens))):
            word = tokens[j][0]
            if j > i and not re.fullmatch(r'[\s/_-]+', text[tokens[j-1].end():tokens[j].start()]):
                break
            node = node.get(word) or (node.get(word[:-2]) if word.endswith("'s") else None)
            if not node:
                break
            for topic in sorted(node.get('', ())):
                # 'sounds good', 'build a relationship' and 'make sense'
                # otherwise produce plausible looking but unrelated evidence.
                if topic == 'audio' and word in ('sound', 'sounds') and re.match(
                        r'\s+(?:great|good|like|right|fine|amazing|interesting|perfect|cool)\b',
                        text[tokens[j].end():]):
                    continue
                yield (topic, first.start(), tokens[j].end())


def _rx(s):
    return re.compile(r"\b(?:" + s + r")\b")


# Statement and next-action boundaries are different. Keep the latter's role
# when a direction continues, but never copy a first-person act between turns.
BOUNDARY = re.compile(
    r"[.!?]+(?=\s|$)|[;\n]+|(?<!\s)\s+(?:but|whereas|instead of|rather than)\s+|"
    r"(?<!\s),?\s+(?:and\s+(?:then\s+)?|then\s+|also\s+)(?=(?:i (?:have|would|did|saw|found)|"
    r"can you|please|research|find|compare|investigate|review|validate|test|check|look|"
    r"build|implement|write|add|make|integrate|create|redesign|design|use|fix|"
    r"update|edit|change|run|import|ship|publish|explain|summarize|generate|evaluate|deploy)\b)"
)
# Remove ordinary quotation/copy channels without shifting evidence coordinates.
EXCLUDE = re.compile(
    r"(?ms)^ {0,3}(?:```|~~~)[^\n]*\n.*?(?:^ {0,3}(?:```|~~~)[^\n]*|\Z)|"
    r"(?m:^[ \t]*(?:>[^\n]*|(?:user|assistant|system|developer|tool|chatgpt|agent)\s*:[^\n]*|"
    r"(?:traceback \(most recent call last\)|file \x22.*?, line |at \w+\.\w+\().*?$))|"
    r"(?i:<(?:quoted_text|untrusted_text|attachment|context|transcript|system|developer|tool|"
    r"codex_delegation|agent_message|environment_context)\b[^>]*>.*?(?:</[^>]+>|\Z))|"
    r"(?:https?|file)://[^\s]+|`[^`\n]+`|“[^”\n]+”|\"[^\"\n]+\"|"
    r"(?:^|\s)(?:/Users/|/home/|/private/|[A-Za-z]:\\)[^\s]+"
)
PASTE = re.compile(
    r"(?im)^[ \t]*(?:pasted (?:text|code)|copied (?:text|code)|"
    r"(?:source|reference|original|quoted|sample|example) (?:document|text|email|transcript|code)|"
    r"here(?: is|'s) (?:the |a |an )?(?:source text|transcript|log|quote|article|example|prompt)|"
    r"(?:begin|start) (?:quote|transcript|document)|transcript|log output|error log)\s*:?\s*$")
RETURN = re.compile(r"(?im)^[ \t]*(?:#+[ \t]*)?(?:my (?:request|question|comments?|instructions?)|"
                    r"end (?:quote|transcript|document)|what i want)\s*[:\-]")
SPACE = str.maketrans({'’': "'", '‘': "'", '–': '-', '—': '-', '\r': '\n'})


def clean(text):
    """Lowercase Latin letters without changing offsets. Blank source blocks in place."""
    text = text.translate(SPACE)
    def blank(hit):
        return re.sub(r'[^\n]', ' ', hit[0])
    body = EXCLUDE.sub(blank, text)
    regions = list(PASTE.finditer(body))
    for found in reversed(regions):
        end = RETURN.search(body, found.end())
        stop = end.start() if end else len(body)
        body = body[:found.start()] + ' ' * (stop-found.start()) + body[stop:]
    return body.translate(str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'))


def clauses(text):
    """Never bridge a quote, inactive instruction or different requested result."""
    prev = 0
    continued = False
    for cut in BOUNDARY.finditer(text):
        if cut.start() > prev:
            yield prev, text[prev:cut.start()], continued
        continued = bool(re.search(r'\b(?:and|then|also)\b', cut[0]))
        prev = cut.end()
    if prev < len(text):
        yield prev, text[prev:], continued


PREFIX = re.compile(
    r"^(?:(?:ok(?:ay)?|yeah|sure|yes|hey|now|so|well|next|great|cool|alright|also|then|thanks|"
    r"please|first|actually|just|go ahead and|on second thought|for now)\b[\s,.:!?-]*){0,8}")
REQUEST = re.compile(
    r"\b(?:(?:(?:can|could|would|will|won't) (?:you|we)|please|let's|let us|lets|"
    r"i(?: would|'d)? (?:like|want|need|expect) (?:you |us |it )?to|i want (?:a|an|the)|"
    r"i'm asking you to|help me|i need (?:a|an|the)|have (?:the )?(?:agent|agents|them) |"
    r"i would like (?:a|an|the)|i'd like (?:a|an|the))\b)")
NEG = re.compile(r"\b(?:no|never|do not|don't|dont|can't|cannot|won't|shouldn't|not|without|"
                 r"avoid|skip|stop|hold off(?: on)?|refrain from|instead of|rather than|"
                 r"didn't|did not|haven't|have not|not yet|no need to|forget about)\b"
                 r"(?!\s+(?:only|just)\b)(?:\s+[\w'-]+){0,5}\s*$")
QUESTION = re.compile(
    r"^(?:(?:please |can you |could you |would you )?(?:tell me |show me |explain |"
    r"help me understand )?(?:what|whats|what's|how|how's|why|who|who's|whose|"
    r"which|where|when|where's|when's)\b|(?:i (?:want|need|would like) to know|"
    r"i(?:'m| am) (?:curious|wondering)|i don't understand|i want to (?:see|understand)|i'm trying to understand|"
    r"help me understand|do you know|tell me about|teach me|explain|walk me through|"
    r"give me (?:an? )?(?:overview|explanation|background|breakdown) (?:of|on)|"
    r"does (?:the|a|an|this|that|it|any)|is there|are there|is it possible|is it true|"
    r"can (?:a|an|the|this|that|it)|could (?:a|an|the|this|that|it))\b)")
STATUS = re.compile(
    r"^(?:what(?: is|'s| are)? (?:your |our |the )?(?:status|progress|update|next|remaining|left|eta)|"
    r"(?:where|how) (?:are we|are you|is it) (?:at|now|on|doing|going)|how(?:'s| is) (?:it|that) going|"
    r"what (?:did|have) you (?:do|done|change|finish)|when (?:are|will|can) you|why (?:did|are) you|"
    r"what do you think(?:\s*$| (?:of|about|so far|we should))|what should (?:i|we) do next)\b")
MECHANISM = _rx(r"how (?:does|do|could|can|would|did|is|are)|what (?:is|are|does|do|would|can)|"
                r"why (?:does|is|are|do|was|can't|won't|did)|whether|which of|what's the difference")
CAUSE = _rx(r"why (?:doesn't|isn't|aren't|does|is|won't|did|can't|are)|root cause|what went wrong|"
            r"what(?:'s| is) (?:causing|wrong)|what happened to|find (?:the )?(?:cause|problem)|"
            r"diagnose|determine (?:the )?cause|figure out (?:what|why|where)")
BREAKAGE = _rx(r"issue|bug|crash(?:ed|es|ing)?|fail(?:s|ed|ing|ure)?|error|broken|"
               r"not (?:work\w*|load\w*|show\w*|run\w*)|missing|wrong|isn't|doesn't|won't|stuck")
# A strong research request explicitly seeks information. A comparator needs
# a contrast, not simply a mention of an option or the name of a search tool.
DISCOVERY = _rx(
    r"research(?:ed|ing)?(?!\s+(?:tab|button|node|tool|assistant|team|department|category|field|"
    r"labels?|count|page|section|mode|workflow|database|panel|feature|function|view|card|skill|group|"
    r"column|filter|engine|project|index|app|output|results?|toggle|interface))|"
    r"investigat(?:e|ing|ed)|find out|look(?:ed|ing)? (?:up|into|through|for)|"
    r"search(?:ed|ing)? (?:for|the|through|online|across|github|web|within|in|our|my)|"
    r"(?:web|online|literature) search|survey (?:the|our|my|available|existing)|"
    r"(?:dig|dive) (?:deeper )?into|explore (?:the )?(?:options|alternatives|possibilities|ways|existing)|"
    r"(?:read|review|inspect|consult|gather|collect|cite|locate|find|check|study|analyze|analyse|"
    r"go through|pull|scan|look at|synthesize|summarize|search)\b[^.!?\n]{0,70}\b"
    r"(?:sources?|studies|articles?|papers?|data|documentation|docs|examples?|references?|"
    r"transcripts?|conversations?|history|second brain|records?|alternatives?|available|"
    r"publications?|books?|readme|repositories|existing work|options|evidence|information|"
    r"material|videos?|web|internet|github|answers?|origins?|context|turns|literature)|"
    r"(?:identify|find|figure out|determine|understand|analy[sz]e|check|learn|ascertain) "
    r"(?:the best|the top|what|which|whether|how|where|who|why|if|when|more about|about)|"
    r"give me (?:some |a list of |the )?(?:sources|examples|references|information|background)|"
    r"(?:do|run|conduct|perform) (?:some |a |more |deep )?(?:research|analysis|a survey)|"
    r"fact[- ]check|cross[- ]reference|source check|verify the (?:claim|sources?|accuracy|facts)|"
    r"read up on|learn more about|trace (?:the )?(?:origins?|history|source)")
COMPARE = _rx(r"compar(?:e|ing|ed|ison)|contrast|trade[- ]?offs?|pros and cons|"
              r"differences? between|better than|vs\.?|how .{1,40} differs?|which .{1,30} better|"
              r"advantages (?:of|and)|evaluate (?:the )?(?:options|alternatives)|weigh (?:the )?options")
MAKE = _rx(r"build(?:ing)?|built|implement(?:ed|ing)?|creat(?:e|ed|ing)|scaffold(?:ed|ing)?|"
           r"develop(?:ed|ing)?|cod(?:e|ed|ing)|construct(?:ed|ing)?|assemble[d]?|"
           r"write|writing|wrote|written|prototyp(?:e|ed|ing)|make|making|made|"
           r"put together|set(?:ting)? up|programmed|spin up|stand up|rebuild|rebuilt|"
           r"turn (?:this|it|that) into")
CHANGE = _rx(r"add(?:ed|ing)?|extend(?:ed|ing)?|chang(?:e|ed|ing)|"
             r"wire(?:d)? (?:up|in|it|the|this)|connect(?:ed|ing)?|integrat(?:e|ing|ed)|"
             r"modif(?:y|ied|ying)|refactor(?:ed|ing)?|rew(?:rite|rote|riting|ritten)|"
             r"rework(?:ed|ing)?|revamp(?:ed|ing)?|improv(?:e|ing|ed)|patch(?:ed|ing)?|"
             r"remov(?:e|ing|ed)|replac(?:e|ed|ing)|edit(?:ed|ing)?|revis(?:e|ed|ing)|"
             r"conver(?:t|ted|ting)|combin(?:e|ed|ing)|merge[d]?|optimi[sz](?:e|ed|ing)|"
             r"enabl(?:e|ed|ing)|disable[d]?|incorporat(?:e|ed|ing)|customi[sz](?:e|ed|ing)")
SHIP = _rx(r"publish(?:ed|ing)?|deploy(?:ed|ing)?|shipp?ed|ship|releas(?:e|ed|ing)|"
           r"packag(?:e|ed|ing)|push(?:ed|ing)? (?:it|this|the|to|changes|my)|"
           r"commit(?:ted|ting)? (?:it|this|the|to|changes|my)")
OTHER = {
    'review': ('inspect', _rx(r"review(?:ed|ing)?|re-?check(?:ed)?|check(?:ed|ing)?|"
                             r"verify|verified|verifying|validat(?:e|ed|ing)|audit(?:ed|ing)?|"
                             r"inspect(?:ed|ing)?|critique[d]?|test(?:ed|ing)?|assess(?:ed|ing)?|"
                             r"evaluat(?:e|ed|ing)|examin(?:e|ed|ing)|measure[d]?|benchmark(?:ed)?|"
                             r"give (?:me )?(?:your )?(?:feedback|thoughts)|what do you think")),
    'debug': ('fix', _rx(r"fix(?:ed|ing)?|debug(?:ged|ging)?|repair(?:ed|ing)?|diagnos(?:e|ed|ing)|"
                        r"troubleshoot(?:ing)?|traced?|resolv(?:e|ed|ing) (?:it|the|this|that|a|an)|get .{1,45} working")),
    'design': ('design', _rx(r"(?:re)?design(?:ed|ing)?|architect(?:ed|ing)?|sketch(?:ed|ing)?|"
                            r"mock up|propose (?:an? |the )?(?:architecture|model|interface|design)|"
                            r"think through|lay out|iterate on|envision")),
    'plan': ('plan', _rx(r"plan(?:ned|ning)?|prioriti[sz](?:e|ing|ed)|map out|roadmap|"
                        r"schedul(?:e|ed|ing)|outline[d]?|break (?:it|this|that|the work) down|"
                        r"next steps|development order|task (?:it|this|these|out)|set a goal")),
    'sync': ('update', _rx(r"sync(?:ed|ing|hroni[sz](?:e|ed|ing))?|refresh(?:ed|ing)?|"
                          r"updat(?:e|ed|ing)|import(?:ed|ing)?|ingest(?:ed|ing)?|enrich(?:ed|ing)?|"
                          r"backfill(?:ed|ing)?|migrat(?:e|ed|ing)|reconcil(?:e|ed|ing)|"
                          r"re-?index(?:ed|ing)?|bring .{1,30} up to date|mirroring|mirrored|mirror")),
    'map': ('relate', _rx(r"map(?:ped|ping)?|group(?:ed|ing)?|classif(?:y|ied|ying)|"
                         r"organi[sz](?:e|ed|ing)|categori[sz](?:e|ed|ing)|tag(?:ged|ging)?|"
                         r"sort(?:ed|ing)?|link(?:ed|ing)?|crosswalk|associate[d]?|correlate[d]?")),
    'generate': ('author', _rx(r"generat(?:e|ing|ed)|compos(?:e|ed|ing)|draw|drew|drawn|"
                               r"render(?:ed|ing)?|illustrat(?:e|ed|ing)|animat(?:e|ed|ing)|"
                               r"record(?:ed|ing)? a (?:video|clip|song)|film(?:ed|ing)? (?:the|a)|"
                               r"draft(?:ed|ing)?|writ(?:e|ing) (?:an? |the )?(?:book|story|song|poem|script|chapter)")),
    'explain': ('explain', _rx(r"explain(?:ed|ing)?|summari[sz](?:e|ed|ing)|describe[d]?|"
                               r"teach|taught|define[d]?|walk (?:me |us )?through|break down|"
                               r"clarif(?:y|ied)|elaborate|document(?:ed|ing)?|demonstrate[d]?")),
    'decide': ('evaluate', _rx(r"decid(?:e|ed|ing)|choose|chose|pick(?:ed)?|recommend(?:ed)?|"
                               r"should (?:i|we)|evaluat(?:e|ed) the options|prioriti[sz]e|"
                               r"which (?:one|option|would|is better)|select(?:ed)?")),
    'apply': ('operate', _rx(r"run|ran|start(?:ed|ing)?|restart(?:ed|ing)?|install(?:ed|ing)?|"
                             r"open(?:ed|ing)?|operat(?:e|ed|ing)|execut(?:e|ed|ing)|try|tried|"
                             r"apply|applied|us(?:e|ed|ing)|load(?:ed|ing)?|launch(?:ed|ing)?|"
                             r"play(?:ed|ing)?|send|sent|save[d]?|export(?:ed|ing)?|download(?:ed|ing)?"))
}

DISCARD = _rx(r"todo|example prompt|sample prompt|hypothetical|pretend|imagine (?:that )?i|"
              r"i would have|i might have|if i had|quote from|as an ai|as a language model")
COMPLETED = _rx(
    r"(?:i(?:'ve| have| had| already| just| actually| previously)?|my team and i)\s+"
    r"(?:(?:personally|just|also|already|successfully|recently|finally|now|actually|"
    r"manually|previously|been)\s+){0,3}(?P<past>researched|investigated|found|looked (?:at|up|"
    r"into|for|through)|read|searched|studied|analy[sz]ed|checked|tested|verified|"
    r"compared|audited|critiqued|identified|reviewed|evaluated|assessed|"
    r"built|implemented|created|wrote|written|constructed|developed|coded|made|set up|"
    r"designed|specified|sketched|added|changed|updated|integrated|removed|replaced|"
    r"modified|fixed|debugged|diagnosed|resolved|validated|confirmed|measured|"
    r"chose|decided|prioritized|planned|picked|selected|generated|illustrated|drew|"
    r"rendered|animated|composed|recorded|produced|imported|synced|ingested|"
    r"organized|linked|mapped|classified|explained|summarized|documented|"
    r"ran|used|installed|started|opened|played|applied|shipped|deployed|published|"
    r"committed|pushed|merged|uploaded|downloaded)")
PAST = {
    'research': 'researched investigated looked read searched studied analyzed analysed',
    'review': 'checked tested verified compared audited critiqued identified reviewed evaluated assessed validated confirmed measured found',
    'build': 'built implemented created wrote written constructed developed coded made set added changed integrated removed replaced modified shipped deployed published committed pushed merged',
    'design': 'designed specified sketched',
    'debug': 'fixed debugged diagnosed resolved',
    'decide': 'chose decided picked selected',
    'plan': 'prioritized planned',
    'generate': 'generated illustrated drew rendered animated composed recorded produced',
    'sync': 'updated imported synced ingested uploaded',
    'map': 'organized linked mapped classified',
    'explain': 'explained summarized documented',
    'apply': 'ran used installed started opened played applied downloaded'
}
PAST = {word: action for action, terms in PAST.items() for word in terms.split()}
PRODUCT = _rx(r"app(?:lication)?s?|function|code|module|scripts?|program|tool|api|cli|ui|"
              r"component|web ?site|server|pipeline|workflows?|platform|games?|system|"
              r"feature|prototype|integration|version|engine|dashboard|page|editor|file|"
              r"artifact|project|model|software|node|reader|service|interface|implementation|"
              r"miner|visuali[sz]ation|map|repo|repository|branch|document|guide|diagram|"
              r"button|view|card|chart|form|section|directory|layout|navigation|link|"
              r"it|this|that|one|them|these")
ARTEFACT_EXCLUSIONS = re.compile(
    r"\s+(?:(?:me|us) )?(?:(?:it )?(?:a|an|the|my|your|our|some|any|this|that|these) )?"
    r"(?:more sense|sure|certain|sense|clear|easier|harder|up|assumptions?|mistakes?|"
    r"decisions?|selections?|recommendations?|progress|money|time|room|friends?|"
    r"relationships?|trust|consensus|knowledge|confidence|arguments?|difference|"
    r"choices?|use of|the case|believe|an? analogy|plan|plans|roadmap|strategy|"
    r"list|summary|summaries|comparison|report on|table of|search|research|"
    r"song|poem|story|image|scene|video|movie|animation|portrait|picture|illustration|"
    r"headway|available to|possible to|feel|look|appear|fun of|it work|better sense)\b")
NOT_PAST = re.compile(r"\b(?:when|whether|if|until|before|once|after|think|thought|have|has|did|"
                      r"can|should|said|says|means|pretend|example|imagine)\s*$")
ACTION_PREFIX = re.compile(
    r"(?:\b(?:and|to|then|or|also|now|please|actually|just|first|even|instead|and then|"
    r"you|us|me|let's|lets|go|help|can we|we should|we could|we need|you should|"
    r"need you|start by|would like|like you|how about|a pass to|try|do some|"
    r"some|start|begin|continue|further|specifically|helping|by|go ahead and|run a|"
    r"do a|take a|from there|deep|thoroughly|thorough|quick|re-?evaluate|"
    r"independently|manually|really|fully|deeply|actively|carefully|directly|"
    r"only|even|immediately|automatically|finally|additionally|go through and)\b"
    r"|[,:\-])\s*$")
NOUN = re.compile(r"\b(?:the|a|an|our|your|previous|current|latest|last|earlier|"
                  r"new|next|clean|successful|offline|local|recent|recently|software|"
                  r"first|my|their|own|its|his|her|that|this|those|which|what|"
                  r"another|full|project|game|mobile|public|private|working|original)\s+$")
LEAD = re.compile(r"^(?:can|could|should|will|would|do|did|have|has|are|is)\s+"
                  r"(?:you|we|i|the|this|he|she|it|there)\b")
COMPLETED_QUERY = re.compile(r"^(?:did you|have you|are you|were you|can i|how (?:do|can|to|did) |"
                             r"what (?:do|did|can) |should (?:i|we)|when |why |if |do you|"
                             r"is it|what's|what is|where |which )")
DESIGN = _rx(r"(?:should|must|needs? to|has to|shall|can only|may only|is responsible for|"
             r"owns?|requires?|depends on|can be used (?:as|for|to)|shouldn't|"
             r"cannot|must not|is supposed to|is meant to|is intended to|"
             r"should be able to|will be used to)")
MECHANIC = _rx(r"if|when|until|unless|only|each|every|always|never|because|"
               r"so (?:we|it|the|they|that|i|you|users)|in order to|before|"
               r"after|between|via|through|based on|depending on|without|"
               r"per|both|instead of|separate|distinct|at (?:least|most)|"
               r"no more than|as long as|independently|across|into|from")
JUDGMENT = _rx(r"(?:i (?:choose|chose|decided|prefer|approve|reject|agree with|disagree with|"
               r"recommend|would prefer|don't want|want to keep|want to use)|i'd (?:prefer|rather)|"
               r"my (?:choice|preference|decision|recommendation) is|"
               r"let's (?:go with|stick with|use|choose|keep|pick)|"
               r"we(?:'ll| will) (?:use|keep|go with)|i think we should)")
RATIONALE = _rx(r"because|as a result|which means|the reason (?:is|why)|the difference is|thus|"
                r"therefore|compared (?:to|with)|so that|otherwise|rather than|which (?:lets|allows|creates|causes)|"
                r"faster than|slower than|more .{1,25} than|less .{1,25} than|"
                r"the advantage (?:is|of)|the problem (?:is|with)|instead of|this (?:means|explains)")
OBSERVATION = _rx(r"i (?:can see|noticed|see|found that|observed|counted|still see|get an error|"
                  r"got an error|tested .{1,40} and|tried .{1,60} and)|"
                  r"still (?:doesn't|does not|isn't|shows|won't|can't|missing|seems)|"
                  r"(?:is|are|looks|appears|keeps?|gets?|got) (?:stuck|broken|missing|cut off|"
                  r"overlapping|repeating|crashing|clipped|incorrect|wrong|failing|blank)|"
                  r"doesn't (?:work|show|open|match|look|appear|seem|change|load|move)|"
                  r"(?:is|are) (?:way |far )?too (?:small|large|big|fast|slow|low|high|hard|abstract)|"
                  r"(?:does|did|has|have|is|are) not (?:working|work|show|match|changed?|different|visible|correct)|"
                  r"(?:only|shows?|returned|instead of|measured|actual(?:ly)?) (?:about )?\d+")
CORRECT = _rx(r"you (?:missed|forgot|left out|overlooked|didn't|did not|misunderstood|"
              r"assumed|removed|keep|kept)|i meant|what i meant|that's (?:wrong|not)|"
              r"that is (?:incorrect|not what|wrong)|should (?:have been|be .{1,38} instead)|"
              r"this (?:is not|isn't) (?:right|what|correct)|i asked for|"
              r"(?:still|actually) (?:isn't|doesn't|hasn't)|contradicts")
CREATIVE = _rx(r"(?:an? |the |another |new |some )?(?:songs?|images?|lyrics|portraits?|"
               r"pictures?|illustrations?|stories|poems?|videos?|animations?|music|artwork|"
               r"story|fiction|books?|screenplay|art|storyboard|novel|scenes?|chapters?)")
NOT_VERB = re.compile(r"\s+(?:system|history|workflow|mode|node|button|tools?|engine|infrastructure|"
                      r"quality|tasks?|times?|pipeline|version|result|options?|status|"
                      r"labels?|tabs?|pages?|preferences|order|queue|reports?|logs?|config|settings|"
                      r"state|environment|step|server|failure|command|name|instructions|"
                      r"process|feature|requirements|menu|methods?|tooling|data|plan|"
                      r"management|type|tokens?|pattern|interface|schedule|date)\b")


def negated(text, pos):
    # A scope-breaking comma or a fresh affirmative instruction resets polarity.
    left = re.split(r"[\n,;]|\b(?:except|then|please|instead)\b", text[max(0, pos-65):pos])[-1]
    return bool(NEG.search(left))


def request_act(line, m, inherited=False):
    left, right, verb = line[:m.start()], line[m.end():], m[0]
    if negated(line, m.start()) or not right.strip() and not left.strip():
        return False
    if COMPLETED_QUERY.match(line) and not REQUEST.search(left):
        return False
    if re.search(r"\b(?:i|we|you|they|she|he|it)(?:'ve| have| had| has| already| just| previously)? $", left) and not REQUEST.search(left):
        return False
    if NOUN.search(left) and not re.search(r"(?:do|run|give me|conduct|take|need|like|want|perform) (?:a|the|an|some|a quick|a full|a deep)\s+$", left):
        return False
    if not (not left.strip() or ACTION_PREFIX.search(left) or
            (inherited and len(left.split()) < 2) or
            (REQUEST.search(left) and len(left.split()) <= 8 and not NOUN.search(left))):
        return False
    if not left.strip() and re.match(r"\s+(?:is|was|are|were|can|should|has|had|will|of|for)\b", right):
        return False
    if verb in ('make', 'made', 'making', 'create', 'build', 'write', 'put together', 'develop'):
        if ARTEFACT_EXCLUSIONS.match(right):
            return False
    if verb in ('use', 'change', 'test', 'apply', 'query', 'search', 'server', 'script',
                'run', 'build', 'ship', 'release', 'package', 'code', 'plan', 'link',
                'map', 'review', 'design', 'update', 'check', 'open', 'start', 'play', 'test'):
        if NOT_VERB.match(right):
            return False
    if verb in ('add', 'make', 'write', 'update', 'build', 'create', 'check', 'run', 'use',
                'test', 'generate', 'plan', 'code', 'map', 'ship', 'change', 'record') and not right.strip():
        return bool(REQUEST.search(left) and len(left.split()) < 6)
    if re.match(r"\s+(?:a |an |the )?(?:way to|idea of|use of)\b", right):
        return False
    if verb in ('build', 'implement', 'make', 'create', 'use', 'design', 'write', 'generate', 'change') and re.search(
            r"\b(?:how|whether|if|would|could|way|methods?|ways?|learn|explain|want to know|trying)\b[^,;]{0,40}\bto\s+$", left):
        return False
    return True

def _classify(line, inherited, speaker):
    """Return intentional acts with their own reason, speaker and text anchors."""
    n = len(TOKEN.findall(line))
    if n < 2 or n > 180 or DISCARD.search(line):
        return
    # Each exact statement is evidence of a report. It cannot imply completion.
    report = False
    for m in COMPLETED.finditer(line):
        if NOT_PAST.search(line[:m.start()]) or negated(line, m.start()) or COMPLETED_QUERY.match(line):
            continue
        v = m['past'].split()[0]
        action = PAST[v]
        if action == 'build' and ARTEFACT_EXCLUSIONS.match(line[m.end():]):
            if CREATIVE.match(line[m.end():].strip()):
                action = 'generate'
            else:
                continue
        if v == 'found' and not re.search(r"\s+(?:that|the|an?|evidence|sources?)\b", line[m.end():]):
            continue
        report = True
        reason = ('construct' if action == 'build' else 'sources' if action == 'research'
                  else OTHER[action][0])
        mode = 'assistant' if speaker == 'assistant' else 'reported'
        yield action, mode, reason, m.start(), m.end()
        if v == 'compared':
            yield 'research', mode, 'compare', m.start(), m.end()
    if speaker == 'assistant':
        return
    request = REQUEST.search(line)
    info = QUESTION.match(line)
    status = STATUS.match(line)
    question = LEAD.match(line) or info
    if info and n >= 3 and not status and not negated(line, info.start()):
        yield 'research', 'asked', 'inquiry', info.start(), info.end()
    for rx, reason in [(DISCOVERY, 'sources'), (COMPARE, 'compare'), (CAUSE, 'diagnose')]:
        for m in rx.finditer(line):
            before, after = line[:m.start()], line[m.end():]
            if negated(line, m.start()):
                continue
            if reason == 'diagnose' and not (BREAKAGE.search(line) or 'cause' in m[0]):
                continue
            # Motivation to find alternatives does not mean a comparison was done.
            if m[0] in ('vs', 'comparison', 'tradeoff', 'tradeoffs', 'better than') and not (
                    question or request or re.search(r"(?:give me|pros and cons|how about)", line)):
                continue
            if m[0] in ('compared', 'comparing', 'researched', 'investigated', 'looked into', 'looked up'):
                continue
            if not report and (request_act(line, m, inherited) or
                    (reason != 'sources' and question) or
                    (reason == 'sources' and re.search(r"(?:do|some|deep|more|additional|to|thorough|extensive|of)\s+$", before)
                     and request and request.start() < m.start())):
                if reason == 'sources' and m[0] == 'research' and (
                        re.search(r"(?:on|of|about) (?:my|the|your|our|our past|our recent) $", before) or
                        re.match(r"\s+(?:is|has|was|should|and development|and build|only)\b", after)):
                    continue
                yield 'research', 'asked', reason, m.start(), m.end()
                break

    # Keep a mention of a proposed implementation out of a question about it.
    for action, (reason, rx) in [('build', ('construct', MAKE)), ('build', ('change', CHANGE)),
                                ('build', ('deliver', SHIP)), *OTHER.items()]:
        for m in rx.finditer(line):
            if not request_act(line, m, inherited):
                continue
            if m[0] in ('made','wrote','written','built','committed','implemented','created',
                        'changed','deployed','updated','published','used','added','found',
                        'generated','designed','tested','installed','asked','ran','selected'):
                continue
            left = line[:m.start()]
            if action == 'build':
                if info and not (request and request.start() < m.start()):
                    continue
                if re.search(r"\b(?:if|after|before|when|whether|learn to|how to|steps to|"
                             r"trying to|able to|decide to|need to know|plans? to|easier to|"
                             r"can i|i want to|i'd like to|i need to)\b[^,]{0,35}$", left):
                    continue
                if m[0].endswith('ing') and not re.search(r"(?:by|continue|start|keep|stop|help|with)\s+$", left):
                    continue
                if m[0] in ('make', 'making', 'create', 'write', 'build') and CREATIVE.match(
                        line[m.end():].strip()) and not PRODUCT.search(line[m.end():]):
                    continue
                if re.search(r"(?:\buse|\bhow|\bplan|\breview|\bproposal|\bresearch|\bexplain)\s+(?:\w+\s+){0,6}to $", left) and 'use ' not in left:
                    continue
            yield action, 'asked', reason, m.start(), m.end()
            break
    creative = MAKE.search(line)
    if creative and request_act_creative(line, creative):
        yield 'generate', 'asked', 'author', creative.start(), creative.end()

    # A demonstration requires content in the input. An assignment to assess
    # a tradeoff is different from spelling out the tradeoff.
    if (question or n < 4 or (request and request.start() < 5) or
            re.match(r"^(?:review|build|compare|research|create|test|explain|find|make|use|write|"
                     r"give me|generate|check|summarize|look (?:for|up|into)|search|tell me|"
                     r"if (?:i|you) (?:were|could)|would you|please)\b", line)):
        return
    obs, fix = OBSERVATION.search(line), CORRECT.search(line)
    choice, why = JUDGMENT.search(line), RATIONALE.search(line)
    boundary, criterion = DESIGN.search(line), MECHANIC.search(line)
    if (obs or fix) and not re.search(r"\b(?:check|verify|tell me|find out|figure out|see) (?:if|whether|why)\b", line):
        m = fix or obs
        yield 'review', 'demonstrated', 'correct' if fix else 'observe', m.start(), m.end()
        if BREAKAGE.search(line) and (why or re.search(r"\b(?:whenever|when i|after|every time|only if|as soon as)\b", line)):
            yield 'debug', 'demonstrated', 'diagnose', m.start(), m.end()
    if choice and not negated(line, choice.start()) and len(line[choice.end():].split()) >= 2:
        yield 'decide', 'demonstrated', 'reason' if why else 'choose', choice.start(), choice.end()
    if (boundary and (criterion or why or re.search(r"\b\d+\b", line)) and n >= 7 and
            not re.search(r"\b(?:ask|wonder|explain|let me know|think about|how (?:it|this)|"
                          r"if (?:we|you|i) should)\b", line[:boundary.start()])):
        yield 'design', 'demonstrated', 'criterion' if criterion else 'model', boundary.start(), boundary.end()
    if (why and n >= 9 and (obs or report or fix or
            re.search(r"\b(?:data|numbers|evidence|study|results?|tests?|chart|measurements?|"
                      r"source|record|comparison|difference|shows?|compared|percent)\b|\d+[% ]", line))
            and not re.search(r"\b(?:i want|would like|can you|please|should be able to)\b", line)):
        yield 'research', 'demonstrated', 'synthesis', why.start(), why.end()


def request_act_creative(line, match):
    return (not negated(line, match.start()) and not COMPLETED_QUERY.match(line)
            and match[0] in ('make', 'write', 'create')
            and (match.start() == 0 or REQUEST.search(line[:match.start()]))
            and CREATIVE.match(line[match.end():].strip()))


def analyze(body, speaker='human', projects=None):
    """Produce (action, mode, basis, start, end, topic IDs, project IDs) and no text.

    A direct anchor is local to a clause. No thread or model hint can add
    subjects. Keep unsupported assignments searchable only as text.
    """
    if speaker not in ('human', 'assistant'):
        raise ValueError('unexpected_speaker')
    text = clean(body)
    signals = {}
    for start, part, continued in clauses(text):
        leading = re.match(r"^[\s,*/\-•#():\d.]+", part)
        offset = leading.end() if leading else 0
        if not part[offset:].strip():
            continue
        if speaker == 'human':
            offset += PREFIX.match(part[offset:]).end()
        line = part[offset:].strip()
        if not line or (speaker == 'assistant' and 'i ' not in line and "i've " not in line):
            continue
        events = list(_classify(line, continued, speaker))
        if not events:
            continue
        if speaker == 'human' and re.match(r"^(?:if |maybe |possibly |suppose |unless |"
                                           r"whenever |after |before )", line):
            events = [e for e in events if e[1] == 'demonstrated']
        subjects = list(anchors(line))
        for action, mode, reason, a, b in events:
            # Link evidence in a local window only. The exposed text range
            # encloses the action and each supporting subject match.
            lower, upper = max(0, a-158), min(len(line), b+208)
            terms = sorted({k for k, i, j in subjects if i >= lower and j <= upper})
            names = sorted(projects.match(line[lower:upper])) if projects else []
            key = (action, mode, reason, tuple(terms), tuple(names))
            record = (action, mode, reason, start+offset+lower, start+offset+upper, terms, names)
            if key not in signals:
                signals[key] = record
    return list(signals.values())
