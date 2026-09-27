# Second Brain local service recovery

2026-09-26 · existing owner recovery, not a new service or uptime guarantee.

## Incident and observed cause

The note API refused a connection before dispatch. On inspection no process
served Second Brain and nothing listened on `127.0.0.1:8767`. This was a missing
listener, not an HTTP authentication or annotation-validation error. Source
inspection shows `desktop/main.cjs` owns the Python child, quits when all windows
close, and kills that child before quitting. This couples API availability to
the desktop app when it launches the server. Available logs did **not** prove
why the earlier process exited; a desktop close is a possible mechanism, not
an established historical cause.

Calder explicitly requested restoration. One standalone instance of the
existing Python server was started against the verified existing database,
bound only to loopback. Health, capabilities, exact article retrieval and the
populated browser UI were verified. A pending Linden note was reconciled once
through its owner API and independently read back; its original failed-attempt
evidence remains intact. This is not a full application smoke pass or security
upgrade, and no import, mirror, export or corpus worker was resumed.

## Bounded operator path

1. Confirm startup authority and current stop/privacy/permission gates. Resolve
   the intended checkout and configured data root; do not guess a replacement.
2. Inspect the listener/process. If already serving the correct owner, reuse it.
   A refused connection differs from a slow/unknown mutation response. Never
   amplify an unknown state by starting duplicate servers or replaying writes.
3. Verify the intended DB already exists and is nonempty. `serve` can invoke a
   build when the DB is absent; do not allow that accidental side effect.
4. Use the existing server directly from this root, with explicit loopback:

   ```sh
   # Default local DB only; use the verified configured path when overridden.
   test -s hapa_second_brain.db && python3 -B -u second_brain.py serve --host 127.0.0.1 --port 8767
   ```

5. Read `/api/health`; verify owner/root/data identity, not just status 200.
   Read capabilities and one known exact article, then check the UI. Retain
   the live terminal/session handle and process identity privately for cleanup.
6. To stop, interrupt that owned server handle, or verify the exact listener
   PID/command before signaling it. Verify port closure; never kill all Python.

The command is a foreground server and remains tied to its launch session/host.
Closing its browser tab does not stop it; ending the process/session or rebooting
can. No login agent, watchdog, periodic restart or automatic retry is installed.
Long-lived supervised startup is separate work requiring explicit scope.

## Process and data boundary

Reviewed topology: tool-owned shell → one existing Python server; its standard
request handler creates request threads, not importer/model/child processes.
The incident launch used an allowlisted OS environment and the existing default
data location. Do not copy that environment policy blindly if a deployment has
explicit DB/auth configuration: preserve required verified settings, not secrets
in logs. No package install or new launcher was required.

Legacy API routes remain legacy; private context-pack configuration is not
enabled merely by restarting. Do not expose the bind, weaken permissions or
release owner-delivery holds to make a probe pass. For meaningful code changes,
use the owner's normal verification gates; this incident only restored the
existing service and documented its lifecycle.
