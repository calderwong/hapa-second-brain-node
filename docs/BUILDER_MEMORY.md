# Canonical Builder Mind projection

`builder_memory.py` is a host-only adapter over `avatar_memory.py` in this
existing Second Brain database. It does not create a second memory store or
change Builder's ownership of Avatar identity and visual assets. Exact Avatar,
namespace, trust domain, private local binding and current full author view are
required. Partial/participant/excluded views cannot replace a whole Mind.

The finite CLI supports `snapshot` and `replace`, with JSON on stdin and explicit
`--db` and `--access-file`. Snapshot takes `namespace_id` and `avatar_id`.
Replace additionally takes `operation_id`, `expected_revision` (sequence/digest),
`mind`, and an ISO `occurred_at`. Requests/outputs allow 8 MiB plus 256 KiB control
overhead, at most 2,000 current records; individual assertions remain bounded by
the existing Avatar contract. No network, model, subprocess or retry is started.

Snapshot reconstructs the source-preserving Builder projection from current
readable records. Tombstones stay absent. Replacement appends only changed
assertions, preserving source IDs, prior history and explicit private/shared
policy; hard canon still requires its separate grant. Removing a record appends
a tombstone. Reintroducing it requires the existing explicit restore protocol.
Array order is a layout receipt, not a rewrite of unchanged canon. The immutable
`avatar_builder_memory_receipts` table retains only IDs/pointers/digests and
operation attribution, not another full corpus. Receipts are capped at 256 KiB
each and 16 MiB per namespace in addition to the existing assertion quota.

All changes and the idempotent receipt commit in one existing owner transaction.
Any CAS, privacy, canon, integrity or quota failure rolls the entire change back.
Exact lost-ack replay returns the original receipt. Authorship follows the private
host binding: current Builder UI/CLI submissions do not authenticate the original
human/model author, so the deployed binding preserves unknown imported authorship.
An application route, Avatar identity or model output cannot supply a grant.

Builder visual persistence is a separate owner transaction. A canonical receipt
does not claim the visual save, subscriber delivery or human acceptance. The
Builder adapter holds uncertain outcomes and never auto-retries. Re-read the
owner before resolving a held edit.

Validation: seven owner tests cover projection/replay, source IDs/reordering,
atomic rollback after an earlier ordinary edit when canon is denied, tombstone
resurrection refusal, partial-view/duplicate-identity refusal, and split values.
The Builder integration suite runs its actual finite Python process against a
disposable existing-schema owner database. Live Red cutover on 2026-11-23 changed
only Mind's edit timestamp (head1085→1086); semantic contents were hash-equal.
This is bounded technical evidence, not full Hapa Harness release acceptance.

Reused owner: Avatar memory and the existing source-backed import. Learning:
layout identity must be separate from canon content; ordinary UI draft unioning
can revive tombstoned assertions and must not merge across canonical revisions.
