# Independent local chat audit

Run from the Second Brain checkout with Python 3.9+ and a trusted local zstd
decoder. Set DB to the existing owner database and INBOX to the directory of
captured ChatGPT pages. Pass each additional export directory with --export.
Use --zip-root for folders directly containing Codex rollout ZIPs.

```sh
python3 -B scripts/test_independent_audit.py
python3 -B scripts/independent_audit.py chatgpt --db "$DB" \
  --export "$HOME/Desktop/hapa-artifacts" --export "$HOME/hapa-turns-ledger" \
  --export "$HOME/Desktop/hapa-og" --inbox "$INBOX"
python3 -B scripts/independent_audit.py codex --db "$DB" \
  --codex "$HOME/.codex" --zip-root "$HOME/Desktop"
```

The command emits aggregate JSON only. Success means the scan returned.
Check unknowns and differences before drawing a conclusion. No source cache,
database copy, network request or application import is needed. Reads use SQLite
mode=ro and query_only, with one short snapshot for ChatGPT and per-chat reads
for Codex to limit WAL retention. A changed data version means the scan spans
multiple database states. A fresh run sees the files available then. Compare
the reported UTC interval and source cutoffs. Missing archives, changed files,
unreadable records and index-only chats limit the claim.

## Reading the counts

* `chat` compares exact native ID sets after resolving the owner's
  `contribution:` namespace. Duplicates are additional rows. A chat can exist
  even if it has no eligible turns. Automated chats stay in this census.
* `raw` compares user and assistant record identities before pairing, including
  context. `user_rows` includes user-role records regardless of eligibility.
  The text check uses UTF-8 SHA-256, retaining case, whitespace and Unicode.
  Ordered text parts are joined with a single LF. This checks the text field.
  Attachments, structured blocks, tool payloads and full JSON fidelity require
  separate evidence. Empty or unavailable text cannot establish body equality.
* `edition` checks a ChatGPT record against its cited local file or page hash.
  The default graph comparison uses the latest export by conversation update
  time, supplemented with selected local page chains. Equal-time conflicting
  versions are flagged. `all_editions` also includes eligible older export
  prompts. The export sort check reproduces the owner's second-resolution
  ordering. Source parent IDs and the selected ancestor path are independent
  checks. Connector intervals give no native branch graph. A clipped record,
  missing status or missing continuation cannot prove full fidelity or completion.
* Codex uses the union of state, JSONL index and parsed session identities.
  Each decoded rollout revision hashes complete original lines. An exact
  event/response mirror is counted once. `derived_item` maps a completed user
  item to the owner's line convention. Conflicting representations are partial.
  Stored local keys and previous-message order are projections. The native
  task ID, phase and branch are separate checks. A stale line can resolve to
  another record, so locator membership alone cannot prove integrity.
* `turn` compares one user anchor per candidate with the stored turn anchors
  within **each** chat. `matched` is the intersection, `missing` and `extra`
  are directional set differences, and `duplicates` counts repeated anchors.
  Invalid anchors remain extras. `equal_once` includes empty sets. Use
  `nonempty_equal_once` for the subset where either side has turns.
  `reply_path_matched` additionally requires the primary assistant and ordered
  assistant references to agree with a source reply path. It does not certify
  reply text. The verifier never falls back to matching by normalized text.
* ChatGPT candidates require visible nonblank user text and a visible
  descendant assistant answer or an observed connector interval with a reply.
  The active branch takes precedence. Alternate paths stay separate. Missing
  statuses are provisional. Codex candidates require a user or realtime voice
  thread and an assistant reply with a final phase or completion event.
  Context, explicit aborts, automation, uncertain origins and unanswered inputs
  are counted outside the eligible set. This cannot authenticate the human
  author or establish completeness of remote, deleted or unavailable history.
