"""Explicit offline judgment of human language. Never an autonomous agent.

One local foreground process. The trusted Hapa Harness adapter verifies the
installed model, prepares plain text and disables thinking. No server, tools,
other models, retries, user-visible launches or remote fallback.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_rubric import CODES, ROLES, SUBJECTS, rulebook, examples, interpret

ADAPTER_SHA = '5ab90684b5222fcba7182d1c2e7237b98a9acb18dd0a960e750374ed7a61fbc0'
PROFILE_SHA = '0bc09bf382542f50885d857f4035767abbd0f2d9cee46782552269b80788cac5'
MODEL = 'qwen4-35b-a3b-4bit'
TAG = re.compile(r'([A-Z][0-9])([qdrc])[.]([a-z]+)\Z')
BUDGET = 48 * 1024**3


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def compact(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def parse_tag(s):
    m = TAG.fullmatch(s)
    if not m:
        raise ValueError('tag_format')
    code, role, subject = m.groups()
    if code not in CODES or (subject != 'none' and subject not in SUBJECTS):
        raise ValueError('tag_vocabulary')
    if (code[0] in 'CX') != (role == 'c'):
        raise ValueError('tag_actor')
    return code, role, subject


def parse(text, numbers):
    """No free text crosses this boundary. Invalid, duplicate and missing rows stay open."""
    expected = set(numbers)
    seen, results, bad = set(), {}, Counter()
    for line in text.splitlines():
        parts = line.strip().split()
        if parts and '=' in parts:
            parts = [parts[0], *parts[parts.index('=')+1:]]
        if not parts:
            continue
        if not re.fullmatch('[0-9]{1,4}[.:]?', parts[0]):
            bad['noOrdinal'] += 1
            continue
        n = int(parts[0].rstrip(':.'))
        if n not in expected or n in seen:
            bad['foreignOrDuplicateOrdinal'] += 1
            results.pop(n, None)
            continue
        seen.add(n)
        if not 2 <= len(parts) <= 4:
            bad['cardinality'] += 1
            continue
        try:
            tags = [parse_tag(s) for s in parts[1:]]
        except ValueError as e:
            bad[str(e)] += 1
            continue
        if len({CODES[t[0]][0] for t in tags}) != len(tags):
            bad['duplicateFamily'] += 1
            tags = [t for i,t in enumerate(tags) if CODES[t[0]][0] not in {CODES[x[0]][0] for x in tags[:i]}]
        if len(tags) > 1 and any(t[1]=='c' for t in tags):
            bad['mixedContext'] += 1
            continue
        results[n] = tags
    bad['missing'] += len(expected-seen)
    return results, bad


def offline():
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1',
                      HF_HUB_DISABLE_TELEMETRY='1', TOKENIZERS_PARALLELISM='false',
                      OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    def deny(event, args):
        if event in {'socket.connect','socket.getaddrinfo','socket.bind','os.system','os.fork',
                     'os.posix_spawn','subprocess.Popen','webbrowser.open'}:
            raise PermissionError('offline_only')
    sys.addaudithook(deny)


def prepare_model(harness):
    offline()
    path = Path(harness)/'scripts'/'qwen4.py'
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != ADAPTER_SHA:
        raise ValueError('unqualified_harness_adapter')
    spec = importlib.util.spec_from_file_location('skill_harness', path)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    if sha(compact(adapter.PROFILE)) != PROFILE_SHA or adapter.ID != MODEL:
        raise ValueError('wrong_local_model')
    versions = {k:importlib.metadata.version(k) for k in ('mlx','mlx-lm','transformers')}
    if versions != {'mlx':'0.32.5','mlx-lm':'0.32.2+qwen4.9e1accb','transformers':'5.20.2'}:
        raise ValueError('unqualified_model_runtime')
    import mlx.core as mx
    if not mx.metal.is_available() or mx.device_info()['memory_size'] < 96*1024**3:
        raise ValueError('local_device_unavailable')
    mx.set_cache_limit(2*1024**3)
    mx.set_memory_limit(BUDGET)
    adapter.verify()
    from mlx_lm import load, stream_generate
    model, tok = load(str(adapter.ROOT), tokenizer_config={'trust_remote_code':False}, trust_remote_code=False)
    mx.synchronize()
    return Local(adapter, tok, model, mx, stream_generate)


def inert(x):
    return x.replace('<|', '‹|').replace('|>', '|›').replace('\x00', ' ')


def observe_syntax(mask, decode):
    """Recover grammar-selected labels independently from any free-form cue.

    The cue can include punctuation (even another '='), subword newlines,
    or a number without an intervening space. Record only constrained tokens.
    Never accept the model's prose as a label or infer missing rows.
    """
    parts={}
    advance=mask._advance
    def observe(t):
        n=mask.row
        collecting=mask.state in ('start','tag','subject')
        advance(t)
        if collecting and t!=mask.s.nl and t not in mask.s.eos:
            parts.setdefault(n,[]).append(t)
    mask._advance=observe
    def result():
        if (mask.row!=mask.size or mask.state not in ('subject','end') or
                None not in mask.pending or len(parts)!=mask.size):
            raise ValueError('incomplete_grammar_window')
        only_labels='\n'.join(str(i)+' '+decode(parts[i]).strip() for i in range(1,mask.size+1))
        out,errors=parse(only_labels,range(1,mask.size+1))
        if any(errors.values()) or len(out)!=mask.size:
            raise ValueError('inconsistent_grammar_tokens')
        return out
    return result


def verify_rendered(text,labels):
    """Cross-check ordered, delimited suffixes without parsing the intervening cue.

    The generated ordinal can run directly into a digit in the free cue.
    Its authoritative length comes from the grammar. Every row must still
    have its exact terminal tag sequence, in order, in the rendered text.
    """
    cursor=0
    for i in range(1,len(labels)+1):
        if i not in labels:
            raise ValueError('missing_grammar_ordinal')
        suffix=' = '+' '.join(code+role+'.'+subject for code,role,subject in labels[i])
        found=re.compile(re.escape(str(i))+r'.*?'+re.escape(suffix)+r'[ \t]*(?:\r?\n|$)',re.S).match(text,cursor)
        if not found:
            raise ValueError('text_and_token_labels_disagree')
        cursor=found.end()
    if text[cursor:].strip():
        raise ValueError('unexpected_rendered_suffix')


class Local:
    def __init__(self, adapter, tok, model, mx, stream):
        self.adapter, self.tok, self.model, self.mx, self.stream = adapter, tok, model, mx, stream
        from skill_grammar import Syntax
        self.syntax = Syntax(tok, mx)
        self.profile = dict(engine=MODEL, revision=self.adapter.PROFILE['revision'],
                            profile=PROFILE_SHA, adapter=ADAPTER_SHA, rubric=sha(rulebook()+examples()+interpret()))

    def prepare(self, record, system=None):
        messages = [dict(role='system',content=system or rulebook()+examples()+interpret()),
                    dict(role='user',content=inert(compact(record))+'\nReturn one numbered line per numbered row in order.')]
        tokens, _, _, _, _ = self.adapter.prepare({
            'model':MODEL, 'messages':messages, 'max_tokens':1024, 'temperature':0}, self.tok)
        return tokens

    def classify(self, tokens, numbers, end):
        started = time.monotonic()
        if started+4>=end:
            raise TimeoutError('stop_before_window')
        self.mx.reset_peak_memory()
        out = ''
        limit = min(1024, len(numbers)*34+52)
        stop = min(started+90,end)
        mask=self.syntax.constrain(len(numbers))
        observed=observe_syntax(mask,self.tok.decode)
        for step in self.stream(self.model,self.tok,tokens,max_tokens=limit,prefill_step_size=4096,
                                logits_processors=[mask]):
            out += step.text
            if time.monotonic()>=stop:
                raise TimeoutError('bounded_window')
        self.mx.synchronize()
        peak = self.mx.get_peak_memory()
        if peak > BUDGET:
            raise ValueError('inference_memory_limit')
        elapsed = time.monotonic()-started
        if step.finish_reason=='length':
            raise ValueError('output_cut_short')
        tags=observed()
        check, errors = parse(out, numbers)
        if check!=tags:
            verify_rendered(out,tags)
            errors['grammarRecovered']=sum(check.get(n)!=v for n,v in tags.items())
        if getattr(self, 'control_only', False):
            print('isolated control', out[:1250],flush=True)
        metrics = dict(prompt=len(tokens), generated=step.generation_tokens, seconds=round(elapsed,3),
                       peakMiB=peak>>20, stop=step.finish_reason, errors=dict(errors))
        return tags, metrics


# Isolated language controls only. Never added to personal evidence.
CONTROL = [
    "Why does the period of a pendulum stop depending on its mass?",
    "Can you take me through the algebra that gets us there?",
    "Compare two numerical methods and their errors before we implement anything.",
    "Use the second option. Keep the time step at 1 ms to reduce drift.",
    "Write the simulator in Python.",
    "The trace is out of phase. You missed the delay in the feedback path.",
    "What is your status?",
    "Write three different endings to this story.",
    "Go with the shorter ending, and make it into a song.",
    "I built a dashboard last weekend.",
    "Thanks!",
    "Check the docs for the supported format and then update the importer.",
    "I disagree with the recommendation. That comparison ignores storage costs.",
    "Is there a faster option than indexing every document on every query?",
    "What does the chain rule mean in this equation?",
    "Prioritize the offline version. Do not ship anything.",
]


def fixture(path):
    engine = prepare_model(path)
    engine.control_only = True
    rows = [[i+1,s] for i,s in enumerate(CONTROL)]
    tags, metrics = engine.classify(engine.prepare(dict(rows=rows)), range(1,len(rows)+1),
                                      time.monotonic()+95)
    print(compact({'test':tags, 'measurements':metrics}), flush=True)


if __name__ == '__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--fixture':
        fixture(sys.argv[2])
    else:
        raise SystemExit('Use --fixture HARNESS for the isolated preflight')
