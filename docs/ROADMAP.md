# Agent Studio roadmap

**English** · [Korean roadmap](ROADMAP_Ko.md)

Agent Studio should let a project owner design a multi-agent organization, follow a task across departments, and inspect the work behind each result. At any level, the owner should be able to answer three questions.

- Who belongs to this team?
- Where does its work come from and where does it go?
- What happened during the last run?

**Integration status.** The checked items are implemented on the development branch. Verification uses local fixtures and isolated browsers. A live OpenClaw deployment needs separate validation.

The [workflow pilots](team-walkthrough.md#try-the-workflow-lab) in section 5 have local regression coverage. The proposed study with ten participants is still pending.

## 0. Architecture and module boundaries

- [x] Add a deterministic, read-only Python dependency report to backend/source_map.py for a supplied mapping of backend Python paths to source text. Resolve local absolute and relative imports with AST, list direct dependencies and cycles, and test aliases, missing modules and cycles. Never import or execute analyzed code. Keep describe() and existing task packets unchanged. — [backend/source_map.py](../backend/source_map.py) · [backend/test_source_map.py](../backend/test_source_map.py)
- [x] Move worker board setup and recent-event retrieval from Runtime.work into backend/board.py behind one tested helper. Preserve the opt-in flag, role and project-version isolation, redaction and existing worker behavior. Test enabled, disabled and excluded roles. — [backend/board.py](../backend/board.py) · [backend/test_board.py](../backend/test_board.py)
- [x] Extract pure canvas reveal bounds and zoom clamping from frontend/app.js into frontend/graph.js. Keep DOM and event handling in the editor. Test narrow and tall canvases, zoom limits and existing navigation behavior without changing coordinates or saved projects. — [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs)

**Done when** each step has its own regression tests, independent review and passing isolated suite. Preserve public APIs, task IDs, permissions and draft history. Keep each change independently reversible.

Follow-up planning should use the dependency report to identify module owners, separate tests by responsibility and define non-overlapping edit scopes before parallel development. Register new paths in the task scopes and test discovery before moving files. Keep the existing canvas tasks open until they pass their own review.

**Adaptive development teams**

- [x] Implement a deterministic risk classifier in backend/improvement.py. Use trusted task scope and proposed paths, never a model's claimed level. Allow Level 1 only for verified local wording or styling changes and Level 2 for ordinary features. Require Level 3 for unknown scope, permissions, credentials, storage, execution, routing or release changes. Test mixed scopes and misleading labels. — [backend/improvement.py](../backend/improvement.py) · [backend/test_improvement.py](../backend/test_improvement.py)
- [x] Build a read-only team preview from the classifier. Show level, reasons, participating roles and separate publication checks. Test Developer plus automated tests at Level 1, Planner → Developer → Reviewer at Level 2 and the existing seven-role workflow at Level 3. Do not change live execution or deployment. — [backend/improvement.py](../backend/improvement.py) · [backend/test_improvement.py](../backend/test_improvement.py)
- [x] Implement the previewed role selection for roadmap drafting behind an opt-in switch. Preserve the full deployed team and use all seven roles by default. Exercise all levels with scripted workers. Require real final answers and isolated tests. Before publication retain independent Reviewer, QC and Maintainer checks on the exact candidate. Never synthesize missing votes or completed steps. — [backend/improvement.py](../backend/improvement.py) · [backend/runtime.py](../backend/runtime.py) · [backend/test_roadmap.py](../backend/test_roadmap.py) · [backend/test_workflow.py](../backend/test_workflow.py) · [backend/workflow.py](../backend/workflow.py)
- [x] Let Developer request design, test or planning help with a reason. Have the controller escalate on failed checks or increased risk and re-evaluate proposed edits before accepting them. Preserve the draft, session and cumulative budgets. Test interrupted escalation, duplicate requests and denied privilege changes. Keep final review independent. — [backend/escalation.py](../backend/escalation.py) · [backend/test_escalation.py](../backend/test_escalation.py)
- [x] On revision, ask Planner for a targeted repair plan covering each unresolved ID, reproduction, minimal edit scope and observable acceptance test. Carry forward the prior candidate and resolved checks. Require concrete new evidence before broadening scope. Test a partial fix and a regression, then independently review the revised candidate. — [backend/repair.py](../backend/repair.py) · [backend/test_repair.py](../backend/test_repair.py)
- [x] Report initial and highest level, escalation reasons, actual roles, tokens, elapsed time, retries and review results from recorded events. Distinguish missing data from zero. Compare similar tasks by outcome and cost before recommending policy changes. Test resumed jobs without double counting. Keep recommendations advisory. — [backend/team_report.py](../backend/team_report.py) · [backend/test_team_report.py](../backend/test_team_report.py)

**Done when** each item passes isolated regression tests and independent review. These changes to team policy themselves require Level 3. Draft team size never relaxes publication checks, role permissions, cancellation, budget or rollback rules. Preserve compatibility with existing jobs. Pilot with scripted runs before opt-in live use.

## Current capabilities

The table gives entry points for the current implementation. Each completed task links to its implementation or regression tests.

| Area | What exists today | Where to start |
| --- | --- | --- |
| Project access | Web editor, CLI and MCP share projects and run history | [README](../README.md) |
| Organization | Groups have a parent, direct members, permission inheritance and membership-only options | [Management editor](../frontend/manage.js) |
| Instructions and skills | Deployment writes agent instructions to `AGENTS.md` and directs the agent to read applicable `SKILL.md` files. | [Deployment](../backend/deployment.py) |
| Canvas | Agents and channels appear as nodes. Connections link their IDs. | [Graph model](../frontend/graph.js) and [renderer](../frontend/app.js) |
| Execution | Simulation and OpenClaw workflows support reviewing how tasks move between agents | [Workflow](../backend/workflow.py) and [OpenClaw UI](../frontend/openclaw.js) |

## Design principles

Keep organization, routing and permissions separate. A group describes membership. A connection describes a handoff. Access rules determine which resources an agent can use. Expanding a department must leave all three unchanged.

Use one project design across views. An agent may appear under several groups. Each appearance opens the same agent by ID. Count distinct agents in summaries and keep ungrouped agents visible. A group can serve as a visual container without requiring a coordinator or an extra model call.

## Proposed direction — Choose how to handle a task

Start with the current agent. When adding work to a team, offer three choices. Keep existing explicit handoffs intact until the owner edits them.

| Choose | When | Example |
| --- | --- | --- |
| Standing instruction in `AGENTS.md` | A short rule applies across tasks. | Result Analyst always records the source and units of each measurement. |
| Reusable skill in `SKILL.md` | A recurring procedure needs steps, examples or a template. The current agent has the context and permissions to perform it. | Result Analyst uses a chart skill to plot the measurements and label the axes. |
| Handoff to another agent | The task needs independent judgment, isolated context, separate permissions or parallel investigation. | A reviewer independently checks the measurements against the source before publication. |

Show instructions and skills in the agent inspector. A skill can appear as a badge on its agent. Reserve canvas connections for actual handoffs. A department can organize shared procedures even if one agent performs all of them.

### First implementation slice

- [x] In the task editor, default to the current agent. Preview the standing rules, available skill descriptions and any explicit handoff. Show which files will change before deployment. — [frontend/routing.js](../frontend/routing.js) · [frontend/routing.test.mjs](../frontend/routing.test.mjs)
- [x] Let teams share a versioned skill by reference. Require explicit assignment to an agent. Load the full procedure only when selected. Flag conflicting rules during preview. Skill assignment must preserve tool and resource permissions. — [backend/skills.py](../backend/skills.py) · [backend/test_skills.py](../backend/test_skills.py)
- [x] In simulation, show the planned choice and reason. In run history, distinguish a planned skill from confirmed use. Mark use as unknown when the runtime provides no evidence. — [backend/simulation.py](../backend/simulation.py) · [backend/test_skill_evidence.py](../backend/test_skill_evidence.py)
- [x] Compare the same chart task with a local skill and a delegated chart agent. Use identical input and check values, units and source attribution. Record elapsed time, model calls and token use when available. Keep independent review as a separate test. — [backend/chart.py](../backend/chart.py) · [backend/test_chart.py](../backend/test_chart.py)

**Done when** Result Analyst can produce a chart without registering another agent, and an explicitly requested independent review still reaches the reviewer. The owner can inspect both paths and compare quality and cost before changing defaults.

### Automatic agent registration and removal during a run

An authorized agent can decide to add or remove teammates as work changes. The owner enables this per project and selects who can manage the team, which roles they can change and whether changes can persist. Within that policy, the system applies decisions without asking for approval each time.

- [x] **Choose a role.** At a task boundary, compare direct work, an assigned skill and existing teammates. If the task needs independent judgment or parallel capacity that the team lacks, record the reason and register a temporary agent from an allowed role template. Check for an equivalent active agent first. — [backend/dynamic.py](../backend/dynamic.py) · [backend/test_dynamic.py](../backend/test_dynamic.py)
- [x] **Control growth.** Enforce shared limits on concurrent agents, total registrations, delegation depth, tokens and elapsed time across all descendants. Prevent agents from expanding their own permissions, changing limits or granting team management rights. Explain blocked requests and offer an existing route or pause. — [backend/budgets.py](../backend/budgets.py) · [backend/test_budgets.py](../backend/test_budgets.py)
- [x] **Remove safely.** When a role is finished or redundant, stop assigning new work, complete or transfer pending tasks and preserve outputs. Retire the agent from the active team and remove its dedicated agent registration in OpenClaw. Preserve shared registrations, owner-defined handoffs and required independent review. Block removal if a required route would break. — [backend/registry.py](../backend/registry.py) · [backend/test_registry.py](../backend/test_registry.py)
- [x] **Manage persistent membership.** Temporary agents expire at the end of a run. When persistent changes are enabled, use owner-defined criteria for repeated demand, quality, cost and inactivity to automatically promote or retire eligible agents across runs. Version the team design and retain history for restoration. — [backend/membership.py](../backend/membership.py) · [integration/test_team_journey.py](../integration/test_team_journey.py)
- [x] **Show and verify changes.** Preview decisions in simulation. Expose the decision maker, reason, affected IDs, before and after membership, budget impact and confirmed runtime state in the canvas, run history, API and MCP. Allow the owner to pause automation and restore a prior version. Reconcile uncertain OpenClaw operations before retrying. — [frontend/automation.js](../frontend/automation.js) · [backend/adaptive_api.py](../backend/adaptive_api.py) · [integration/test_adaptive_mcp.py](../integration/test_adaptive_mcp.py)

**Done when** a developer uses a skill for a routine check, then automatically registers a temporary reviewer for an independent assessment and removes it after the report is saved. A repeat run with persistent changes enabled demonstrates automatic promotion and retirement. Tests cover concurrent requests, budget exhaustion, protected roles, interrupted registration and restoration without duplicate agents or lost work.

## Example project

Use this proposed example to check each milestone. Result Analyst belongs to both Analysis and Structure. Document Writer belongs directly to the project and has no group.

```text
Research Project
├── Research Department
│   ├── Experiment Team
│   │   └── Experiment Designer
│   └── Analysis Team
│       └── Result Analyst
├── Visualization Department
│   ├── Structure Team
│   │   └── Result Analyst (same agent)
│   └── Illustration Team
│       └── Icons
│           └── Icon Designer
└── Ungrouped
    └── Document Writer
```

Trace one task from Experiment Designer through Result Analyst and Icon Designer to Document Writer. The project contains four distinct agents. The same task should remain traceable when either department is collapsed.

## 1. Browse nested teams

- [x] Build a sidebar tree from existing parent and membership fields. Show subgroups, direct members and an Ungrouped section. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Expand the path to a search result. Show the full path when names repeat. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Select an agent in the tree to reveal its canvas node. Highlight every matching membership when the canvas selection changes. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Report missing parents and cycles without hiding affected groups or entering an infinite loop. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Add a sample project and cover deep nesting, shared membership, empty groups and projects without groups. — [agent-designer/examples/ko/nested-teams.json](../agent-designer/examples/ko/nested-teams.json) · [agent-designer/examples/nested-teams.json](../agent-designer/examples/nested-teams.json) · [frontend/app.js](../frontend/app.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/ko.js](../frontend/ko.js) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)

**Done when** a user can find Icon Designer, select Result Analyst from either team and return to the project overview without changing the saved design or creating duplicate agents.

## 2. Explore the canvas at different levels

- [x] Show top-level departments as collapsible containers. Keep nearby nodes stable as a team expands. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Use a single click to select, a disclosure button to expand and a double-click on the team header to focus. Provide keyboard equivalents. — [frontend/app.js](../frontend/app.js) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Fit the focused team's boundary within the canvas. Show a breadcrumb and restore the previous zoom, position and selection on return. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] Combine connections with the same visible source, destination and direction. Let users inspect the original endpoints. Keep internal connections available inside the group. — [frontend/canvasRoutes.js](../frontend/canvasRoutes.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs)
- [x] Define how shared agents appear when several parent groups are visible. Test a single canvas node with links from each membership before introducing duplicate visual nodes. — [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs)

**Done when** a user can trace the example task in overview and focus modes. Each original connection appears exactly once in the detailed route list, and folding never rewrites routing data.

## 3. Edit organization safely

- [x] Preview membership and inherited access changes before moving an agent or reparenting a team. — [backend/organization.py](../backend/organization.py) · [backend/test_organization.py](../backend/test_organization.py)
- [x] Reject moves into a group's own descendants. Explain which existing relationship blocks the move. — [frontend/organization.js](../frontend/organization.js) · [frontend/organization.test.mjs](../frontend/organization.test.mjs)
- [x] Distinguish removing a membership, deleting an agent from the design and unregistering it from OpenClaw. Show affected routes and resources before confirmation. — [frontend/manage.js](../frontend/manage.js) · [integration/adaptive.test.mjs](../integration/adaptive.test.mjs)
- [x] Support undo for local edits. Keep external operations separately reviewed and recorded. — [frontend/app.js](../frontend/app.js) · [integration/editor.mjs](../integration/editor.mjs)

**Done when** moving a team preserves stable IDs and explicit connections, shows permission changes and allows local undo without contacting the Gateway.

## 4. Follow work across teams

- [x] Define optional team entry agents, accepted inputs and expected outputs. Resolve handoffs to concrete agent IDs in a preview. — [backend/handoffs.py](../backend/handoffs.py) · [backend/test_handoffs.py](../backend/test_handoffs.py)
- [x] Overlay run status on the organization view. Open a team to inspect individual handoffs, failures and retries. — [frontend/handoffs.js](../frontend/handoffs.js) · [frontend/handoffs.test.mjs](../frontend/handoffs.test.mjs)
- [x] Run the example in simulation and compare its event sequence with the expanded graph before enabling live execution. — [backend/simulation.py](../backend/simulation.py) · [backend/test_simulation.py](../backend/test_simulation.py)

**Done when** a user can locate a failed handoff from the overview and inspect its original request and result without rerunning the task.

## 5. TODO · Design and diagnose team workflows

[Workshop results and ballots](product-workshop/README.md). The first four items follow the vote. Start with the missing-review pilot. Keep each experiment independent of live deployment.

- [x] P-C · Diagnose missing reviews. Show when evidence review was required and locate the first missed delegation, omitted finding or lost unit. Test all three failures, a valid optional skip and incomplete records. Label the last case inconclusive. — [frontend/lab/missing-review.js](../frontend/lab/missing-review.js) · [frontend/lab/missing-review.test.mjs](../frontend/lab/missing-review.test.mjs)
- [x] P-B · Trace a fact across two handoffs. Match sender output and recipient input by run, hop and sample ID. Distinguish failed delivery, empty content, a unit change and a valid new value. Show the last confirmed value. — [frontend/lab/fact-trace.js](../frontend/lab/fact-trace.js) · [frontend/lab/fact-trace.test.mjs](../frontend/lab/fact-trace.test.mjs)
- [x] P-E · Preview downstream impact. Compare one proposed unit conversion against two consumers with different accepted units. Highlight affected routes, preserve valid conversions and mark missing scales unknown. — [frontend/lab/unit-impact.js](../frontend/lab/unit-impact.js) · [frontend/lab/unit-impact.test.mjs](../frontend/lab/unit-impact.test.mjs)
- [x] P-A · Design a team from a sample deliverable. Mark required claims, source revisions and reviewers. Preview a draft graph and rehearse agreement, disagreement, stale evidence and a missing reviewer before saving. — [frontend/lab/team-design.js](../frontend/lab/team-design.js) · [frontend/lab/team-design.test.mjs](../frontend/lab/team-design.test.mjs)

**Additional proposals** selected for observability, reproducibility and budget control.

- [x] Show bottlenecks on the organization view. Refresh active, waiting and blocked states from recorded job events. Highlight the longest confirmed wait and its dependency. Distinguish unknown timing from zero and ignore late updates after Stop. — [frontend/bottlenecks.js](../frontend/bottlenecks.js) · [frontend/bottlenecks.test.mjs](../frontend/bottlenecks.test.mjs)
- [x] C2 · Replay parallel completion orders offline with fixed replies. Compare downstream readiness and exact editor input for every legal order in a small fixture. Preserve a divergent pair as a regression case. — [frontend/lab/completion-orders.js](../frontend/lab/completion-orders.js) · [frontend/lab/completion-orders.test.mjs](../frontend/lab/completion-orders.test.mjs)
- [x] C3 · Minimize a stalled review history. Show a smaller replay with the same stop reason and unresolved issue IDs. Verify it against a case with one changed ID and keep the original history intact. — [frontend/lab/review-history.js](../frontend/lab/review-history.js) · [frontend/lab/review-history.test.mjs](../frontend/lab/review-history.test.mjs)
- [x] E3 · Simulate reserved reviewer capacity under identical limits. Compare completed reviews, author waiting time and exhausted budgets with and without a reservation. Include a reviewer who starts but runs out of tokens. — [frontend/lab/review-capacity.js](../frontend/lab/review-capacity.js) · [frontend/lab/review-capacity.test.mjs](../frontend/lab/review-capacity.test.mjs)

**Done when** each pilot has reproducible synthetic tests, preserves original data and permissions, and makes no live calls. For the first pilot, propose a separate ten-person study with a target of eight correct diagnoses within two minutes and at least two more successes than the current view.

## Later proposals

| Area | Proposed direction |
| --- | --- |
| Memory and reporting | Separate private working notes from shareable records. Version and index records. Let Document Writer collect authorized changes on notification and reconcile missed updates on a schedule. |
| Reusable teams | Save a subtree as a template. Preview which settings, internal connections and notes will be copied. Exclude credentials and live registrations. |
| Deployment | Compare the design with Gateway state, preview changed fields, skip unchanged operations and reconcile uncertain results before retrying. |
| Telegram | Let each project connect a dedicated bot when needed. Show the receiving agent and affected routes before applying changes. |

## Maintaining this roadmap

Keep one active milestone. When a task is completed, check its box and link the implementation or test that demonstrates it. Record unresolved decisions beside the affected task. Update the baseline when a milestone ships. Keep credentials, private project data and live run logs out of this document.

## [Development team improvements](self-improvement.md)

### Continuous improvement

- [x] Add cycle_owner and zoom_drag to section 2 checks. Extend its regression case with both IDs, preserving existing checks. — [backend/team_checks.json](../backend/team_checks.json) · [backend/test_team_checks.json](../backend/test_team_checks.json)
- [x] Add undo_membership and clipboard_isolation to section 3 checks. Extend its regression case with both IDs, preserving existing checks. — [backend/team_checks.json](../backend/team_checks.json) · [backend/test_team_checks.json](../backend/test_team_checks.json)
