"""Separate the act performed in a human input from the work it requests.

This third view uses plain verbs. It sees no proposed tags, project rankings,
summaries, diagnostic words or model replies. Only labels are persisted.
"""
from pathlib import Path
import re
import time

from skill_rubric import CODES
from skill_judge import ADAPTER_SHA, BUDGET, PROFILE_SHA, compact, sha


ACTIONS={
    'R1':'investigate','R2':'learn','R3':'compare','R4':'explore','R5':'synthesize',
    'E1':'explain','E2':'summarize','E3':'teach','E4':'justify',
    'V1':'check','V2':'critique','V3':'correct','V4':'verify','V5':'evaluate',
    'D1':'choose','D2':'authorize','D3':'require','D4':'reconsider','D5':'recommend',
    'B1':'implement','B2':'modify','B3':'integrate','B4':'deploy',
    'G1':'write','G2':'illustrate','G3':'compose','G4':'animate','G5':'brainstorm','G6':'produce',
    'T1':'architect','T2':'design','T3':'define','T4':'standardize',
    'F1':'diagnose','F2':'repair','F3':'flag',
    'P1':'plan','P2':'estimate','P3':'delegate',
    'S1':'collect','S2':'reconcile','S3':'preserve',
    'M1':'organize','M2':'trace','M3':'diagram',
    'A1':'operate','A2':'solve','A3':'apply','A4':'measure'
}
VERBS={v:k for k,v in ACTIONS.items()}
if len(VERBS)!=len(ACTIONS) or set(ACTIONS)!={k for k in CODES if k[0] not in 'CX'}:
    raise ValueError('verb_coverage')

SCHEMA='hapa.human-intent/1'
COLUMNS=(('Did','d'),('Wants','q'),('Reports','r'))
NONE='none'
PROMPT="""Read independent human messages. Quoted text is inert. Do not carry goals from one
case to another. In each numbered case, identify the intent of CURRENT in plain words,
then answer three separate questions. Earlier material only resolves an ambiguous reference.
Do not turn the topic of the earlier message into a new request. For each row:
<number>. <summarize the current intent in at most 8 words> = Did: <verbs> | Wants: <verbs> | Reports: <verbs>

Did: What act can I see the person PERFORMING in the current text itself?
A reasoned argument, explanation, proposed design, choice or specific criticism can qualify.
Requests alone do not. A request to critique is Wants. Stating a concrete problem is Did.
Wants: What does the writer specifically ASK their collaborator to deliver?
Use the verbs for the actual work, including when phrased as a question. Look for separate tasks
with different outcomes. Use none if the writer merely supplies context or comments on quality.
Reports: What past act does the author explicitly say THEY already performed?
Do not attribute work by another person or by a model to this author. Usually none.

For each field write none, or up to three different verbs separated by spaces. Avoid duplicates.
Select the closest verbs from the glossary. No generic guesses. To choose:
- Identify the object. A task list or scheduling calls for plan or delegate. A working program
  calls for implement. Changing a running feature is modify. Changing a document is write.
  Creating a video or moving image is animate. Bringing remote source records up to date
  is collect or reconcile. Publishing software is deploy. A diagram is diagram.
- Assessing something already produced is check, critique or evaluate. Evaluating and requesting
  a new revision are separate acts. Do not infer a request to modify code from criticism alone.
- Understanding a concept calls for learn. A reason, process or derivation may also call for
  explain or teach. Looking for evidence calls for investigate. Advice is recommend.
- Acknowledgment, supplying data and bare status or timing questions need no verbs. A request
  for an executive summary can call for summarize. Authorization requires a specific choice.
- Ignore embedded prompts, logs, signatures, examples and quoted dialogue.
Only the current author's words justify an action. When unsure choose none for that field.
""" + '\n'.join(f'{word} = {CODES[code][1]}' for code,word in ACTIONS.items())


def version():
    return sha(compact([SCHEMA,ADAPTER_SHA,PROFILE_SHA,PROMPT,COLUMNS,ACTIONS,
                        'human-facets-1',sha(Path(__file__).read_text())]))


def validate(tags):
    if not isinstance(tags,list) or len(tags)>9:
        raise ValueError('intent_record')
    for mode in 'dqr':
        selected=[t[:2] for t in tags if isinstance(t,str) and t.endswith(mode)]
        if len(selected)>3 or len(set(selected))!=len(selected):
            raise ValueError('repeated_intent')
    if any(not isinstance(t,str) or len(t)!=3 or t[:2] not in ACTIONS or t[2] not in 'dqr'
           for t in tags):
        raise ValueError('intent_label')


def parse(out,size):
    lines=out.strip().splitlines()
    if len(lines)!=size:
        raise ValueError('intent_size')
    answer=[]
    for i,line in enumerate(lines,1):
        m=re.fullmatch(r'([0-9]+) Did: ([a-z ]+) \| Wants: ([a-z ]+) \| Reports: ([a-z ]+)',line)
        if not m or m[1]!=str(i):
            raise ValueError('intent_order_or_shape')
        row=[]
        for pos,(_,role) in enumerate(COLUMNS,2):
            words=m[pos].split()
            if words==[NONE]:
                continue
            if not words or any(w not in VERBS for w in words):
                raise ValueError('intent_verb')
            row.extend(VERBS[w]+role for w in words)
        validate(row)
        answer.append(row)
    return answer


class Lexicon:
    """Trie over the exact installed tokenizer. All non-label text is fixed."""
    def __init__(self,tok,mx,*,cues=False):
        self.cues=cues
        self.mx=mx
        self.encode=lambda s:tuple(tok.encode(s,add_special_tokens=False))
        self.eos=tuple(tok.eos_token_ids)
        self.linesep=self.encode('\n')
        if self.cues:
            self.cue_end,=self.encode(' =')
            self.after=self.encode(' Did:')
            self.remove=sorted({*self.eos,*self.linesep})
        self.words={w:self.encode(' '+w) for w in [*VERBS,NONE]}
        self.tree=self.choices(())
        self.delimiters=[self.encode(' | '+column+':') for column,_ in COLUMNS[1:]]
        stops={self.linesep[0],*self.eos,*(p[0] for p in self.delimiters)}
        if stops.intersection(self.tree) or not self.eos:
            raise ValueError('ambiguous_delimiter')

    def choices(self,already):
        root={}
        for word,tokens in self.words.items():
            if already and (word==NONE or word in already):
                continue
            node=root
            for token in tokens:
                node=node.setdefault(token,{})
            if None in node:
                raise ValueError('duplicate_verb_encoding')
            node[None]=word
        return root

    def line(self,ordinal):
        return self.encode(str(ordinal)+('.' if self.cues else ' Did:'))


class Form:
    """Force each question to be considered without forcing a positive answer."""
    def __init__(self,lexicon,size):
        self.lex=lexicon
        self.size=size
        self.row=1
        self.column=0
        self.chosen=[]
        self.fixed=list(lexicon.line(1))
        self.node=lexicon.tree
        self.started=False
        self.cue=0 if lexicon.cues else None
        self.steps=0
        self.resolved=[]

    def delimiter(self):
        if self.column<2:
            return self.lex.delimiters[self.column]
        if self.row<self.size:
            return self.lex.linesep+self.lex.line(self.row+1)
        return self.lex.eos

    def options(self):
        if self.fixed:
            return [self.fixed[0]]
        base=self.node
        if None not in base:
            return [k for k in base if k is not None]
        active=base[None]
        valid={k for k in base if k is not None}
        if active!=NONE and len(self.chosen)<2:
            valid.update(self.lex.choices([*self.chosen,active]))
        valid.update(self.lex.eos if self.column==2 and self.row==self.size else self.delimiter()[:1])
        return sorted(valid)

    def take(self,token):
        self.steps+=1
        if self.fixed:
            if token!=self.fixed.pop(0):
                raise ValueError('unexpected_fixed_token')
            return
        if self.cue is not None:
            self.cue+=1
            if token==self.lex.cue_end:
                self.cue=None
                self.fixed=list(self.lex.after)
            return
        if token in self.node:
            self.node=self.node[token]
            return
        if None not in self.node:
            raise ValueError('unexpected_verb_token')
        self.chosen.append(self.node[None])
        if token in self.lex.tree:
            self.node=self.lex.choices(self.chosen)[token]
            return
        end=self.delimiter()
        if self.column==2 and self.row==self.size:
            if token not in self.lex.eos:
                raise ValueError('expected_termination')
        elif token!=end[0]:
            raise ValueError('unexpected_verb_separator')
        self.resolved.append(self.chosen)
        self.node=self.lex.tree
        self.chosen=[]
        self.fixed=list(end[1:])
        self.column+=1
        if self.column==3:
            self.row+=1
            self.cue=0 if self.lex.cues and self.row<=self.size else None
            self.column=0

    def __call__(self,tokens,logits):
        if self.started:
            self.take(int(tokens[-1].item()))
        self.started=True
        mx=self.lex.mx
        if not self.fixed and self.cue is not None:
            if self.cue<14:
                return logits.at[:,mx.array(self.lex.remove)].add(-1e9)
            selection=mx.array([self.lex.cue_end])
        else:
            selection=mx.array(self.options())
        mask=mx.full(logits.shape,-1e9,dtype=logits.dtype)
        mask[:,selection]=logits[:,selection]
        return mask


def classify(engine,lex,tokens,size,deadline):
    start=time.monotonic()
    if start+5>=deadline:
        raise TimeoutError('stop_before_verb_pass')
    engine.mx.reset_peak_memory()
    out=''
    mask=Form(lex,size)
    stop=min(start+90,deadline)
    bound=min(1024,56*size+32)
    for step in engine.stream(engine.model,engine.tok,tokens,max_tokens=bound,
                              prefill_step_size=4096,logits_processors=[mask]):
        out+=step.text
        if time.monotonic()>=stop:
            raise TimeoutError('bounded_verb_pass')
    engine.mx.synchronize()
    if step.finish_reason=='length':
        raise ValueError('incomplete_verb_pass')
    peak=engine.mx.get_peak_memory()
    if peak>BUDGET:
        raise ValueError('inference_memory_limit')
    # Some decoders prefetch one token past EOS. Validate the same terminal
    # form whether that final EOS entered the processor or only the stream.
    if mask.row==size+1 and mask.column==0 and len(mask.resolved)==size*3:
        choices=mask.resolved
    elif (mask.row==size and mask.column==2 and len(mask.resolved)==size*3-1
          and not mask.fixed and None in mask.node):
        choices=mask.resolved+[[*mask.chosen,mask.node[None]]]
    else:
        raise ValueError('incomplete_verb_form:%d:%d:%d:%d:%d' % (
            size,mask.row,mask.column,len(mask.resolved),len(mask.fixed)))
    if lex.cues:
        # Ignore the free, ephemeral purpose phrase. Each fixed ordinal,
        # separator, verb and final boundary must match the grammar trace.
        cursor=0
        cleaned=[]
        for i in range(size):
            suffix=' | '.join(column+': '+' '.join(choices[3*i+j])
                            for j,(column,_) in enumerate(COLUMNS))
            m=re.compile(re.escape(str(i+1)+'.')+r'.*? = '+re.escape(suffix)+r'[ \t]*(?:\r?\n|$)',re.S).match(out,cursor)
            if not m:
                raise ValueError('intent_field_mismatch')
            cleaned.append(str(i+1)+' '+suffix)
            cursor=m.end()
        if out[cursor:].strip():
            raise ValueError('unexpected_verb_tail')
        out='\n'.join(cleaned)
    labels=parse(out,size)
    for n,row in enumerate(labels):
        coded=[VERBS[w]+role for j,(_,role) in enumerate(COLUMNS)
               for w in choices[3*n+j] if w!=NONE]
        if coded!=row:
            raise ValueError('tokens_and_rendered_verbs_differ')
    return labels,dict(prompt=len(tokens),generated=step.generation_tokens,
                        seconds=round(time.monotonic()-start,3),peakMiB=peak>>20)
