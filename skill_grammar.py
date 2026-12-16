"""Finite-state output vocabulary for the installed local classifier.

Only public labels are persisted. The short free-form intent cue is discarded.
Constraining spelling and numbering does not verify an interpretation.
"""
from skill_rubric import CODES, SUBJECTS


class Syntax:
    def __init__(self, tok, mx):
        self.mx = mx
        self.encode = lambda s: tuple(tok.encode(s, add_special_tokens=False))
        self.eos = list(tok.eos_token_ids)
        self.nl, = self.encode('\n')
        self.sign, = self.encode(' =')
        self.no_text = list(set(self.eos + [self.nl]))
        self.starts = {family:self.encode(' '+family)[0] for family in {k[0] for k in CODES}}
        if len(set(self.starts.values()))!=len(self.starts):
            raise ValueError('incompatible_tokenizer')
        self.prefix = {}
        self.subject = {}
        def insert(root, ts, val):
            for t in ts:
                root = root.setdefault(t,{})
            root[None] = val
        for code in CODES:
            for role in ('c' if code[0] in 'CX' else 'qdr'):
                insert(self.prefix,self.encode(' '+code+role),code[0])
        for topic in [*SUBJECTS,'none']:
            insert(self.subject,self.encode('.'+topic),topic)
        for label in (' R2q.math',' E3d.models',' D1d.none'):
            if self.encode(label) != self.encode(label[:4])+self.encode(label[4:]):
                raise ValueError('token_boundaries')

    def constrain(self, size):
        return Mask(self, size)


class Mask:
    def __init__(self, syntax, size):
        self.s = syntax
        self.state = 'number'
        self.row = 1
        self.size = size
        self.remaining = list(syntax.encode('1'))
        self.tags = []
        self.pending = {}
        self.cue = 0
        self.first = True

    def _starts(self):
        if not self.tags:
            return list(self.s.starts.values())
        if len(self.tags) >= 3 or self.tags[-1] in 'CX':
            return []
        return [t for k,t in self.s.starts.items() if k not in 'CX' and k not in self.tags]

    def _advance(self, t):
        if self.state=='number':
            if t!=self.remaining.pop(0):
                raise ValueError('bad_ordinal_token')
            if not self.remaining:
                self.state = 'cue'
                self.cue = 0
        elif self.state=='cue':
            self.cue += 1
            if t == self.s.sign:
                self.state = 'start'
        elif self.state=='subject' and t in self.s.eos and self.row==self.size:
            self.state = 'end'
        elif self.state=='subject' and t==self.s.nl:
            self.row += 1
            self.tags = []
            self.state = 'number'
            self.remaining = list(self.s.encode(str(self.row)))
        elif self.state=='end':
            return
        else:
            if self.state=='start' or (self.state=='subject' and None in self.pending
                                       and t not in self.pending):
                self.pending = self.s.prefix
                self.state = 'tag'
            self.pending = self.pending[t]
            if self.state=='tag' and None in self.pending:
                self.tags.append(self.pending[None])
                self.pending = self.s.subject
                self.state = 'subject'

    def __call__(self, tokens, logits):
        if not self.first:
            self._advance(int(tokens[-1].item()))
        self.first = False
        if self.state=='number':
            valid = [self.remaining[0]]
        elif self.state=='cue':
            if self.cue<15:
                return logits.at[:,self.s.mx.array(self.s.no_text)].add(-1e9)
            valid = [self.s.sign]
        elif self.state=='start':
            valid = self._starts()
        elif self.state=='end':
            valid = self.s.eos
        else:
            valid = [k for k in self.pending if k is not None]
            if self.state=='subject' and None in self.pending:
                valid += self._starts()
                valid += [self.s.nl] if self.row < self.size else self.s.eos
        mx = self.s.mx
        selection = mx.array(valid)
        mask = mx.full(logits.shape, -1e9, dtype=logits.dtype)
        mask[:,selection] = logits[:,selection]
        return mask
