"""Owner-side text readers. Never send a transcript to stdout or a child.

Only the zstd decoder is spawned, once per compressed file, serially.
It reads a single descriptor and returns a stream. No shell, retry or GUIs.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from collections import Counter
from dataclasses import dataclass, field

import second_brain as brain

INJECTED = re.compile(
    r'^\s*(?:# AGENTS\.md\b|<(?:subagent_notification|environment_context|'
    r'developer_instructions|codex_internal_context|permissions|collaboration_mode|'
    r'heartbeat|goal_context|in-app-browser-context|recommended_plugins|skill|external_browser_tabs|'
    r'turn_aborted|external_codex_apps_open_page|app-context|system_reminder|'
    r'agent_browser_tabs|instructions|current_time_reminder|image_generation_context|'
    r'memory_summary|context_summary|user_shell_command|model_switch|context_compaction|'
    r'input_audio_transcription_failed|attachment_context|permission_profile)\b)', re.I)
RELAY = re.compile(r'^\s*<(?:codex_delegation|realtime_delegation|agent_message)\b')
WORD = re.compile(r"\b[\w']+\b")
MAX_LINE = 64 * 1024 * 1024
MAX_STREAM = 96 * 1024**3
ALLOWED_ORIGINS = {'user', 'realtime_voice', 'cloud_threads.create'}
RAW = re.compile(br'"(?:type|role)"\s*:\s*"(?:user_message|user|assistant|turn_context|task_started|task_complete|turn_aborted)"')

def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def count_words(s):
    return len(WORD.findall(s or ''))


def normalized(s):
    return ' '.join((s or '').split())


def prompt_class(text):
    if not text.strip():
        return 'empty'
    if INJECTED.match(text):
        return 'context'
    if RELAY.match(text):
        return 'relay'
    if text.lstrip().startswith('<send_user_message_question_reply>'):
        return 'answer'
    return 'input'


def authored_text(text):
    """For contribution word counts only. Retain the scrubbed source in the owner."""
    if text.lstrip().startswith('<send_user_message_question_reply>'):
        try:
            rows = json.loads(text.partition('>')[2].rsplit('</', 1)[0])
            return '\n'.join(x['answer'] for x in rows if isinstance(x.get('answer'), str))
        except (ValueError, AttributeError, TypeError):
            return ''
    if text.lstrip().startswith(('# Files', '## Files', '# Context from my IDE', '# Context from my',
                              '# In app browser:', '# Browser comments:', '# Applications mentioned by ',
                              '# Response annotations:', '## Referenced ChatGPT conversation',
                              '## Prior conversation with Codex')):
        m = re.search(r'(?m)^#+ My request(?: for Codex)?:[ \t]*', text, re.I)
        if m:
            return text[m.end():].strip()
    return text.strip()


def ro(file):
    db = sqlite3.connect(Path(file).resolve(strict=True).as_uri() + '?mode=ro', uri=True, timeout=4)
    db.row_factory = sqlite3.Row
    db.execute('pragma query_only=on')
    db.execute('pragma temp_store=memory')
    db.execute('pragma cache_size=-32768')
    return db


def registered_files(home):
    root = (home / 'sessions').resolve(strict=True)
    with contextlib.closing(ro(home / 'state_5.sqlite')) as c:
        for r in c.execute('select id,thread_source as origin, rollout_path from threads order by created_at,id'):
            file = Path(r['rollout_path'])
            if not file.is_file() and not str(file).endswith('.zst'):
                file = Path(str(file) + '.zst')
            known = file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(root)
            if known and not file.name.endswith((r['id']+'.jsonl',r['id']+'.jsonl.zst')):
                known = False
            yield r['id'], r['origin'], file if known else None


@contextlib.contextmanager
def decoded(source, decoder):
    if source.suffix != '.zst':
        with source.open('rb') as stream:
            yield stream
        return
    if not decoder or not Path(decoder).is_absolute() or Path(decoder).name != 'zstd':
        raise ValueError('absolute_zstd_executable_required')
    with source.open('rb') as data:
        child = subprocess.Popen(
            [str(decoder), '-q', '-d', '-c', '-M128MB'], stdin=data, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env={'LC_ALL':'C', 'PATH':'/usr/bin:/bin'},
            shell=False, close_fds=True, bufsize=1024**2)
        try:
            yield child.stdout
            if child.wait(timeout=10):
                raise ValueError('incomplete_zstd_stream')
        finally:
            child.stdout.close()
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


@dataclass
class Message:
    key: str
    stamp: str
    body: str
    locator: str
    model: str = ''
    phase: str = ''
    line: int = 0


@dataclass
class Pair:
    user: Message
    replies: list = field(default_factory=list)
    disposition: str = 'input'
    terminal: bool = False


def text_only(payload):
    return '\n'.join(x.get('text', '') for x in payload.get('content', [])
                     if isinstance(x, dict) and x.get('type') in ('input_text', 'output_text', 'text')
                     and isinstance(x.get('text'), str))


def source_events(file, decoder, size, deadline, counts):
    """Pin complete lines in an append-only live prefix, bail out on moved inputs."""
    initial = file.stat()
    if initial.st_size < size or (file.suffix == '.zst' and initial.st_size != size):
        raise ValueError('changed_input')
    used = 0
    sha = hashlib.sha256()
    with decoded(file, decoder) as src:
        n = 0
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError('unit_budget')
            if file.suffix != '.zst' and used >= size:
                break
            cap = MAX_LINE if file.suffix == '.zst' else min(MAX_LINE, size-used)
            line = src.readline(cap)
            if not line:
                break
            if len(line) == MAX_LINE and not line.endswith(b'\n'):
                raise ValueError('record_exceeds_limit')
            used += len(line)
            if used > MAX_STREAM:
                raise ValueError('stream_exceeds_limit')
            if not line.endswith(b'\n'):
                counts['incompleteTail'] += 1
                break
            sha.update(line)
            n += 1
            header = line[:460]
            if not RAW.search(header):
                continue
            if not any(t in header for t in (b'"event_msg"', b'"response_item"', b'"turn_context"')):
                continue
            # Never deserialize messages belonging to tools, system or developer.
            if b'"response_item"' in header and (b'"message"' not in header or
                    not re.search(br'"role"\s*:\s*"(user|assistant)"',header)):
                continue
            if b'"event_msg"' in header and not any(t in header for t in (
                    b'"user_message"', b'"task_complete"', b'"task_started"', b'"turn_aborted"')):
                continue
            try:
                r = json.loads(line)
            except ValueError as exc:
                raise ValueError('malformed_registered_line') from exc
            p = r.get('payload') or {}
            if not isinstance(p, dict):
                continue
            yield n,r.get('timestamp'),r.get('type'),p
    latest = file.stat()
    if latest.st_ino != initial.st_ino or latest.st_size < initial.st_size:
        raise ValueError('source_replaced')
    if latest.st_size == initial.st_size and latest.st_mtime_ns != initial.st_mtime_ns:
        raise ValueError('source_rewritten')
    if file.suffix == '.zst' and latest.st_size != size:
        raise ValueError('archive_changed')
    counts.update(lines=n,decodedBytes=used)
    counts['digest'] = sha.hexdigest()


def codex_pairs(events, origin, counts):
    """Prefer the native role representation, consuming one mirrored event once."""
    model = ''
    current = None
    pairs = []
    previous = None
    for index, stamp, kind, p in events:
        if kind == 'turn_context':
            model = p.get('model') or model
            continue
        et = p.get('type')
        if kind == 'event_msg' and et in ('task_complete','turn_aborted','task_started'):
            if current and et != 'task_started':
                current.terminal = True
            previous = None
            continue
        if kind == 'event_msg' and et == 'user_message':
            body = p.get('message') or ''
            role = 'user'
        elif kind == 'response_item' and et == 'message' and p.get('role') in ('user','assistant'):
            role = p['role']
            phase = p.get('phase')
            if role == 'assistant' and (phase not in (None,'','final_answer','commentary') or
                                       p.get('channel') not in (None,'final','commentary')):
                continue
            body = text_only(p)
        else:
            continue
        if not isinstance(body,str):
            continue
        if role == 'user':
            disposition = prompt_class(body)
            if disposition in ('context','empty'):
                counts[disposition] += 1
                continue
            if previous and previous[0] != kind and previous[1] == normalized(body):
                counts['duplicateRepresentation'] += 1
                if kind == 'response_item':
                    current.user = Message(str(p.get('id') or index),stamp,body,'line:'+str(index),line=index)
                previous = None
                continue
            previous = (kind,normalized(body))
            if disposition == 'relay' or origin not in ALLOWED_ORIGINS:
                disposition = 'relay'
            elif origin == 'cloud_threads.create':
                disposition = 'cloud_origin'
            current = Pair(Message(str(p.get('id') or index),stamp,body,'line:'+str(index),line=index),
                           disposition=disposition)
            pairs.append(current)
        elif current and body.strip():
            previous = None
            current.replies.append(Message(str(p.get('id') or index),stamp,body,'line:'+str(index),
                                           model,p.get('phase') or '',index))
            if p.get('phase') == 'final_answer':
                current.terminal = True
    return pairs


def frozen(files):
    result=[]
    for key,origin,file in files:
        if origin in ('guardian_review','automation','subagent'):
            continue
        stat=file.stat() if file else None
        result.append(dict(key=key,origin=origin,file=str(file) if file else None,
                           size=stat.st_size if file else None,modified=stat.st_mtime_ns if file else None))
    return result


def atomic(path, data):
    pending=path.with_suffix('.pending')
    with pending.open('w',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,separators=(',',':'),sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    pending.replace(path)


def compact(p):
    body=brain.scrub_sensitive_text(p.user.body)
    txt=authored_text(body)
    out=normalized('\n'.join(brain.scrub_sensitive_text(m.body) for m in p.replies))
    tag=re.match(r'^<([a-zA-Z_-]{2,42})\b',body.strip())
    return [p.user.line,p.user.stamp,p.disposition,digest(normalized(body)),digest(normalized(txt)),
            count_words(txt),len(p.replies),count_words(out),digest(out),p.terminal,
            tag[1] if tag else '',len(body),len(out),p.user.key]


def inspect_archive(home, decoder, out, seconds):
    out=out.resolve(strict=True)
    if out.stat().st_mode & 0o077 or (out/'.git').exists():
        raise ValueError('owner_private_directory_required')
    fp=out/'scope.json'
    if not fp.exists():
        files=list(registered_files(home))
        atomic(fp,dict(rows=frozen(files),sources=Counter(str(o) for _,o,_ in files),
                       version=digest(Path(__file__).read_text()),asOf=brain.now_iso()))
    spec=json.loads(fp.read_text())
    if spec['version']!=digest(Path(__file__).read_text()):
        raise ValueError('reader_changed')
    start=time.monotonic()
    until=start+seconds
    for n,item in enumerate(spec['rows'],1):
        path=out/(digest(item['key'])+'.json')
        if path.exists():
            saved=json.loads(path.read_text())
            if saved['item']!=item:
                raise ValueError('source_changed')
            continue
        if not item['file'] or time.monotonic()+300>until:
            raise ValueError('absent_or_insufficient_lease')
        file=Path(item['file'])
        if file.is_symlink() or not file.resolve(strict=True).is_relative_to((home/'sessions').resolve()):
            raise ValueError('source_not_registered')
        counts=Counter()
        pairs=codex_pairs(source_events(file,decoder,item['size'],time.monotonic()+275,counts),
                          item['origin'],counts)
        payload=[compact(x) for x in pairs]
        if len(json.dumps(payload))>6*1024**2:
            raise ValueError('receipt_too_large')
        if sum(p.stat().st_size for p in out.iterdir())>20*1024**2:
            raise ValueError('receipt_cap')
        atomic(path,dict(item=item,counts=counts,inputs=payload))
        if n%40==0 or n==len(spec['rows']):
            print('complete', n, '/',len(spec['rows']),round(time.monotonic()-start,1),flush=True)


if __name__=='__main__':
    import argparse
    os.umask(0o077)
    ap=argparse.ArgumentParser(description='Freeze the role and occurrence inventory, read-only on source.')
    ap.add_argument('--codex-home',type=Path,required=True)
    ap.add_argument('--receipts',type=Path,required=True)
    ap.add_argument('--decoder',type=Path,required=True)
    ap.add_argument('--seconds',type=int,default=1800,choices=range(300,10801),metavar='300..10800')
    args=ap.parse_args()
    inspect_archive(args.codex_home, args.decoder, args.receipts, args.seconds)
