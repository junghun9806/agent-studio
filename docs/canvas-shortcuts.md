# Canvas editing and keyboard checks

**English** · [한국어](canvas-shortcuts_ko.md)

Select a card, right-click it, or open **Edit cards** in the top-left canvas toolbar. The actions available depend on the selection. The help panel also lists the shortcuts. On a Mac, use Command in place of Ctrl.

## What was checked

| Action | Keys or gesture | Before this change | Verified outcome |
|---|---|---|---|
| Select several cards | Drag a rectangle, Ctrl-click, Shift-click | Available | Cards move together. Escape clears selection or cancels a drag. |
| Select all | Ctrl+A | Browser selected page content | Selects every agent and channel. |
| Copy and paste | Ctrl+C, Ctrl+V | Missing | Each paste creates distinct IDs. Links between selected cards survive. |
| Cut and paste | Ctrl+X, Ctrl+V | Missing | Immediate paste restores the original cards, links, group memberships and IDs. |
| Duplicate | Ctrl+D | Missing | Makes a copy without replacing the card clipboard. |
| Delete | Delete, Backspace | Delete only for one item | One confirmation covers the selection. Undo restores links and membership. |
| Move | Arrow keys, Shift+arrow | Missing | Moves by 1 or 10 canvas units. |
| Rename | F2, Enter | Required a click in Properties | Selects the name for replacement and returns to the canvas. |
| Create group | Ctrl+G | Button only | Opens the group editor with the selected agents marked for membership only. |
| Undo and redo | Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z | Canvas actions interfered with typing | History restores a whole operation, including multiple cards. Text editing uses browser history. |
| Save | Ctrl+S | Available | Saves the project. Saved copies persist across reload. |
| Pan, select, fit | H, V, F | Available | Changes the active tool or fits the diagram. |
| Menu | Right-click or Edit cards | Missing | Arrow keys navigate enabled items. Escape closes it. |
| Text and dialogs | Ctrl+A, C, V, Z and Backspace | Focus could be lost on undo | The editor leaves text and dialog controls in charge. |

## Clipboard scope

The card clipboard lives in this editor tab and clears when you load a project or reload the page. Copying cards leaves the operating system clipboard untouched. Copies retain the role, model, skills, relative positions and internal handoffs. Group memberships, resource access overrides, channel accounts and recipients are omitted. Check these settings before deployment.

Cut removes the cards and their links. If you change the design before pasting, paste creates independent copies using the same rules as Copy. Undo the cut if you need the original external connections.

## Reproduce

Run the following from the repository root with Playwright and Chromium installed. The browser suite uses a temporary project database. The graph checks cover identifier collisions, deep copies and omitted access settings.

```sh
python3 -B -m unittest discover -s tests/e2e
node --test frontend/graph.test.mjs
```

Checks ran in Chromium on Linux. The Korean UI test simulates a physical key with Korean input selected. A native Windows IME and Windows browser were not tested.
