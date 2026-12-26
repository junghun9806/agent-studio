# Agent Studio user QA · 2026-12-25

[한국어](user-qa_Ko.md)

**Offline checks per language went from 34 passes and 11 failures to 45 passes out of 45 IDs.** Variants count once. The new synthetic navigation check is separate. The 11 issues below include two measured in Chromium. All six Chromium scenarios passed after the fixes.

## Checklist and traceability

Each row maps to `integration/qa-<suite>.mjs`. Results match in English and Korean. These tests exercise editor events in jsdom with synthetic requests. Board mounts the board module directly. Groups uses local Python validation and comparison. CH01 runs the local scripted chart workflow. No live deployments or permanent storage.

|Suite|Passed before and after|Failed before → passed after|
|---|---|---|
|projects|PR01 Projects → New → first agent → Save v1. PR02 reopen by URL and update v2. PR03 stale save → cancel → failed reload → retry loads v3 and resets undo. PR04 cancel switching to new, example or saved project keeps dirty edits. Confirm resets history and URL as appropriate.|—|
|pointer|PTR01 typing and composition guards. PTR02 Ctrl-click, Shift+Right, undo/redo. PTR03 copy, repeated paste guard, cut, paste, links and undo. PTR04 additive reverse marquee, small movement and Escape. PTR05 cancel, commit group drag and undo/redo. PTR07 cancel Delete, confirm Backspace and restore links.|PTR06|
|groups|GR01 inherited write and excluded members. GR02 one internal route versus two global routes, select endpoints. GR03 cyclic parent rejected. GR04 cancel inheritance preview. GR05 confirm, compare and undo/redo. GR06 membership-only move removes write, undo restores it.|GR07|
|skills|CH01 Analyst → Compare chart routes produces two parseable SVGs with units and six passing checks, design stays clean. SK-04 Create and assign → Preview → Apply keeps 1.0 and assigns 1.1.|SK-01–03|
|automation|AUT-01 validation, save and authorization notice. AUT-02 remove queue entry, simulate saved policy, inspect budget. AUT-03 pause conflict, recover draft and record simulation with versions.|AUT-04, AUT-05|
|history|H01 empty and blocked history, failed detail and rerun retries preserve edited input and ancestry. H02 retry Jobs list, hide old/foreign overlays, gate retries by deployment and pending status. H03 resume retry, open child from overlay and hide. H04 Stop survives late poll in detail. H05 restart opens fresh empty results.|H06|
|keyboard|KB00 fresh body focus, H or Korean KeyH then V. KB01 tab eligibility and labels on small controls, properties toggle. KB02 actual size, −/+, F, H/V. KB03 typing, composition, ? and modal guard. KB04 port opens link form, Enter/Space select edges. KB05 menu wraps, skips disabled Paste, Escape restores focus. KB08 arrow, Ctrl+Z, Meta+Shift+Z.|KB06, KB07|
|board|B1 Refresh retains unsent note.|B2|

## Bug ledger

All issues reproduced in both languages. Passes in this ledger refer to offline checks.

|Issue · tests|Severity · owner|Reproduce|Expected|Before|After|
|---|---|---|---|---|---|
|Q01 · SK-01–03|High · Routing editor|Chart comparison → Analyst → Edit task and skills → expand versioned skill → Edit as new version. Type 1.1 and change SKILL.md before Create and assign. Separately close or Escape, copy again, or Simulate with preview before or after typing. For Apply, edit standing instruction and preview before typing.|Keep both fields or confirm replacement with Keep editing.|Close/Escape discard silently. Copy clears version and overwrites procedure. Simulate replaces form. Apply closes it.|Keep editing preserves all three fields on every exit. SK-01–03 passed. D6 passed.|
|Q02 · H06|Medium · Jobs and handoffs|Show a running v2 job on organization → reopen from bar → Stop → let earlier running poll finish → close detail.|Update or clear overlay.|Detail is stopped, bar still says Job · v2 · Running.|Stop updates the matching overlay and retains team-entry drafts. H06 passed.|
|Q03 · AUT-04|Medium · Automation|Preview independent → pause policy from another session → preview finished, receive 409.|Clear or mark earlier results stale.|Old register decision remains unmarked in both team output and canvas snapshot.|Conflict clears the preview and canvas result and offers Refresh. AUT-04 passed.|
|Q04 · B2|Medium · Board|Post a note successfully, fail the following read, restore service and press Post again.|Show acceptance and offer refresh without resubmission.|Text stays visible but retry sends an empty body. No duplicate stored note demonstrated.|Accepted text clears with a confirmation. Refresh reads once without reposting. A later failed post keeps its draft. B2 passed.|
|Q05 · PTR06|Medium · Canvas input|Select planner and writer. Drag pointer 1 from (100,100) to (140,130). Press and cancel pointer 2 over canvas, release 1.|Commit preview positions (155,193) and (655,193).|Both revert to (125,170) and (625,170).|Only the active pointer can cancel. Release, undo and redo passed in PTR06.|
|Q06 · KB06|Medium · Menu accessibility|Select card → Edit cards → Copy.|Focus trigger or card.|jsdom retains focus on hidden Copy.|Copy returns focus to Edit cards. KB06 passed. D5 passed.|
|Q07 · KB07|Medium · Canvas accessibility|Focus planner → Shift+Right.|Move 10 units and retain focus.|Movement succeeds, focus goes to body.|Redraw restores focus to the moved card. KB07 passed. D5 passed.|
|Q08 · AUT-05|Low · Automation|Pause → concurrent edit → Resume returns 409 → Refresh succeeds.|Dismiss conflict.|v6 Paused still shows Reload the current team until timeout.|Successful refresh hides the conflict and keeps local edits. AUT-05 passed.|
|Q09 · GR07|Low · Compare and localization|Manage → middle group team → block Inherit parent access → Apply → confirm → Compare.|Show localized field label.|Raw inherit_access appears. Effective write → no access is correct.|Compare shows Inherit parent access in the selected language. GR07 passed.|
|Q10 · D1|Medium · Navigation|Load at 320×800 before scrolling.|Entire Project overview visible.|Only 40.3% visible.|Increased mobile tree height. Chromium retest passed.|
|Q11 · D2|Medium · Navigation|Inspect bottom bar at 320×800.|Discover and reach hidden tools.|Five actions hidden with no indicator.|Added labeled paging arrows, end states and focus scrolling. Synthetic checks passed. Chromium retest passed.|

## Chromium checks

D1, D2, D5 and D6 failed in both languages before the fixes, totaling ten failures when counting Copy and Move separately. All six passed in both languages in isolated Chromium after the fixes. D1–D4 run at 320×800 and D5–D6 on desktop. D2 exercises both paging arrows and D3 checks the focused button stays in view.

|ID|Steps and acceptance criteria|Risk · proposed owner|
|---|---|---|
|D1|Load before scrolling. Entire Project overview button must fit inside navigation.|Medium · Navigation|
|D2|If tools are hidden, check for a visible cue. Page right to Help and left to Projects using the arrows.|Medium · Navigation|
|D3|Focus Automation, Tab through Compare, History, Board, OpenClaw and Help. Each should scroll into view. Enter and Escape should return focus to Help.|Medium · Accessibility|
|D4|Without clicking, press H then V, check pressed state, click 100% and + for 120%.|Medium · Canvas|
|D5|Use keyboard Copy and Shift+Right to verify native focus for Q06–07.|Medium · Accessibility|
|D6|Repeat Q01 with native Escape and Keep editing. Check both values.|High · Routing editor|

The isolated suite passed 430 counted tests without skips. Its 39 Chromium cases include two-tab conflicts, SVG decoding, file import and export, and a read failure after a successful board post. Nine separate interaction suites also ran. Physical touch devices, screen readers, OS-specific clipboard and input methods, and live OpenClaw deployments remain unverified.

## Rerun from repository root

Use Node 20 with jsdom and Python 3. Run lines independently. Originally only projects exited zero among eight Node suites. All nine now exit zero, including navigation with synthetic geometry. Browser skips do not count as passes.

```sh
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-projects.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-pointer.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-groups.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-skills.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-automation.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-history.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-keyboard.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-board.mjs
NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-navigation.mjs
python3 -B -m unittest discover -s tests/e2e -p 'test_qa_*.py' -v
```

## Execution visualization regression checks

Run `python3 -m unittest discover -s tests/e2e -p 'test_visual_examples.py' -v` with Playwright and Chromium. The tests use temporary Studio databases. The live checkpoint case starts the local fixture CLI without a provider account.

- Launch every bundled example in both languages. Compare step identities, handoffs, timeline sequence numbers, lineage rows, heatmap totals and replay boundaries with the saved run. Check the viewer at desktop and mobile widths.
- Simulate a blocked route, a repeated node, a transient history read failure and an empty group. Verify that no invented handoff appears.
- Pause a fixture job between agents, move back one event, let the job finish and confirm the cursor stays put. Return to the latest event and check token totals and cross-agent references.
- Reopen an execution with shared sources, a contradiction and an unsupported claim. Check downstream counts, duplicate text handling, temporary document clearing and navigation to the linked event. Zoom a 45-entry chain.
- On a 320 px viewport, folding a team previously reset the horizontal position. Reading coordinates before replacing the timeline fixed the jump. Moving the sticky label offset to the event cells prevented an additional 146 px shift per click. Test exact scroll positions, resizing at the end and a manually selected earlier position.
