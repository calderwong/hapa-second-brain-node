# Kanban UI Ingress

Last audited: 2026-05-31 14:58 PDT

## Purpose

Second Brain exposes Hapa node and node-capability records that should send the operator back to the owning Overwatch Kanban board when a board exists. This is an ownership ingress, not a promise that every imported source digest or folder has its own dedicated board.

Canonical board UI:

- Overwatch Kanban: `http://127.0.0.1:5181/?project=<project-id>`
- Board configs: `$HAPA_OVERWATCH_KANBAN_ROOT/config/projects`
- Hapa UI audit: `$HAPA_PROTOCOL_ROOT/docs/KANBAN_UI_INGRESS_AUDIT.md`

## Implementation

- `second_brain.py` reads Overwatch project config IDs dynamically and resolves node labels, slugs, source paths, and explicit aliases to a `kanban_project_id`.
- API payloads attach `kanban_project_id` and `kanban_url` to node records, node-capability records, timeline items, and node/capability graph entries where ownership is known.
- `public/app.js` renders an `Open Kanban board` action in node and node-capability detail views.
- `public/node-capability-space.js` renders the same action in the 3D node-capability graph inspector.

## Current Coverage

Validated on 2026-05-31:

- Node records: 109 total, 76 with Kanban ingress.
- Node-capability records: 218 total, 152 with Kanban ingress.
- Node/capability graph entries: 327 total, 228 with Kanban ingress.

Unresolved records are mainly source digests, imported document names, folders, tests, or conceptual node candidates. Add a dedicated Overwatch board and alias only when one becomes an owned Hapa node.

## Refresh And Test

```bash
cd "$HAPA_SECOND_BRAIN_ROOT"
python3 -m py_compile second_brain.py
npm run check
python3 second_brain.py node-capability-skills --limit 500
```

Health-check the target board service:

```bash
curl http://127.0.0.1:5181/health
curl http://127.0.0.1:5181/v1/projects/hapa-app-hapa-second-brain/state
```
