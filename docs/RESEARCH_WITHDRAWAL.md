# Explicit research projection withdrawal

Owner CLI `research_withdrawal.py`, contract `hapa.research-withdrawal/v1`.
This narrowly withdraws one existing Dreamer-owned research article from the
current article/FTS view. It does not delete revision history, erase raw sources,
withdraw external mirrors or grant access to retained restricted content.

An explicit <=8KiB manifest identifies original article ID/slug/revision/body
hash, source-root/path, delivery run, requester, reason and request time. The
prepared `dossier.md` contains the exact generated notice. Use the existing DB:
`python3 -E -s -B research_withdrawal.py --source-root DIR --manifest FILE --db DB --check`
then explicit `--apply`, then separate `--check`. Default invocation is dry-run.
No schema build, native workers, network, media or children are started.

The owner checks exact current projection integrity, source binding and retained
original revision in one transaction. It replaces the current title/body/FTS
with an attributed notice and appends one immutable notice revision. A different
current revision or decision refuses. Repeating the identical request is a no-op;
readback verifies the article and exact search fields. The new manager identity
causes ordinary protocol_catalog sync to refuse republishing the original packet.
There is no automatic reinstatement or deletion command.

The original body remains in owner revision history and the original delivery
packet. This is current-projection withdrawal, not privacy erasure. Operational
IDs, reason and attribution remain visible. Reasons must not copy restricted text.

Limits: one existing article, <=256KiB each original body/metadata, <=8KiB request
and notice; existing SQLite busy3s/query15s bound, no global FTS rebuild or DB copy.
Selected growth is one small notice revision plus affected SQLite/FTS/journal
pages. Whole-owner aggregate quota enforcement remains unqualified; no quota
increase or missing-drive fallback is introduced. Prior state already exists in
immutable native history; source rollback is Git. No restoration work is added.

Qualification: `python3 -B -m unittest test_research_withdrawal` uses only a
synthetic in-memory owner. Dreamer's integration fixture executes this actual CLI
with an isolated database, retained budgets and two lost-acknowledgement seams.
No actual user dossier is withdrawn merely to qualify this feature.
