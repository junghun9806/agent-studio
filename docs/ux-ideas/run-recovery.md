# Run recovery

Use synthetic projects and mocked responses for all acceptance checks.

## 1. Restore a simulation draft after a save conflict

**Location** — `frontend/app.js` (`runDialog`, `#execute`) and `integration/editor.mjs`.

**Pain** — A save conflict replaces the run dialog. The design survives, but the operator loses the prepared simulation.

**Acceptance** — Trigger a 409 during Save and Run from a blocked run retry. “Return to simulation” restores the path, input, routing choices and retry reference in memory. The design stays dirty. No run request fires until the user explicitly submits and the version check succeeds.

## 2. Confirm before replacing local edits

**Location** — `frontend/app.js` (`conflict`, `#reload`) and `integration/editor.mjs`.

**Pain** — The primary action opens the latest version in one click, bypassing the usual discard confirmation.

**Acceptance** — Focus “Keep editing” by default. Keep JSON download available. With an unsaved role edit, canceling the discard prompt preserves the edit and conflict dialog. Confirming loads the latest version without writing over it.

## 3. Show whether a pause took effect

**Location** — `frontend/automation.js` (`policyDialog`, `#team-pause`) and `frontend/automation.test.mjs`.

**Pain** — A stale policy error leaves the old status visible. A successful pause rebuilds the form and clears pending edits.

**Acceptance** — Show “Pausing…” while pending and prevent duplicate clicks. Send only the saved policy with its version and pause flag. Preserve unsaved form values separately. On 409, show “Pause unconfirmed” and offer a status refresh without retrying or opening the design conflict dialog. Show “Paused” only after server confirmation. Retain project version and authorization checks.
