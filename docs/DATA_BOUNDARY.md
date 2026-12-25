# Hapa Second Brain Data Boundary

Generated for the Hapa ecosystem packaging pass.

## Source Root

The publishable node source is the code, docs, UI, and launcher surface under this directory. It should be assembled into:

```text
hapa-system/nodes/memory/hapa-second-brain/
```

## Private Data Root

Durable Second Brain data should live outside the source tree, preferably under:

```text
$HAPA_VAULT_ROOT/databases/second-brain/
```

Recommended layout:

```text
$HAPA_VAULT_ROOT/databases/second-brain/
  live/hapa_second_brain.db
  backups/
  exports/schema.sql
  exports/table-counts.json
  exports/hapa-second-brain-flat-*.md
  exports/hapa-second-brain-flat-*.txt
  exports/*-chunks/

$HAPA_VAULT_ROOT/collections/second-brain/
  articles/
  lora-training/
  source-artifacts/
```

## Runtime Environment

The Python runtime now resolves these variables before falling back to local paths:

```bash
export HAPA_SECOND_BRAIN_DATA_ROOT="$HAPA_VAULT_ROOT/databases/second-brain"
export HAPA_SECOND_BRAIN_DB="$HAPA_SECOND_BRAIN_DATA_ROOT/live/hapa_second_brain.db"
export HAPA_SECOND_BRAIN_ARTICLE_ROOT="$HAPA_VAULT_ROOT/collections/second-brain/articles"
export HAPA_SECOND_BRAIN_LORA_ROOT="$HAPA_VAULT_ROOT/collections/second-brain/lora-training"
export HAPA_SECOND_BRAIN_EXPORT_ROOT="$HAPA_SECOND_BRAIN_DATA_ROOT/exports"
```

If those variables are unset, the app keeps using the current local files so existing launchers keep working.

## What goes to GitHub

The rule for each kind of data is [`.hapa/sync.json`](../.hapa/sync.json), and the sync reads it. Nobody is asked each time.
There are three kinds. Code and documentation always sync. What this copy collected stays. Turns about building Hapa and demo
states may go out as a snapshot: cleaned, shortened, and not after every change. The first example of such a snapshot is the
[Character Sheet](https://github.com/calderwong/hapa-character-sheet), built from this database without its conversations.

Always syncs:

- `second_brain.py`
- `public/` source files, excluding `public/generated/`
- `desktop/`
- `docs/`
- `README.md`, `AGENTS.md`, `SECURITY.md`
- `hapa-node.json`
- `package.json`, `package-lock.json`

Stays here:

- `hapa_second_brain.db`
- `*.db-wal`, `*.db-shm`
- `hapa_second_brain.before-*.db`
- `wiki_articles/`
- `lora_training/`
- `second_brain_manifest.json`
- `tmp/`
- `public/generated/`

## Migration Gate

Before moving any live data:

1. Stop the Python server and Electron app.
2. Back up `hapa_second_brain.db`.
3. Copy, do not move, live DB and generated data into the vault root.
4. Run `PRAGMA quick_check;` on the copied DB.
5. Launch with `HAPA_SECOND_BRAIN_DB` pointing at the copy.
6. Run `npm run check`, `python3 second_brain.py health`, and `python3 second_brain.py smoke --dry-run`.
7. Only after verification, replace source-root data with ignored local config, symlinks, or pointer manifests.
