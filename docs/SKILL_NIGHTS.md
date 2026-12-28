# New conversations every night

`skill_nights.py` keeps the collection and the skill counts current without another large import. It adds what a person wrote to Claude and Codex since the last time, lets an installed local model sort the new messages with the same three readings as the edition before, and writes counts that name no message.

Nothing here starts by itself, opens a connection or installs a model. Whoever schedules it calls three commands, in this order. In Hapa, Overwatch does that once a day after the database backup.

```
python skill_nights.py take  --apply --config PRIVATE/settings.json
python skill_nights.py read  --seconds 585 --config PRIVATE/settings.json
python skill_nights.py count --config PRIVATE/settings.json
```

`take` without `--apply` only says what it would add. `read` stops in time and goes on with the next call, until its answer says `"complete": true`. `count` refuses to count half a reading. Each command prints one line of JSON with numbers and no text of a conversation.

## Whose words count

Only what the record itself marks as written by the person. Tool results, notes of the app, summaries, helpers, messages between sessions and automatic lines are not inputs. Three cases are easy to get wrong:

- **Sent during a run.** Claude keeps a message that was typed while it was working as a queued attachment. It never appears a second time as an ordinary line, so a reader that only looks at ordinary lines loses it.
- **Forks.** A fork begins with a copy of the earlier conversation. A copied message keeps its own id and the id of the session it was written in. It stays one input.
- **Runs started by a command.** `codex exec` is how one agent starts another. Its first message was written by a program and is left out.

A conversation that changed in the last half hour may still be answering. Its last message is held as `active` and completed by a later run.

## Settings

A private file, mode 0600, in a private folder, mode 0700, outside version control. Everything the nights write stays beside it.

| Field | What it says |
| --- | --- |
| `database`, `target` | The Second Brain's database, and the private folder of the nights |
| `claude_home`, `codex_home`, `decoder` | Where the records are, and the absolute path of `zstd` |
| `harness`, `projects` | The qualified local model harness, and the list of project names |
| `take_after` | Messages after this moment are taken in |
| `sort_after` | Messages after this moment are sorted. It is where the last full edition ends, so no message is counted in both |

A file named `STOP` in that folder holds everything. Copies of the database belong somewhere else: the readings stop when the folder grows past its limit.

## Take a run back

Every run that added something has a number. `status` lists them.

```
python skill_nights.py back RUN --config PRIVATE/settings.json
python skill_nights.py back RUN --apply --config PRIVATE/settings.json
```

It removes the Turns, Cards, messages, search rows and attributions which that run added, and nothing else. Rows that were there before keep their content. What may stay different is the date a source file or a name was last seen. The records on disk are never touched, so the next `take` would add the same messages again: put `STOP` there first if they should stay out.

Earlier editions, their receipts and their identifiers are not changed by any of this. The nightly index is a second, separate one.
