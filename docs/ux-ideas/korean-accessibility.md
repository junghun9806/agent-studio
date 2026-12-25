# Korean editor accessibility

Use synthetic projects and mocked responses for all checks.

## 1. Keep Save visible on phones

**Location** — `frontend/index.html` header, `frontend/style.css` at 640 px, and `frontend/app.js` in `updateStatus()`. Extend the small-screen coverage in `tests/e2e/test_browser.py`.

**Pain** — The header hides the Save text on small screens. A touch user seeing “저장 안 됨” must distinguish the save and download icons without a hover hint.

**Acceptance** — At 320 and 390 CSS pixels with a long Korean project name, show “저장” beside the icon without clipping the status or creating horizontal scroll. Keyboard activation saves once. On failure the draft and “저장 안 됨” remain. On success the status region announces the saved version once.

## 2. Make continuing the draft the default after a conflict

**Location** — `frontend/app.js` in `conflict()` and `openProject()`, and `frontend/ko.js`. Extend `test_two_tabs_keep_winning_revision_and_preserve_unsaved_conflict` in `tests/e2e/test_browser.py`.

**Pain** — The primary action immediately replaces local edits. “Open latest version” leaves the consequence in a separate paragraph that keyboard users may skip.

**Acceptance** — On a design 409, focus “계속 편집” and associate the warning with the dialog for screen readers. Enter there or Escape returns to the intact draft. At 320 px, stack the actions and keep JSON export reachable. Only explicit confirmation of “내 변경 사항을 버리고 최신 버전 열기” replaces the draft. Cancel preserves it.

## 3. Preserve policy edits when pausing automation

**Location** — `frontend/automation.js` in `policyDialog()`, with checks in `frontend/automation.test.mjs` and `frontend/adaptive-ko.test.mjs`.

**Pain** — Pause submits the saved policy and rebuilds the form on success. An edited token limit can disappear without warning.

**Acceptance** — Pause immediately using the saved policy and version, changing only the pause flag. Retain the edited limit as unsaved, focus “재개” and announce “일시 중지됨” after success. On a membership 409, preserve the input, announce a Korean error and keep the design conflict dialog closed. Never retry or grant live access automatically.
