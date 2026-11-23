# Hapa Harness source capture

Prototype owner route `harness_capture.py`, contract `hapa.harness-capture/v1`.
Reuses the existing Second Brain database anchor, bounded private-file loader,
read-only/dry-run transactions, SQLite deadline and JSON integrity helpers.
It does not rewrite character layers, agent notes or canonical lore. New capture
evidence is stored in one append-only table in the existing owner DB on explicit
append/apply only. No new memory product/database, worker or sync is created.

Commands: `capabilities`, `head`, `append`, `lookup`, `read`. CLI uses
`--access-file`, `--db`, `--request FILE|-`, `--apply` or default dry-run.
Append requires operation_id (same as event ID), expected_sequence,
expected_digest, exact event_json UTF-8 string and event_sha256. The binding
chooses the namespace; payloads cannot choose another owner or override the
authenticated receipt. Host submission and attributed source claims remain
distinct. No claim of cryptographic human identity or protection against a
same-UID attacker is made. This CLI is for the trusted host, not a model tool.

Binding fields are exact: contract=`hapa.harness-capture-access/v1`, epoch,
principal_id, trust_domain_id, namespace_id, owner_avatar_id, producer_kind
(fixture/native/human/imported), harness_id, harness_revision, executor_node_id,
permissions={read,append}, max_capture_bytes. Mode0600 same-UID regular file is
required. A character/Writer access binding never authorizes capture. Read and
append permission are rechecked each invocation; no credential enters output.
No live binding has been provisioned by this implementation pass.

One namespace belongs to one authenticated principal/domain/Avatar. Receipt
lookup returns the original operation receipt; identical append retries do the
same even after later writes. Changed input conflicts. New appends compare both
head sequence and digest within BEGIN IMMEDIATE. Preserve the exact prepared
request across an uncertain acknowledgment; look up its operation before retry.
Source commitment and subscriber acknowledgment are separate; this route never
delivers to Overwind and returns not_dispatched for that field.

Receipt hashes cover owner timestamp, origin, event digest, parent, sequence and
operation. Exact event bytes are retained once per occurrence. Update/delete
guards and selected receipt/parent verification fail closed. Corrections are new
source events; semantic memory projections, migration, shared namespace reads,
role policy and source-to-memory promotion are still separate unfinished work.

Process and storage qualification: single Python process, no children/network,
no retries/timers/GUI. SQLite lock3s, statement deadline10s; transport≤256KiB,
event≤128KiB, output≤512KiB checked before commit. Namespace logical accounting
includes each event/receipt plus1KiB overhead and enforces its configured cap
(4KiB–64MiB) under the writer transaction. This is not a whole-owner physical
DB/WAL quota; production shared storage reservations remain a Harness release
obligation. No media or live DB backup is copied by these tests.

Qualification uses disposable existing-owner-schema DBs only, concurrency one,
≤32MiB aggregate DB/journal/temp working set, expected<10s for12 finite tests,
no overall user deadline and no implicit retry. Cleanup owns each temporary
directory. Exact retries after two reconnects, CAS conflict, tamper guards,
provenance spoofing, private bindings and precommit rollback are covered.
Run `/usr/bin/python3 -E -s -B -m unittest test_harness_capture -v`.
