# Canvas and keyboard UX

Use synthetic projects and mocked policy responses for these checks.

## 1. Save and keep typing

**Location** — `frontend/app.js` (`document.onkeydown`, `save`). Extend `tests/e2e/test_browser.py`.

**Pain** — Ctrl/Cmd+S blurs the active field. Someone editing a role has to find their place again, and subsequent keystrokes can trigger canvas commands.

**Acceptance** — Save the current text once. After success, restore the field and selection if the user has not moved focus. Typing F edits the role without fitting the canvas. A failed save keeps the draft and leaves any conflict dialog in control.

## 2. Make keeping edits the default on conflict

**Location** — `frontend/app.js` (`conflict`). Extend the two-tab conflict test in `tests/e2e/test_browser.py`.

**Pain** — The primary button immediately loads the latest version, discarding the local draft.

**Acceptance** — Focus “Keep editing” on a 409. Enter or Escape returns to the draft with undo intact. Keep JSON export available. Require explicit discard confirmation before reloading. Cancel preserves local edits and the winning server revision.

## 3. Preserve policy drafts through Pause and Resume

**Location** — `frontend/automation.js` (`#team-pause`, `put`, `show`). Extend `frontend/automation.test.mjs`.

**Pain** — Pausing rebuilds the dialog from saved policy values, erasing unfinished settings.

**Acceptance** — Change a limit, then pause by keyboard. Send only the saved policy with the pause flag changed and the current version. Show the confirmed state, retain the draft as unsaved and return focus to Resume. Repeat for Resume. On 409, retain the draft and show the policy error without opening the design conflict dialog.
