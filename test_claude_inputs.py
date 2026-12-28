"""Invented records only."""
import json
from pathlib import Path
import tempfile
import unittest

import claude_inputs as claude


def line(kind, ident, text=None, session='one', at='2026-01-01T10:00:00.000Z', **more):
    d = dict(type=kind, uuid=ident, sessionId=session, timestamp=at, **more)
    if kind == 'assistant':
        d['message'] = dict(role=kind, model='claude-test', stop_reason=more.pop('stop', 'end_turn'), content=[dict(type='text', text=text)])
    elif kind == 'user':
        d['message'] = dict(role=kind, content=text)
    return d


def queued(ident, text, who='human', **more):
    return line('attachment', ident, attachment=dict(type='queued_command', prompt=text, origin=dict(kind=who)), **more)


class Reader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def record(self, name, rows, tail=b''):
        f = Path(self.tmp.name)/(name+'.jsonl')
        f.write_bytes(b''.join(json.dumps(r, separators=(',', ':')).encode()+b'\n' for r in rows)+tail)
        return f

    def test_only_the_person_is_an_input(self):
        r = claude.read(self.record('one', [
            line('user', 'a', 'Build the lamp'), line('assistant', 'b', 'Lamp built'),
            line('user', 'c', 'note', isMeta=True), line('user', 'd', 'summary', isCompactSummary=True),
            line('user', 'e', 'helper', isSidechain=True), line('user', 'f', 'done', origin=dict(kind='task-notification')),
            line('user', 'g', [dict(type='tool_result', tool_use_id='x', content='ok')]),
            line('user', 'h', '<command-name>/clear</command-name>'), line('user', 'i', 'Tool loaded.'),
            line('user', 'j', 'Now a second one'), line('assistant', 'k', 'Also built')]))
        said = [p for _, p in r.pairs if p.disposition == 'input']
        self.assertEqual([p.user.body for p in said], ['Build the lamp', 'Now a second one'])
        self.assertEqual([[m.body for m in p.replies] for p in said], [['Lamp built'], ['Also built']])
        self.assertEqual(r.counts['context'], 2)

    def test_a_message_sent_during_a_run_counts(self):
        r = claude.read(self.record('one', [line('user', 'a', 'Start'), queued('q', 'And make it red'), line('assistant', 'b', 'Red it is'),
                                            queued('n', 'finished', 'task-notification')]))
        self.assertEqual([p.user.body for _, p in r.pairs], ['Start', 'And make it red'])
        self.assertEqual(len(r.pairs[1][1].replies), 1)
        self.assertEqual(r.counts['sentDuringARun'], 1)

    def test_what_follows_a_peer_is_no_reply_to_the_person(self):
        r = claude.read(self.record('one', [line('user', 'a', 'Start'), line('assistant', 'b', 'Going'),
                                            line('user', 'p', 'hello', origin=dict(kind='peer')), line('assistant', 'c', 'Hello, peer')]))
        self.assertEqual([m.body for m in r.pairs[0][1].replies], ['Going'])

    def test_notes_of_the_app_are_not_the_words(self):
        r = claude.read(self.record('one', [line('user', 'a', '<system-reminder>\nmind this\n</system-reminder>Yes<pasted_content id="7"> a list</pasted_content id="7">')]))
        self.assertEqual(r.pairs[0][1].user.body, 'Yes<pasted_content> a list</pasted_content>')

    def test_a_copy_in_a_fork_is_one_input(self):
        first = [line('user', 'a', 'Start'), line('assistant', 'b', 'Going')]
        one = claude.read(self.record('one', first))
        two = claude.read(self.record('two', first+[line('user', 'c', 'Fork', session='two', at='2026-01-02T10:00:00.000Z')]))
        found = claude.collect([two, one])
        self.assertEqual([(s, r.file.stem, p.user.key) for s, r, p in found], [('one', 'one', 'a'), ('two', 'two', 'c')])
        self.assertEqual([s for s, _, _ in claude.collect([two])], ['one', 'two'])  # The original may be gone.
        self.assertEqual(len(claude.collect([two, one], '2026-01-01T12:00:00Z')), 1)

    def test_it_goes_on_where_the_last_input_begins(self):
        rows = [line('user', 'a', 'One'), line('assistant', 'b', 'First'), line('user', 'c', 'Two')]
        f = self.record('one', rows, b'{"type":"assistant","uu')
        r = claude.read(f)
        self.assertEqual(len(r.pairs), 2)
        self.record('one', rows+[line('assistant', 'd', 'Second')])
        more = claude.read(f, r.resume)
        self.assertEqual([(p.user.key, len(p.replies)) for _, p in more.pairs], [('c', 1)])


if __name__ == '__main__':
    unittest.main()
