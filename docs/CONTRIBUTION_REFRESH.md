# Refresh personal contributions and turn skills

For new messages after a finished edition use [the nightly job](SKILL_NIGHTS.md). It adds only what is new and can take each run back.

The [human-turn activity reader](HUMAN_TURN_SKILLS.md) uses this import and its attribution records. Use that reader for current activity, unpaired inputs, date-prefixed message IDs, semantic tags and exact context. Use the report below when you need to reproduce the earlier paired-exchange view.

Second Brain keeps the source messages, Hapa turns and Turn Cards. A contribution report follows the visible side of the exchanges for one person. It can sit beside the larger archive of delegated work, model activity and historical imports. The report is a private input to a reviewed, aggregate projection.

## What a count means

- A personal exchange pairs one identifiable human-side input with visible assistant text. Separate messages in a reply contribute words to the same exchange. A reply can be present even when the session ended before a final answer.
- Sent words include supplied text, pastes and available speech transcripts. The Codex reader removes recognized file-list scaffolding and counts the selected answer to a structured question. It cannot tell who originally wrote pasted material.
- Reply words cover visible text, including interim updates and code. No tool traces or hidden analysis belong in this measure. Words delivered do not show how much a reader retained.
- Unpaired prompts, open requests, media-only records, unresolved sources, relays, automated jobs and copies after context compression have separate treatments. A copied branch with the same native input is one occurrence. A repeated request with its own identity can be another occurrence.
- A saved exchange generates a Turn Card. The card library, wisdom cards, mined turn patterns, operational node skills and skill examples are different collections. Do not sum them. Multiple examples may cite one turn. A connection from a turn to a node suggests a relationship. Creation requires separate evidence.
- Measure transcripts with the same word rule as the owner. Each item contributes once to transcript volume, including when watched repeatedly. An exposure has to be a watch, read or listen action. A purchase or playlist addition alone never counts. The native duration and text estimates have their own coverage and method fields.
- Group dates by UTC. Keep entries without a usable date in the total and the undated group. The last activity is a recorded event, not assurance that every remote service is complete through that date.

## Before a refresh

Use the existing registered database. Run locally from the same Second Brain source version that owns it. No background worker, Git publication, external model, mirror, new service or real source release is part of this command.

1. Verify source permission for this person, the active pause state, scope, expected cutoff and storage placement. Prevent concurrent ingestion. Ensure the authenticated export or approved connector inbox has the most recent complete pages. An export, a connector page and an alternate response can refer to the same input.
2. Use a fresh, owner-only directory outside any Git tree. Budget a single retained rollback point, SQLite growth and WAL, temporary space, the small receipt directory and any optional exports together. Plan for the full job. A copy-on-write generation still shares the failure domain of its disk. Never copy a SQLite base without establishing that committed WAL frames are incorporated.
3. Provide a verified quiescent preimage at `$POINT/before.sqlite`. The preimage must have its own inode. The command below compares both hashes, validates the schema and runs SQLite quick check. A nonempty WAL, changed owner or previous receipt stops certification. Never replace a previous point just to get past that check.
4. Put a local JSON object at `$LIBRARY`. Resolve each value to the registered root for the corresponding source. The required keys are `openai_export`, `chatgpt_connector`, `hermes_state`, `pi_session` and `bionic_store`. The reader also checks the owner's configured historical export root. The connector reader requires validated digest-named pages, complete cursor chains and original message IDs. It reports clipped items. The existing NotebookLM, Grok and Windsurf imports are read separately. Check their export inventories and hashes for changes first. Use the native import procedure on new exports before the contribution run.
5. This adapter expects the single-person source inventory with a local Codex state index, the registered owner schema, and the existing owner routines for source, message, turn and card creation. Validate actor mapping before another contributor joins. Never apply a one-person assumption to a shared account.

## Run

Use a private shell, a Python installation compatible with the owner, an absolute path to the reviewed zstd decoder and existing environment values for the locations above. Set `WORK` to a new private run directory and `DB` to the existing owner. Keep each edition's receipts.

```sh
umask 077
mkdir -m 700 "$WORK/origin-checks"
python3 -B contribution_refresh.py --source certify-preimage --db "$DB" --rollback "$POINT"
python3 -B contribution_sources.py --codex-home "$CODEX_HOME" --receipts "$WORK/origin-checks" --decoder "$DECODER"
python3 -B contribution_refresh.py --source codex --codex-home "$CODEX_HOME" --receipts "$WORK/origin-checks" --decoder "$DECODER" --db "$DB" --rollback "$POINT" --report "$WORK/codex.json"
python3 -B contribution_refresh.py --source library --library "$LIBRARY" --db "$DB" --rollback "$POINT" --report "$WORK/library.json"
```

Read both previews. Resolve unexpected lineage changes, stale or missing inputs, or a different actor before adding records. For an authorized refresh repeat the two source commands with `--apply`. One decoder streams at a time. Recovery reads per-source receipts and commits bounded units of work. The same input cannot create two cards. A previously pending prompt can acquire a reply. Existing answered prompts with changed evidence are reported for reconciliation. Originals stay intact.

```sh
python3 -B contribution_derive.py --db "$DB" --rollback "$POINT" --report "$WORK/derived.json"
python3 -B contribution_derive.py --db "$DB" --rollback "$POINT" --report "$WORK/derived.json" --apply
python3 -B contribution_refresh.py --source roles --library "$LIBRARY" --db "$DB" --rollback "$POINT" --report "$WORK/roles.json"
# Check the role breakdown. Apply the same reviewed run to make the classifications available.
python3 -B contribution_refresh.py --source roles --library "$LIBRARY" --db "$DB" --rollback "$POINT" --report "$WORK/roles.json" --apply
python3 -B contribution_metrics.py --db "$DB" --output "$WORK/measures.json"
```

The role step is an append-only native placement review. Its version and both message digests must match. It counts an explicit primary-session Bionic input only if the main reply also matches. Companion, transient and helper activity remains in the owner archive. For Hermes the reader joins compression sessions. System progress, delegation notices, helper tasks, repeated setup greetings across a compression chain and unresolved single CLI jobs stay separate. A USER role may include selected or suggested questions and supplied text. The unit is a recorded exchange on the person's side, not a biometric identity or authorship test.

Notebook history, exported Windsurf chats and the Grok browser export have notebook, session or capture times. Keep these exchanges in the undated group. The original chronological projections are unchanged. For metrics with the role filter use the contribution reader.

The older Codex term counter included browser titles and referenced conversations before the user request on some clients. To correct an earlier edition, use the Codex command with `--source codex-words` and the original receipts. Preview before applying. It verifies the native message hash, reopens only the source prefixes needed to resolve shortened messages, and appends the prior measurement to the owner history before replacing the word count. It keeps the original message, reply and card. Never rewrite a prior source receipt to match a newer reader.

The search unit ingests added or changed card markdown and indexes turns. It retains existing card records whose prior source path is absent. A change that would leave stale chunks stops for owner review. The skills unit refreshes knowledge and skill evidence, turn examples and topics. Routing connects the ecosystem, node skills and agents, then rebuilds the examples and topics with these associations. Registered projections survive by exact ID and document. A preferred Wiki item may differ from the original desktop discovery only when the registration carries both exact bindings.

Lineage uses all owner turns in local lightweight mode with a bounded wisdom selection. A broader existing lineage requires scoped preservation. The optional external progress mirror is disabled with an explicit local-only status. The owner keeps its SQLite heartbeat. The timeline and its activity measures refresh separately. The code counter accepts a desktop project alias only if its target and the file digest match the latest registered manifest. Contract publication, cross-node writes and external retrieval stay off. Generated article sidecars are isolated in the run directory. Database articles and indexes are promoted inside the transaction.

The owner stores a stage receipt in the same transaction as the refreshed tables. A failed stage rolls back. Resume on the same unchanged inputs with the same command. If any source changes, make a fresh run directory and rollback point. Never replay old receipts against a moved source. Compare final indexed, paired and distinct-card counts. Check coverage and the owner reader, including searches after the refresh.

For a project crosswalk pass `--names` with a private JSON list of objects containing a stable `key` and an array of unambiguous `phrases`. Longer phrases win. Ambiguity between two records stops the join. Personal mentions, reply-only associations and title-only associations are disjoint within each project. Across projects they overlap. The optional `--join-refs` output has original owner links. Store it privately. Review the match list and expose only the separately authorized counts and public source links.

Add `--detail` for month-by-platform counts and one row per skill cluster, including its distinct personal exchange and thread counts. `--topics` takes a JSON list of lower-case, reviewed topic labels. It counts each watched, read or listened item once within a topic. Only actual transcript words contribute to topic word totals. The skills listed beside a topic share items with it. Save these optional outputs privately and review the taxonomy before using aggregate values in a shared edition.

## Test locally

```sh
python3 -B -m unittest test_contribution_refresh test_contribution_report test_contribution_derive test_contribution_metrics
```

The tests use invented inputs and temporary databases. Before connecting a new source, verify role filters, stable occurrence identities, shared-branch and replay behavior, receipt limits and recovery from a failed transaction.
