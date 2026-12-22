# Agent Studio field guide

**When does a task deserve its own agent?** Imagine a team preparing a weekly performance report. Drawing the same chart every Friday is a procedure. Deciding whether the report can be published may require a second set of eyes. This guide shows how to build both arrangements and how to tell them apart on the canvas.

| Start here | What you can try | What you should see |
| --- | --- | --- |
| [One analyst](#1-one-analyst-with-a-chart-skill) | Add instructions and a custom skill | One agent owns the work |
| [Independent review](#2-add-an-independent-reviewer) | Connect two agents and inspect access | A handoff with enough evidence to check the result |
| [Two parallel checks](#3-test-two-independent-checks) | Run three paths in a bundled example | Two successful paths and a blocked shortcut |
| [Nested teams](#4-find-one-agent-in-two-teams) | Search for a shared analyst and run a route | Two memberships, one canvas node |
| [Development team](#5-follow-a-roadmap-change-through-review) | Preview a change and inspect review history on Linux | A scoped task, review evidence and a publication decision |
| [Future canvas](#6-how-a-larger-organization-could-look) | Explore proposed screens | The same report at project, team and task level |
| [Compare designs](#7-decide-whether-to-split-the-work) | Assess a skill against a handoff | A quality and cost checklist |

**What is real?** This guide follows [05e0a2e](https://github.com/junghun9806/agent-studio/tree/05e0a2e). Sections 1–4 use the web editor. Section 5 covers the separate Linux development workflow. Section 6 sketches proposed features. Sample reports are handwritten examples. For a quick look, [watch the 21-second route demo](https://junghun9806.github.io/agent-studio/).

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

## 4. Find one agent in two teams

**Question:** Research and Structure both use the same analyst. Does the analyst run twice? Open **Projects → Nested teams**. This example has three agents, six groups and two connections. The sidebar shows membership. The canvas shows the route.

![The sidebar highlights Result Analyst under Analysis and Structure. Both entries select the same middle card.](docs/images/en/nested-teams.png)

### Try the navigation

1. In **Project navigation**, collapse **Structure**. Type `Icon Designer` into **Find agent** and select the result. Studio expands **Structure → Icons → Glyphs** and reveals the designer on the canvas.
2. Search for `Result Analyst`. Choose either **Research / Analysis / Result Analyst** or **Structure / Result Analyst**. Both entries highlight when their branches are open. The properties panel shows the same ID, `evidence-reviewer`.
3. Select **Review Writer** under **Ungrouped**. It can receive work without belonging to a team. **Future team** is an empty group that you can still browse.
4. Choose **Project overview** to clear the selection. Press **F** to fit the full graph in the canvas.

If **Group issues** appears, check the group IDs it lists. A missing parent means a group points to an unknown ID. A cycle means following the parent links eventually leads back to the same group. The sidebar keeps affected groups visible so you can locate the problem.

### Check the handoff

Save the example. Click **Simulate**, enter “Review the search icon and suggest one change,” and run the suggested path. In **History**, look for three steps in this order.

| Canvas label | Stored ID | What the role should contribute in a live run |
| --- | --- | --- |
| Icon Designer | `search-planner` | A proposed icon set |
| Result Analyst | `evidence-reviewer` | Findings and gaps |
| Review Writer | `review-writer` | An action plan |

The analyst occurs once in this path. A second sidebar entry adds no execution step. In the [example JSON](agent-designer/examples/nested-teams.json), Structure lists the analyst in both `agents` and `membership_only`. That membership grants no Structure permissions. This example has no resources. Use [section 2](#2-add-an-independent-reviewer) to test actual access differences.

To inspect the same design without saving a project, run these commands from the repository root in a Linux shell.

```sh
python3 studio.py tool get_example '{"name":"nested-teams"}'
STUDIO_LANG=ko python3 studio.py tool get_example '{"name":"nested-teams"}'
```

The CLI and MCP tool both use `get_example` with the key `nested-teams`. Compare the [English](agent-designer/examples/nested-teams.json) and [Korean](agent-designer/examples/ko/nested-teams.json) files by ID when display names differ.

## 5. Follow a roadmap change through review

**Example goal:** Collapse a department into a single canvas card while preserving its original connections. The sidebar in section 4 already folds. Folding canvas cards is the next proposed change at this revision.

### Preview the scope on Linux

Start on a clean `main` checkout. The [development launcher](run-development) uses Linux tooling. These previews do not submit a model job.

```sh
./run-development --roadmap
./run-development --roadmap --check
```

Read the selected task, base commit, allowed files and limits. At this revision, milestone 1 is complete and the first open numbered item is `2.1`. Later revisions may select a different item. For the skill decision panel instead, preview `./run-development --roadmap --task routing.1`. Keep the [English](docs/ROADMAP.md) and [Korean](docs/ROADMAP_Ko.md) checklist order aligned because task IDs depend on position.

For the folding task, use the shared analyst as a regression case. Collapse Structure, expand it again and check that the original three IDs and two directed connections survive. Capture what happens when one membership is hidden. If the team cannot agree on where the shared card belongs, record that design question before approving the change.

### Who checks what?

The [seven-agent development project](docs/improvement.md) separates the test design from the assessment of observed results.

| Stage | Roles | Example evidence |
| --- | --- | --- |
| Define the change | Planner and Architect (Astra) | Selected checkbox, scope and a rule for shared agents |
| Specify the failure | QA test designer (Sol) | A repeatable case where folding duplicates an edge |
| Implement | Developer (Sol) | A batch of edits against the retrieved source and a regression test |
| Review independently | Code reviewer and QC inspector (Sol) | A source review and a separate check of test evidence |
| Decide | Maintainer (Astra) | A recommendation, unresolved objections and the next action |

The Planner can reuse its project session. The brief pins the source revision and task criteria so a resumed discussion has a concrete reference. Other roles can request scoped source lines as needed.

### Inspect an interrupted job

For an existing job with at least three archived rounds, substitute its latest ID below. These commands use local drafts and make no model calls. The first may import earlier rounds into local Git history.

```sh
JOB=replace_with_job_id
./run-development --history "$JOB"
./run-development --history "$JOB" --compare 2 3
./run-development --history "$JOB" --test-round 3
```

If round 3 has a better score but lost the shared-agent test, inspect the diff and test log before accepting it. Use `--history "$JOB" --restore 2` to inspect round 2 in a separate detached worktree. Retesting uses the archived snapshot. Edits in a restored worktree do not affect that test.

| Situation | Next step |
| --- | --- |
| A reviewer repeats an objection in a stopped automatic campaign | Run `./run-development --auto "$JOB" --recheck` for isolated test evidence without a model call. |
| An automatic campaign stopped at its token limit | Preview `./run-development --auto "$JOB" --tokens 8000000` only if that raises the authorized limit. With 5 million already used, this leaves 3 million. The maximum cumulative setting is 15 million. In-flight calls can exceed it. |
| A manual candidate is ready | Inspect `./run-development --git status "$JOB"`, review the tested commit and follow the [PR and approval steps](docs/git-workflow.md). |

**Before starting work:** Adding `--run` to the roadmap preview starts or rejoins a live model job and may incur charges. Manual delivery requires separate publication and approval. **Adding `--run` to an eligible automatic campaign can also push branches, open PRs, approve and merge changes, sync main and continue to the next task.** Read the [operator guide](docs/roadmap-development.md) before opting in. Keep draft branches and private model inputs local.

## 6. How a larger organization could look

**Proposed interface.** These sketches extend the latency report from sections 1–2 with a reporting team. The navigation tree is available today. Collapsed departments on the canvas, team focus, skill badges and the task decision panel remain [roadmap proposals](docs/ROADMAP.md).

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

## 7. Decide whether to split the work

Compare the same approved rows with two designs. Keep the model, input and required review policy fixed. Change only who draws the chart.

| Record after each run | Analyst uses a skill | Analyst delegates to a chart agent |
| --- | --- | --- |
| Means are 230 ms and 195 ms | | |
| Verdict cites S04 and the 10 ms excess | | |
| Missing-row test requests evidence | | |
| Required reviewer received the approved rows | | |
| Elapsed time, model calls and reported tokens | | |

Use real run records where available. Mark missing measurements as unknown. If both designs pass the quality checks, choose the simpler one unless the separate agent provides a measurable benefit or a required permission boundary. Keep the review requirement in both designs.
