# Teams, routing and automation

Use synthetic teams and mocked responses for all checks.

## 1. Protect unapplied routing edits

**Location** — `frontend/routing.js` task editor and `frontend/app.js` dialog close controls.

**Pain** — A rule edit or skill assignment lives in a separate draft. Closing the editor before applying can lose the change while the project still looks saved.

**Acceptance** — Extend `frontend/routing.test.mjs` to cover Escape and Close after assigning a skill. Keep editing preserves the selection and draft. Discard leaves the original agent unchanged. Applying still requires a current preview.

## 2. Show which assignments changed after a save conflict

**Location** — `frontend/app.js`, `conflict()`.

**Pain** — The dialog warns about losing edits but gives no way to compare local skill versions with the saved team's assignments.

**Acceptance** — Extend `integration/editor.mjs` with two synthetic revisions pinning different versions. Compare shows the agent, skill and both versions without loading either into the editor. A failed comparison keeps the draft and JSON download available. No comparison sends a write.

## 3. Keep the simulation sequence when pausing

**Location** — `frontend/automation.js`, `#team-pause` and `#team-preview`.

**Pain** — A successful pause rebuilds the dialog and clears queued steps, making it hard to repeat the same scenario under the paused policy.

**Acceptance** — In `frontend/automation.test.mjs`, queue two steps and pause. After confirmation, show Paused and retain both steps in order. Clear previous results and simulate only on request using the returned team version. A 409 keeps the sequence and reports the pause as unconfirmed without opening the design conflict dialog.
