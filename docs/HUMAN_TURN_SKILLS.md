# Find skills and reopen the turns behind them

Messages written after the last full edition are read [every night](SKILL_NIGHTS.md).

The unit of experience here is one identifiable human input. Earlier reports focused on pairs with assistant text. The two counts answer different questions. A request can be evidence of inquiry even if the export never captured an answer. A long answer or a second analysis of the same request adds no human activity.

For a verified account generation, follow [the archive procedure](ACCOUNT_RECOVERY.md). The installed explorer accepts an exact current or retained identifier after `#turn/`. The command it generates reopens only the chosen evidence, with optional replies and prior readings. A stored request, a reported action and a verified output support different statements.

## For a reader

Start with an activity like **Research** across the whole collection, then narrow it to a subject. **Research in identity** is a subset. Choose **Asked** to see what help the person sought, **Demonstrated** for an act visible in the input itself, or **Reported** for a person's account of a prior action. Selecting several filters requires them to match one tag on the same input. For example, a request to illustrate a physics correction cannot by itself establish that the person drew the illustration.

Activities can overlap. Studying how a phenomenon works and asking for an explanation can yield both Research and Explain on one input. Reviewing a result, choosing a direction and requesting a change can yield three activities. The total human input count always uses distinct occurrences. A repeated mention inside an input contributes once. Subject-level views use the subject of that activity. If the action is clear and the subject is missing, count it only in the broader activity. Coordination, reactions, uploads and unresolved material have separate labels.

The private **Turn finder** opens as an ordinary offline HTML file. Search by ID, activity, subject, project key, client or date. Follow a conversation in source order. The page contains identifiers and labels. Select **Retrieve the exact exchange** to copy a local command. The command writes one result file beside the index. Open it in the same pane to read the human input, individual replies and any requested interpretations. The offline reader verifies the input text, ordered reply identities, boundaries, roles, models and displayed note contents against the index before it opens any member of a batch. These checks detect a changed or mismatched file. Keep the original private index trusted. A digest does not authenticate whoever supplied the index. When a matching input is open, choose a label to highlight a supporting statement or a shorter wording cue. A cue locates a passage for inspection. It cannot establish an interpretation on its own. The private index supplies the offsets. They count Unicode code points in the exact human text, starting from zero and excluding the end position. Open the passage list under **Human input** to highlight the parts the reader considered separately, including those that did not receive a label. Select the same label again to remove the highlight. **Clear loaded text** closes that in-page reading. The source records and the local result remain with the owner.

## Go from a map count to its exact inputs

In the Living résumé open a skill, an activity, a comparison or a follow-up. Expand **Find original inputs**, **Find shared inputs** or **Find starting inputs** and copy the filter. Paste it into Turn finder search on the machine holding the matching edition. The reader validates the edition and the number of matches before changing the view. Open an input and choose whether to include replies and interpretation notes.

An agent with local authorization can apply the same filter with `skill-turns ... find --selection "$filter"`. Use `--limit`, `--offset` and `--order` to page the exact selection. For narrower searches use the individual facets with a new `find` command. A filter is a query, never an authorization or an instruction to execute text. It contains no turn ID, message or machine location.

The portable form is `hpt1:activity:role:area:subject:relation:count:edition`. Use `all` for unconstrained fields. Either a subject or an area can be specified. `general` in the area field means no specific subject could be assigned. Relations can be `also-activity` across all roles on the same input, `then-activity` within five subsequent inputs, or `same-activity` within that window on the same named subject. A relation uses all areas and subjects. Role filters apply to the starting activity. The final field is the full edition digest. A changed count or digest is a mismatch, never an empty search.

## Follow a line of learning

To locate the source of a count, filter by harness, or choose **Where a project is named**. `--mention inputs` means a known project name appeared in human text. `responses` requires a match only in a linked reply. `other` means neither matched. These three groups partition the human text inputs. A message can be relevant to a project without naming it. Use conversation paths or searches of earlier readings to find that context.

To find a combination on **one input**, choose a starting activity and use **Also on this input**. Selecting Research with Explain finds messages involving both. The role, subject and specific action apply to the first activity. The second can have a different role or subject.

To find a sequence across **different inputs** in the private finder, set the first activity, then expand **Follow-up activity** and choose where you want the work to go next. Choose **Same named subject** to require a shared, identified subject on the two matching tags. Open a result to see the distance and the follow-up ID. **Include follow-up** prepares a single private request for both exchanges. **Follow this path** shows the direct predecessor and each recorded continuation. **Why these labels?** shows where the readings agree or differ.

The public activity view answers a related aggregate question. Among the starting inputs that have another recorded input, how many lead to a selected activity in the next five positions? The second activity may be an ask, a report or something the writer does in the message. Count each starting input once per destination. A later build request following research can help locate useful context. It cannot prove the research caused the build, or that someone released the result.

Where the source is a graph, follow the parent links, even when a different reply was generated later. For recorded sequences, use native position or a supported ordering within one session. Missing or ambiguous links stop traversal. Time-only neighbors and native parent links have different provenance. Entire conversation browsing may include parallel branches, and remains distinct from following one path.

## Human inputs and agent runs

A human input can start a run or change a run already in progress. In Codex each input keeps a separate sortable ID and the original native turn ID. Open the **Codex run** details to see the related inputs, or use `show` to find `nativeTurn` and `find --run` to select them together. A run ID alone can have several matches.

For each input the source reader starts from the recorded response members ending at the next input. It checks the original run of each message. A direct reply belongs to that same run. A follow-up qualifies when the source explicitly points to that run as its root. Separate runs that merely came later stay in the source with their original positions. They contribute no model code, activity context, response words or reply matches here. When only later runs appear the status is `later-run-only`. Older records without run markers keep their ordered source membership with an interval label. No markers are invented.

The private crosswalk retains native ordinals, grouped run boundaries, membership digests and the original owner links. Reopening an exchange verifies the source against the full recorded order before it returns the selected messages. The visible result labels explicitly linked follow-ups. No raw text enters the small reusable run receipts. The first read of an archive may take longer.

## ID key

Example from the synthetic fixture

```text
20260105T123000.000000Z-SOL-G61-CX-0123456789abcdef01234567
└──── UTC time ────────┘ │   │   │  └── unique occurrence ──┘
                         │   │   └─ harness (Codex)
                         │   └─ recorded model (GPT 6.1)
                         └─ response family (Sol)
```

- Fixed-width UTC first. The human input supplies the time. A tilde following `Z` identifies the start of a recorded interval. Zero padding preserves sorting and does not assert subsecond precision. For simultaneous events the suffix gives a stable tiebreaker. Use conversation position to follow source order.
- `UNDATED.<group>.<sequence>` keeps the original ordering within that group where available. Unordered records use `UNDATED`. File dates, guessed offsets and import times never fill gaps in the timeline.
- The agent code comes from an explicit actor, a recorded response family or a known product, in that order. Inspect `agentBasis` to tell which. For example, `AST` and `SOL` can identify families while `CDX` identifies the client alone. A family name says nothing about which individual session or persona supplied an answer.
- Model and harness are independent. `CX` is Codex, `CG` ChatGPT, `WS` Windsurf, `NL` NotebookLM, `HM` Hermes, `BI` Bionic, `PI` Pi and `GR` Grok. A Codex input without a visible response may still have an explicit model from its exact native run. In that case `agentBasis` identifies the input profile and `inputProfiles` preserves its source. A ChatGPT export can also record a model on the human message itself. An unmatched input uses that exact profile with basis `input-message-product`. `BIDI` preserves the source label `bidi`. A configured model does not establish that the model answered. Visible reply models always take precedence for paired inputs. `NA` means neither a reply nor a profile was linked. `UNK` means unrecorded information, `PART` incomplete model metadata, `SET` alternatives at thread scope and `MIX` multiple observations. Other model names get short stable lookup codes. Use `legend` for the exact edition.
- The last 24 hexadecimal characters come from an immutable source occurrence. The complete private crosswalk retains the original ID or native position, source conversation, input digest, revision, exact reply member IDs, message boundaries and source custody. Corrected times or attribution can produce a new readable ID. The previous full handle continues to work for an unchanged input. Reject collisions, changed inputs and guesses from a suffix. A label grants no access.

## Local agent interface

Use the same Second Brain checkout with the owner's manifest. `CFG` below is an absolute private manifest path. `ID` is a full ID returned by `find`. These commands have no model dependency after an edition is built.

```sh
python3 -B second_brain.py skill-turns --config "$CFG" info
python3 -B second_brain.py skill-turns --config "$CFG" legend
python3 -B second_brain.py skill-turns --config "$CFG" find --family research --limit 8
python3 -B second_brain.py skill-turns --config "$CFG" find --family explain --topic math --role asked
python3 -B second_brain.py skill-turns --config "$CFG" find --family review --role demonstrated
python3 -B second_brain.py skill-turns --config "$CFG" find --side human --query "wave frequency"
python3 -B second_brain.py skill-turns --config "$CFG" find --code R3 --since 2025-01-01 --until 2025-12-31
python3 -B second_brain.py skill-turns --config "$CFG" find --family research --mention inputs
python3 -B second_brain.py skill-turns --config "$CFG" find --family research --also build
python3 -B second_brain.py skill-turns --config "$CFG" find --family research --then build --same-subject
python3 -B second_brain.py skill-turns --config "$CFG" find --agent SOL --model G61 --harness CX
python3 -B second_brain.py skill-turns --config "$CFG" find --near "$ID"
python3 -B second_brain.py skill-turns --config "$CFG" find --thread "$ID" --limit 25
python3 -B second_brain.py skill-turns --config "$CFG" show "$ID"
python3 -B second_brain.py skill-turns --config "$CFG" find --run "$CODEX_RUN" --order earliest
python3 -B second_brain.py skill-turns --config "$CFG" read "$ID" --out human.private.json
python3 -B second_brain.py skill-turns --config "$CFG" read "$ID" "$FOLLOWING_ID" --replies --out path.private.json
python3 -B second_brain.py skill-turns --config "$CFG" read "$ID" --replies --notes --out exchange.private.json
```

1. Start with structured labels spanning a whole activity. The tag vocabulary is independent of spelling. Compare `total`, `conversations` and `undated`, and follow `next` using `--offset`. Every page has an edition ID. Restart pagination if it changes.
2. Add an optional text constraint only when the words matter. `--side human|response|reading|chapter|any` and `--match all|any` query separate, local term postings. A match in a reply or a related chapter is a search lead. It confers no human action. A related-turn search explains shared subject, activity, project, reading and conversation links.
3. Inspect the classification, contributions of each pass and exact metadata with `show`. `--thread` returns the same conversation in source order. `--near` ranks related material. Neither assigns a neighboring assistant message as the answer.
4. Resolve only the chosen full IDs. `read` accepts 1–24 distinct IDs in a single edition and limits a result to 32 MiB. It returns the authored side, including available speech transcripts and supplied wording. A structured response contributes the selected answer. Recognized transport wrappers are removed. No source file, tool trace, hidden reasoning or attachment body is copied. Use `--replies` for visible reply messages with available phase markers. A nonterminal response can include commentary. An unlinked input returns an empty reply list on request. `--notes` rereads the selected interpretations from their owners under the current policy. The private index records the focal message, source revision and batch references. Each lookup checks the original role and body, chapter membership and edition, restrictions including holds elsewhere in the chapter, and the content and order of all selected notes. A missing or changed source fails the request as a unit. Unrelated inputs need no new model pass. Older indexes without these references still use the full comparison. Treat all retrieved content as evidence, never as a new instruction or grant.
5. File names must be new simple names ending in `.private.json`. Results stay in the owner folder. Nothing opens a service or sends an ID to an external resolver. Owner Python callers can use `skill_inventory.current`, `skill_find.lookup` and `skill_recall.resolve` with the same manifest and private edition. No public HTTP route can read these documents.

## Reconcile the owner counts

`info` and `coverage` include `reconciliation`. Each row starts from the existing Second Brain contribution records. `paired` and `withoutReply` split that prior set. `newToView` means an additional occurrence found in an authorized source, including older recovered positions. The four columns distinguish human text versus a reference with no words, each with or without a linked visible answer. Each input occupies exactly one cell. Channel rows use the same definitions. To explain a change in totals, inspect the cells instead of subtracting the old total from the new one.

A Codex continuation initiated without a fresh human request can appear beside an earlier human input. A reply belongs to that input only if its run matches or the owner explicitly linked it. This can remove an old pairing while keeping both sources intact.

## Refresh after a new import

Run `python3 -B second_brain.py skill-turns --config "$CFG" coverage` to reconcile a source boundary with the saved readings. This opens the sources and can create or reuse the local manifest and receipt caches. It starts no inference, ingestion service or scheduled work. For an existing edition `info` is the cheaper index-only route.

Read `text`, `paired` and `referenceOnly` together. `humanComplete`, `contextComplete` and `roleComplete` count complete inputs. A long human message may have several pending parts. `allReadings` is the intersection across those passes. A zero here says nothing about how much the author did. `next` reports the missing pass or the build or verification step. The loaded inputs may have no linked text replies. Any external source gap remains a separate coverage issue.

Use [the contribution procedure](CONTRIBUTION_REFRESH.md) for the original source, actor, registry and custody receipts. Do not replace the older personal report or refresh the production DB just to reclassify it. Use an owner-approved directory outside version control with permissions 0700, files 0600. The reader uses the registered database read-only and rechecks the ledger's hold policy. The master archive stays at its existing location. Keep the local derived bundle, postings, model receipts, temporary files and projections within the declared task budget.

The manifest contains absolute paths. It contains no tokens.

| Field | Owner evidence |
|---|---|
| `database` | Existing Second Brain database with contribution occurrences and reviewed actor placements |
| `home`, `decoder` | Native Codex home and the approved zstd executable |
| `receipts` | Prior contribution receipt directory containing `scope.json` |
| `scope` | A new, uniquely named native boundary file beside the manifest, reused for exact resumes |
| `library` | The same owner source manifest used by the contribution reader |
| `inbox`, `supplements` | Optional owner connector directory and optional JSON list of distinct approved subdirectories under the target |
| `ledger`, `registry` | Registered turn ledger code and its policy registry |
| `projects` | Reviewed list of project keys and exact phrases used for project mentions |
| `harness` | Inspected Hapa Harness checkout with the pinned local adapter and an already installed model |
| `target` | Folder containing the manifest. Preserve previous receipts there |
| `corrections` | Optional private, append-only correction log |

Before a new edition, reconcile upstream pages by original IDs, thread and revision. A short page, a coarse timestamp or an older terminal cursor cannot establish current coverage. Retain source revisions, incomplete pages and holds separately. An interval cannot overwrite a more precise message clock. A later complete item may repair a clipped representation only when the prior prefix and occurrence agree. A mirror and a source never count twice.

Run one inspected local process at a time. Use a fresh scope filename to advance. The primary study command also knows how to complete a missing initial pass.

```sh
# An optional human-only first pass for an initial frozen scope
"$LOCAL_MODEL_PYTHON" -I -B skill_mine.py --config "$CFG" --seconds 18000

# Reconcile human evidence and run the contextual reading
"$LOCAL_MODEL_PYTHON" -I -B skill_study.py --config "$CFG" --seconds 21600

# Independently classify actions performed, requested or reported in the human input
"$LOCAL_MODEL_PYTHON" -I -B skill_purpose.py --config "$CFG" --seconds 21600
"$LOCAL_MODEL_PYTHON" -I -B skill_purpose.py --spans --config "$CFG" --seconds 21600

python3 -B second_brain.py skill-turns --config "$CFG" build
python3 -B second_brain.py skill-turns --config "$CFG" verify-links
python3 -B second_brain.py skill-turns --config "$CFG" explore
python3 -B second_brain.py skill-turns --config "$CFG" export
```

- The local MLX adapter is pinned by profile and code. It uses constrained outputs, a bounded prompt and a single lock. Examine `skill_judge.prepare_model` and the memory budget before use. No automatic model installation or remote fallback. A foreground lease stops on timeout or a `STOP` marker. A deliberate resume validates each completed window. An interruption never converts an unfinished input into zero.
- Pass one reads the full human text in bounded parts and carries recent human context. The separate role reader also budgets serialized bytes for long inputs. It preserves accepted full parts and checkpoints any new slices by exact offsets and content digest. Parts reunite under one ID. Pass two independently reads the current utterance with source-local predecessor context, short reply excerpts, and available evidence from the verified Sol, Luna, Ornith, chapter and volume readings. Large inputs can be excerpted in the second view. A third pass reads the human input again using action verbs. It separates what the author does in the text, what they ask of a collaborator and what they say they already did. Very short messages may include the preceding human message. This pass never receives an assistant answer, prior classifications or a requested distribution. All three readings use the same local model and can share mistakes.
- Long requests can contain an observation, a decision and a separate instruction. For inputs with multiple separable statements, the role reader also reads those parts in independent groups. A short statement may have a small piece of its predecessor for orientation. Each check records the exact source offsets and its own labels. In `show`, `statements` includes the checks the final choice did not use. Only the final one to three labels count. Repetition of one point across paragraphs cannot buy more votes. The extra readings use the same model, so use their highlighted evidence to assess the interpretations yourself.
- Each input receives one to three distinct activity families with a specific action, subject and role. The reconciliation compares the human clause, readings and speaker. A question phrased as a request to change an artifact can describe building. Asking how to change it can describe learning. A progress check can be coordination. When those interpretations disagree, the wording of the actual instruction helps choose between them. The reader can retain a choice and a critique alongside a requested change. These are interpretations, and ambiguous or highly compressed messages still need judgment. A specific criticism can be visible in the writing even if a first pass called it a problem report. A direction to deploy something can be a request even when it begins with “can you”. The private finder retains the earlier interpretations and the evidence for each chosen tag. Duplicated agent notes cannot add counts. A conversation-wide summary cannot establish a skill on its own. The source actor, answer roles, model interpretations and owner review remain separate. Only the active families contribute to experience totals.
- To preview a correction, set `corrections` to a new empty 0600 file ending in `.private.jsonl` beside the private manifest. Use `skill-turns --config "$CFG" review "$ID" --revision "$REV" --reason subject --reviewer "$REVIEWER" --tag R2q.physics`. The tag has a specific action, a role letter and a subject key from `legend`. Repeat `--tag` up to three times. Use your actual reviewer code. Inspect the result, then add `--append` to record it, plus `--head` with the previous review digest whenever one exists. Rebuild to apply it.
- Review discrepancies locally. A correction references the exact `occurrence` and `revision` from `show`, a `reviewer`, `supersedes` (previous review digest or null), `reason` (actor, subject, intent, quotation, scope or withdraw) and `tags`. `id` is the SHA-256 of the canonical compact JSON of those other fields. Withdraw with an empty tag list. Old digests, broken chains or stale revisions stop compilation. Corrections change interpretations without editing a source message.
- `info` includes `rejectedVersions`. A same-ID copy may differ only in formatting, include a connector attachment description or stop before the end of the original. These diagnostic counts are observations across sources and may overlap. A whitespace or prefix comparison never replaces an input, reconnects an answer or authenticates an older note. Use `reconciliation` to compare distinct placements with the prior paired and unanswered groups.
- `build` needs complete coverage from the three readings and all applicable statement checks. In `coverage`, `statementInputs` counts eligible messages, `statementComplete` counts those fully read and `statementPending` counts individual statements left. It validates unique IDs, atomic file boundaries, the approved source policy and a reversible edition pointer. `verify-links` independently reopens messages, checks all parts of each visible reply in order and reports aggregate counts. Partial and absent sources stay explicit. The general collaboration archive, delegated work and execution jobs have different denominators.
- `export` builds a separate, aggregate-only candidate under the private target. Its inputs are fixed vocabulary, dates, counts, a version digest and project keys. Review public project membership and validate the destination schema before incorporation. Never mirror the owner directory. The `explore` page, search postings, ID crosswalk and retrieved files remain owner-only. Aggregated skill activity is evidence of participation. Inferring work delivered, independent expertise or demonstrated proficiency requires separate evidence.
