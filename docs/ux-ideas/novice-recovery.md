# First-time editor recovery

Use synthetic projects and mocked automation responses for all checks.

## 1. Offer Save and continue when switching projects

**Location** — `frontend/app.js`, `library()`, `discard()` and the import handler.

**Pain** — Opening an example with unsaved edits offers only discard or cancel. A beginner must leave the library and find Save.

**Acceptance** — In `tests/e2e/test_browser.py`, try New, Open, an example and JSON import with a dirty design. Cancel keeps edits. Save and continue switches only after a successful save. A failed save keeps the draft open. Explicit discard remains available.

## 2. Make Keep editing the default after a save conflict

**Location** — `frontend/app.js`, `conflict()`.

**Pain** — The primary button opens the latest version and discards the local draft in one click.

**Acceptance** — Extend the two-tab conflict test in `tests/e2e/test_browser.py`. Enter on the initially focused Keep editing button preserves the dirty draft. Download JSON copy includes local edits. Opening the latest version requires explicit discard confirmation and leaves the winning revision untouched.

## 3. Preserve policy edits when pausing automation

**Location** — `frontend/automation.js`, `#team-pause` and `put()`.

**Pain** — Pause submits the saved policy and redraws the form, silently clearing pending settings.

**Acceptance** — In `frontend/automation.test.mjs`, edit a limit and pause. Only the saved policy’s pause flag changes in the versioned request. On success, show Paused and retain the unsaved limit for explicit saving. On 409, retain the draft, report that the pause was unconfirmed and avoid automatic retries or the design conflict dialog.
