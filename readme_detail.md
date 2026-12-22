# Agent Studio field guide

**When does a task deserve its own agent?** Imagine a team preparing a weekly performance report. Drawing the same chart every Friday is a procedure. Deciding whether the report can be published may require a second set of eyes. This guide shows how to build both arrangements and how to tell them apart on the canvas.

| Start here | What you can try | What you should see |
| --- | --- | --- |
| [One analyst](#1-one-analyst-with-a-chart-skill) | Add instructions and a custom skill | One agent owns the work |
| [Independent review](#2-add-an-independent-reviewer) | Connect two agents and inspect access | A handoff with enough evidence to check the result |
| [Two parallel checks](#3-test-two-independent-checks) | Run three paths in a bundled example | Two successful paths and a blocked shortcut |
| [A larger organization](#4-how-a-larger-organization-could-look) | Explore proposed screens | The same report at project, team and task level |

**What is real?** Sections 1–3 use the editor at [8bf5b44](https://github.com/junghun9806/agent-studio/tree/8bf5b44). Screenshots come from the repository. Sample reports are handwritten examples of acceptable output. Section 4 contains design sketches for the [roadmap](docs/ROADMAP.md).

From the repository root on Linux, run `python3 studio.py serve` with Python 3.10 or newer. Open the [English editor](http://127.0.0.1:8765/?lang=en). The editing and route checks below need no provider account. Simulation generates placeholders and checks one ordered path at a time. It cannot prove that a model used a skill or reached the right conclusion.

## 1. One analyst with a chart skill

**Question:** Did the new build meet the target of 200 ms or less on every sample? Use these fictional, approved observations for the whole walkthrough.

```csv
source_id,build,latency_ms
S01,baseline,240
S02,baseline,220
S03,candidate,180
S04,candidate,210
```

Open **Projects** and load the [Experiment analysis example](agent-designer/examples/experiment-analysis.json). Select `analyst`. The project already contains four agents and no links. Start with just the analyst for this task. Leave the other cards in place.

### Set the rules that always apply

Enter these values on the analyst card. Keep rules that must survive a change of output format in **Role**.

| Field | Suggested text |
| --- | --- |
| Role | Use only approved observations. Preserve source IDs and units. Flag missing measurements. Never claim a sample passed from an average alone. |
| Input | Approved CSV rows and a target in milliseconds. |
| Expected output | A comparison of both builds, the exact rows over target and a one-sentence recommendation. |

### Add a procedure for chart requests

Open **Manage → Skill**, choose the analyst and click **Add skill**. Set the ID to `latency-chart`. Paste the following into **SKILL.md**, click **Apply**, then **Save** the project.

```markdown
---
name: latency-chart
description: Summarize approved latency samples when a build comparison chart is requested.
---

1. Check for source_id, build and latency_ms. If any value is missing, identify
   the affected row and ask for corrected data before computing the chart.
2. Group rows by build. Show the sample count, arithmetic mean and maximum in ms.
3. Draw one text bar per mean. Use one block per 10 ms, rounding halves up.
   Print the exact mean beside each bar.
4. Compare each candidate row with the supplied limit. List every failing ID.
5. Include the original approved rows if an authorized reviewer needs to recalculate.
```

**Try this request** with the CSV above as the input text.

> Draw a build comparison chart. The candidate passes only if every sample is at most 200 ms. Should we accept it?

**Illustrative output**

```text
Mean latency                        n   Mean      Max
baseline   ███████████████████████  2   230 ms    240 ms
candidate  ████████████████████     2   195 ms    210 ms

Hold. S04 measured 210 ms, which exceeds the limit by 10 ms.
The mean fell by 35 ms, but one of two candidate samples failed.
```

**Why this split works.** Ask for a plain sentence instead of a chart. The analyst still has to cite S04 and use milliseconds. It can skip the bar drawing procedure. Neither request requires adding a chart agent.

**Before a live run:** Saving a skill makes it part of the design. The [deployment code](backend/deployment.py) installs only approved skills and adds a reference in the agent's `AGENTS.md`. Check the approval for `analyst` and `latency-chart` and look for skipped-skill warnings. This text chart requires no shell access. See the [live run guide](README.md#live-runs) for setup and costs.

## 2. Add an independent reviewer

Suppose the release owner requires a second person or agent to verify the acceptance decision. Use the existing `reviewer` card. Keep chart creation with the analyst.

```mermaid
flowchart LR
    A["Analyst · latency-chart"] -->|"Approved rows, threshold and draft"| R["Reviewer · recompute verdict"]
```

1. Select `reviewer`. Set **Role** to “Recalculate the candidate verdict from the supplied rows. Cite the failing IDs. If evidence is incomplete, request it before deciding.”
2. Drag from the analyst's right port to the reviewer. Select the link and describe the input and expected reply. Update the analyst's **Expected output** to include the approved rows, threshold and draft verdict for review.
3. Open **Access & paths**. Check the grants below, then save. Simulate `analyst → reviewer` and inspect **History**.

| In the bundled design | Approved results | Raw measurements | Analysis notes |
| --- | --- | --- | --- |
| Analyst | Read | No access | Write |
| Reviewer | Read | No access | Read |
| External Analyst | No access | No access | No access |

A connection carries output text. A link label cannot attach a file or grant access. Include only material the recipient may see. For example, the analyst could send this text to the reviewer.

```text
Rule: every candidate sample must be <= 200 ms.
Expected candidate samples: 2.
Approved rows: S03 candidate 180 ms, S04 candidate 210 ms.
Draft: Hold because S04 exceeds the limit by 10 ms.
```

**Test a disagreement.** Replace the draft with “Pass because the mean is 195 ms.” A useful reviewer should still flag S04. Then remove S04 but keep the stated sample count at two. The reviewer should ask for the missing row. These are quality checks for a real response or a human walkthrough. A successful simulation only establishes that the path exists.

For a blind review, have the source send the same approved rows to two reviewers independently. Withhold each verdict until both reach the editor. The next example has that topology.

## 3. Test two independent checks

Open **Projects → Parallel review** and save the [bundled design](agent-designer/examples/parallel-review.json) before editing any links.

![Bundled canvas with the review lead on the left, two reviewers in the middle, and the editor on the right](docs/images/en/parallel.png)

For a release check, give `methods` the acceptance rule and ask `evidence` to check whether the sample list is complete. Paste this input into **Simulate**.

> Two candidate samples were collected. S03 was 180 ms and S04 was 210 ms. Every sample must be at most 200 ms. The draft claims the release passed. Check the rule and the evidence.

Run each path separately. Compare the saved entries in **History**.

| Path | Expected status | What it proves |
| --- | --- | --- |
| `manager → methods → editor` | `succeeded` | The procedure check can reach the editor. |
| `manager → evidence → editor` | `succeeded` | The evidence check can reach the editor. |
| `manager → editor` | `blocked` | The stock design has no direct shortcut. |

![Blocked simulation showing the completed manager step before the missing handoff](docs/images/en/simulation.png)

For an actual parallel run with both branches active, the editor receives a JSON object keyed by sender ID. Here is an illustrative pair of responses.

```json
{
  "methods": "Hold. The rule applies to each sample. S04 exceeds 200 ms.",
  "evidence": "Both expected rows are present. S03 is 180 ms and S04 is 210 ms."
}
```

The editor can now distinguish **complete evidence** from **a passing result**. A suitable decision is “Hold the release. Both rows are present, and S04 fails.” If the editor also needs the original draft, have a reviewer quote it or explicitly add a direct link from the manager. Adding that link changes the shortcut test.

## 4. How a larger organization could look

**Proposed interface.** These sketches extend the example with a reporting team. The tree, skill badges, folding and task decision panel are design proposals. The current editor shows individual agents and channels.

### Project overview

```text
Weekly performance report                    [Overview]  [Run history]

Organization              Canvas · departments collapsed
▾ Performance
  ▸ Measurement           [Measurement] ── approved samples ──┐
  ▾ Analysis                                                ▼
    Analyst               [Reporting] ◀── verdict ── [Analysis · 2]
    ▸ Review
  ▸ Reporting             Selected: Analysis
                          2 agents · 1 skill · 1 internal handoff
```

The owner sees where evidence enters and who receives the verdict. Expanding Analysis reveals the reviewer. It does not create another model call.

### Focus inside Analysis

```text
Weekly performance report  /  Analysis                  [Back to overview]

From Measurement                                      To Reporting
      │                                                     ▲
      ▼                                                     │
┌──────────────────────┐     approved rows      ┌─────────────────────┐
│ Analyst              │ ────────────────────▶  │ Reviewer            │
│ Skill: latency-chart │     rule + draft       │ Decision: HOLD      │
└──────────────────────┘                        └─────────────────────┘
```

Select the analyst to inspect its procedure. Select the arrow to inspect what the reviewer received. Return to the overview to recover the prior zoom and selection.

### Task decision panel

```text
Task                 Prepare weekly latency chart
Assigned to          Analyst
Standing rule        Preserve source IDs and units
Procedure            latency-chart                 [View instructions]
Independent check    Required by release owner     [Inspect handoff]
Planned route        Analyst → Reviewer
Skill use observed   Unknown · no runtime evidence
```

The chart and the release decision are separate responsibilities. A team preparing an internal chart can stop after the analyst. A release workflow can keep the independent check mandatory.

## 5. Decide whether to split the work

Compare the same approved rows with two designs. Keep the model, input and required review policy fixed. Change only who draws the chart.

| Record after each run | Analyst uses a skill | Analyst delegates to a chart agent |
| --- | --- | --- |
| Means are 230 ms and 195 ms | | |
| Verdict cites S04 and the 10 ms excess | | |
| Missing-row test requests evidence | | |
| Required reviewer received the approved rows | | |
| Elapsed time, model calls and reported tokens | | |

Use real run records where available. Mark missing measurements as unknown. If both designs pass the quality checks, choose the simpler one unless the separate agent provides a measurable benefit or a required permission boundary. Keep the review requirement in both designs.
