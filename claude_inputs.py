"""Read what a person wrote to Claude, and the visible reply, out of Claude's own records.

One record is one JSON Lines file per conversation. Most lines in it come from
tools, from the app or from other sessions. Only what the record itself marks as
written by the person is an input here. Nothing is guessed from the words.

A fork begins with a copy of the conversation it came from. A copied message keeps
its own id and the id of the session it was written in, so it stays one input.
A message sent while a run is going on is kept as a queued attachment and never
appears a second time as an ordinary line. It counts like any other.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re

from contribution_sources import Message, Pair

ORIGIN = 'claude_code_record'
REMINDER = re.compile(r'<system-reminder\b[^>]*>.*?</system-reminder\b[^>]*>', re.S)
VIEW = re.compile(r'<artifact-view-context\b[^>]*>.*?</artifact-view-context\b[^>]*>', re.S)
PASTED = re.compile(r'<(/?)pasted_content\b[^>]*>')
# Written by the app or typed as a command, not addressed to the collaborator.
AUTOMATIC = re.compile(r'\s*(?:Tool loaded\.\s*\Z|\[Request interrupted|<(?:command-name|command-message|'
                       r'local-command|bash-input|bash-stdout|bash-stderr|task-notification|cross-session|'
                       r'teammate|ci-monitor|side-sessions)|Caveat: The messages below|'
                       r'This session is being continued from)')
WANTED = (b'"type":"user"', b'"queued_command"', b'"type":"text"')
QUIET = 1800  # A record that changed in the last half hour may still be answering.


def body_of(content):
    if isinstance(content, str):
        return content
    return '\n'.join(x['text'] for x in content or () if isinstance(x, dict)
                     and x.get('type') == 'text' and isinstance(x.get('text'), str))


def authored(text):
    """What was typed or pasted. Notes the app put beside it are not the person's."""
    text = VIEW.sub('', REMINDER.sub('', text))
    return PASTED.sub(lambda m: '<'+m[1]+'pasted_content>', text).strip()


def human(d):
    """The record's own mark decides. An old line without one was typed by the person."""
    if d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary'):
        return False
    origin = d.get('origin')
    return (d.get('turnOrigin') or (origin.get('kind') if isinstance(origin, dict) else origin) or 'human') == 'human'


@dataclass
class Record:
    file: Path
    pairs: list = field(default_factory=list)  # (session, Pair)
    counts: Counter = field(default_factory=Counter)
    digest: str = ''
    resume: int = 0  # Where the last input begins. The next reading starts there.
    size: int = 0


def read(file, start=0):
    """Complete lines only. The rest of a line that is being written waits."""
    out = Record(Path(file), resume=start, size=Path(file).stat().st_size)
    seal = hashlib.sha256()
    current = None
    at = start
    with out.file.open('rb') as src:
        src.seek(start)
        while at < out.size:
            line = src.readline()
            begins, at = at, at+len(line)
            if not line.endswith(b'\n'):
                break
            # A quoted result inside a message is escaped, so this finds real ones only.
            if b'"type":"tool_result"' in line or not any(w in line for w in WANTED):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                out.counts['unreadable'] += 1
                continue
            kind = d.get('type')
            note = d.get('attachment') or {}
            said = None
            if kind == 'user':
                content = (d.get('message') or {}).get('content')
                if isinstance(content, list) and any(x.get('type') == 'tool_result' for x in content if isinstance(x, dict)):
                    continue
                if human(d):
                    said = content
                elif (d.get('origin') or {}).get('kind') == 'peer':
                    current = None  # What follows answers somebody else.
                    continue
                else:
                    continue
            elif kind == 'attachment' and note.get('type') == 'queued_command':
                who = (note.get('origin') or {}).get('kind')
                if who == 'human' and not note.get('isMeta'):
                    said = note.get('prompt')
                    out.counts['sentDuringARun'] += 1
                elif who == 'peer':
                    current = None
                    continue
                else:
                    continue
            elif kind == 'assistant' and current and not d.get('isSidechain'):
                message = d.get('message') or {}
                text = body_of(message.get('content'))
                if text.strip():
                    done = message.get('stop_reason') == 'end_turn'
                    seal.update(line)
                    current.replies.append(Message(d['uuid'], d.get('timestamp'), text, 'uuid:'+d['uuid'],
                                                   message.get('model') or '', 'final_answer' if done else 'commentary'))
                    current.terminal = current.terminal or done
                continue
            else:
                continue
            raw = body_of(said)
            text = authored(raw)
            seal.update(line)
            out.resume = begins
            current = Pair(Message(d['uuid'], d.get('timestamp'), text, 'uuid:'+d['uuid']),
                           disposition='context' if AUTOMATIC.match(text) else 'input' if text else 'empty')
            out.counts[current.disposition] += 1
            out.pairs.append((d.get('sessionId') or out.file.stem, current))
            if current.disposition != 'input':
                current = None
    out.digest = seal.hexdigest()
    return out


def files(home):
    """One file per conversation. Helpers keep theirs in folders below and nobody types there."""
    root = (Path(home)/'projects').resolve(strict=True)
    return sorted(p for p in root.glob('*/*.jsonl') if p.is_file() and not p.is_symlink())


def collect(records, since=None):
    """Each input once. The conversation it was written in goes before a copy of it."""
    chosen = {}
    for own in (True, False):
        for r in records:
            for session, pair in r.pairs:
                if (session == r.file.stem) == own and (not since or (pair.user.stamp or '') > since):
                    chosen.setdefault(pair.user.key, (session, r, pair))
    return sorted(chosen.values(), key=lambda x: (x[0], x[2].user.stamp or '', x[2].user.key))
