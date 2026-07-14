# Hapa Second Brain Security

## Data Classification

`hapa_second_brain` contains local-first personal knowledge, media history, AI conversation lineage, source artifacts, generated wiki/card records, production telemetry, and durable SQLite databases. Treat the database and imports as private operator data unless Calder explicitly marks a subset as publishable.

## Never Commit

- `hapa_second_brain.db`, backup DBs, WAL/SHM sidecars, and generated SQLite snapshots.
- Raw takeouts, watch histories, reading/listening inventories, Prime Video exports, Spotify/YouTube Music exports, transcript caches, or private source artifacts.
- `.env`, API keys, provider tokens, bearer tokens, local cookies, auth exports, or credential JSON.
- Generated media, screenshots with private content, LoRA datasets, logs, app bundles, and `node_modules`.
- Any AI-chat export or mined turn record that has not been reviewed for private content.

## Publication Boundary

GitHub-safe source should include app code, protocol docs, schemas, tiny anonymized fixtures, UI source, and runbooks. Durable data belongs in the companion `hapa-vault` location and should be referenced through manifests, environment variables, or pointer files.

Recommended environment boundaries:

```bash
export HAPA_SYSTEM_ROOT=/path/to/hapa-system
export HAPA_VAULT_ROOT=/path/to/hapa-vault
export HAPA_SECOND_BRAIN_DB="$HAPA_VAULT_ROOT/memory/second-brain/live/hapa_second_brain.db"
```

## Runtime Safety

- Keep the server bound to `127.0.0.1` unless a reviewed authentication and network exposure plan exists.
- Avoid printing private rows, tokens, or full source text in smoke output.
- Use dry-run commands before live sync/import/enrichment operations when available.
- Back up the database before schema migrations, large imports, or vault relocation.
- Preserve provenance and source IDs when exporting sanitized subsets.

## Pre-Publication Gate

Run these before any public push:

```bash
git status --short
find . -maxdepth 3 -type f \\( -name '.env*' -o -name '*.db' -o -name '*.sqlite' -o -name '*.sqlite-wal' -o -name '*.sqlite-shm' -o -name '*.db-wal' -o -name '*.db-shm' -o -name '*credentials*' -o -name '*secrets*' \\)
python3 second_brain.py smoke --dry-run
npm run check
```

If a credential or private source export was ever committed, rotate the credential, remove the source, and rewrite history before publishing.
