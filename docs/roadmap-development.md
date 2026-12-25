# Roadmap development plan

1. Read the committed English roadmap and its Korean translation together. Start with the next numbered milestone. Show the proposed task, scope and cost limits before live use.
2. Give a separate development project a file map, a task-specific procedure and acceptance criteria. Keep independent review and the existing model split.
3. Collect one reviewed set of exact edits. Validate file scope and source identity. Include both checklist updates and evidence links in the candidate.
4. Run the isolated suite and prepare one Git branch. Preserve the job ID across interruption. Publish, approve, merge and sync through explicit operator actions.
5. Verify selection, failure handling, repeat execution, approval and progression using local repositories and scripted replies.

[한국어](roadmap-development_ko.md) · [Backlog](ROADMAP.md) · [Git workflow](git-workflow.md)

## Independent review rounds per task

Use a campaign to run up to five tasks with up to five review rounds **each**, including the initial implementation. Time and tokens are shared. A task passing in round two leaves the next task all five rounds. Unused rounds do not accumulate. If a task reaches its cap without approval, the campaign pauses. Developer draft tests have a separate allowance. The first command previews the settings. The second enables live model calls and automatic PR creation, merge and sync after the existing gates pass.

```sh
./run-development --campaign
./run-development --campaign --tasks 5 --rounds-per-task 5 --minutes 90 --tokens 5000000 --run
```

To switch a stopped legacy campaign, use its latest job ID. The following commands preserve usage, count prior tasks once and keep previous review records. The first command saves limits without making model calls. The second previews continuation. Add `--run` to the second command to proceed. Existing cumulative campaigns retain their old behavior until switched.

```sh
./run-development --set-budget JOB --tasks 5 --rounds-per-task 5
./run-development --auto JOB
```

## Run from the repository root

```sh
./run-development --roadmap
./run-development --roadmap --check
./run-development --roadmap --input
```

These commands preview the next open task, check the isolated tools, and print the exact model input locally. Keep input private. The default order is numbered milestones, then the task routing and agent management proposals. Use `--task agents.1` to prioritize automatic role selection or `--task routing.1` for instructions and skills. IDs use the current section and checkbox position, including completed rows. Keep both languages in the same order.

Planner and Architect each keep a separate OpenClaw session for the roadmap project. QA, Developer, Reviewer, QC and Maintainer each keep their own session across rounds and restarts for the same project, task ID and goal. A new task or a changed goal starts fresh sessions for these five roles. On upgrade, Studio adopts the most recent matching completed session when available. A role cannot use the same session concurrently.

Each turn identifies the current task, base commit and round. Earlier conversation may be stale or compacted. Source access and review evidence still depend on the current candidate. No token savings are assumed. This policy applies only to the built-in roadmap workflow. See the [development model split](improvement.md).

## Start or rejoin a model run

```sh
./run-development --roadmap --run
```

Use Linux, Git, Python 3.10+, Bubblewrap with network namespaces, Node.js 20.10+ for frontend tasks, and authenticated OpenClaw with both models available. Keep main clean. Before submitting a new model job, Studio checks isolation, saves or reuses the separate **Agent Studio · Roadmap** project, deploys it if there is no deployment and starts its Gateway if needed. If switching deployments, stop existing work and the Gateway, then run `./run-development --deploy`. For missing ChatGPT authentication use `./scripts/openclaw-operator.sh login-chatgpt` with the Gateway stopped. Keep the same language throughout.

One submission allows up to four review rounds with a 20-minute and 1,000,000-token budget. In-flight calls can exceed limits. Ctrl+C detaches the terminal. Repeat the same command to find the latest matching input in SQLite and rejoin it. Check Jobs before using `--run --retry`, which requests a new model run for a finished, unapproved job. A different base commit or input creates a different task identity.

Preview an earlier token stop with `./run-development --continue JOB`. Add `--run` to extend the cumulative token limit to 1,000,000 and reuse the saved steps. The time limit, prior usage and review decisions remain in effect.

The developer proposes up to 12 disjoint edits in existing scoped files including code and regression tests. Both reviewers must pass. Studio applies the changes to an isolated checkout together with evidence links and both roadmap updates. Check the returned test log for skipped checks. The suite must succeed before a branch is created. If tests fail, inspect the log and retry preparation after resolving any environment issue. No automatic model retry follows a test failure.

## Publish and advance

```sh
JOB=replace_with_job_id
./run-development --git status "$JOB"
./run-development --git prepare "$JOB"
```

After inspecting `git show <commit>` and checking the logs and private data, publish explicitly. GitHub CLI authentication and matching local and remote main commits are required.

```sh
./run-development --git pr "$JOB"
```

Review the PR and approve the matching Studio job in **Jobs** as described in [Live runs](../README.md#live-runs). Confirm the full tested SHA.

```sh
SHA=replace_with_reviewed_commit_id
./run-development --git merge "$JOB" --confirm "$SHA"
./run-development --git sync "$JOB"
```

Sync fast-forwards clean main to the verified merge and previews the next item. The next model run needs another explicit run. A proposed checkmark becomes part of main only on merge.

## Rework a stopped proposal

When both reviews are available and the team now has the missing evidence, inspect the checkpoint before requesting a repair.

```sh
./run-development --repair JOB
./run-development --repair JOB --run
```

After a round limit with actionable feedback, preview one more round with `./run-development --repair JOB --rounds 5` if the previous limit was four. Add `--run` to start. This sets the cumulative round limit and retains the previous draft, elapsed time and token usage. Human decisions still require review.

Use the original Studio language and deployment. Repair accepts a token stop or a request for human input on an unapproved job. It preserves the original record, elapsed time, reported usage and upstream steps. The developer receives the proposal and reviewer objections. Both reviewers and the maintainer must evaluate the revised proposal. Repeating the command rejoins the child job.

If main advanced, the original commit must be an ancestor and both roadmaps and all previously selected source files must be unchanged. The new round uses the current commit and test fixtures. Changes to the original scope require a fresh review. Final Git checks still require an exact match.

The shared brief distinguishes each checkbox from its milestone. For UI work, the editor harness imports a nested team fixture into temporary SQLite. Test interactions in `integration/navigation.test.mjs`. The DOM suite needs jsdom and cannot establish real viewport layout. A reviewer can supply a structured repair for a fixable issue. A human decision still pauses automation.

A repeated objection can be reopened for a developer revision when a new navigation browser test has become available since the previous attempt. Use the latest job ID with `--repair`. The prior usage, elapsed time and round limit still apply. The review uses specific issue IDs when an old job carried a generic feedback label.

The browser probe looks for Playwright in `.venv/browser` at the repository root or its parent, and Chromium in the standard Playwright cache. Only the required packages and Chromium directories are mounted read-only. If missing, run `./scripts/check-browser.sh --install` on the host. The navigation candidate must pass keyboard and language-switch checks in Chromium.

## Final handoff plan

1. Keep tool calls and progress inside the assigned agent's session. Expose bounded reads and draft checks against a pinned checkout. Do not grant a host shell.
2. Accept a handoff only after an explicit final answer satisfies the role contract. Preserve review votes separately from completion. Block on missing authority, cancellation or exhausted budgets.
3. Record each call's usage before asking again. Reuse completed work on a failed round after checking the project, task, source files, deployment and cumulative limits.
4. Test missing final messages, tool loops, timeout recovery and selective handoff with scripted responses and disposable repositories.

### Agent turns and recovery

For new roadmap packets, Studio requests one JSON envelope per call. Other review loops can opt into the envelope with `final_answer: true`. Only the exact roadmap project and verified source packet enable the scoped tools.

- `{"status":"working","action":"continue"}` keeps the same agent and session. There is no per-agent call count limit. Each call counts toward the shared token and time budgets.
- `{"status":"final","answer":{"verdict":"revise"}}` is a completed reviewer response. The vote still requires a revision. Only the answer goes downstream.
- `{"status":"blocked","reason":"Permission required"}` stops the workflow. An invalid response cannot become a completed step.

Agents can request line ranges from approved committed sources. The developer can stage individual replacements in memory and return `{"status":"final","answer":{"use_draft":true}}` to submit the full draft. The developer can run up to five isolated tests per turn, including the first run. Each retry requires changed edits. Reviewer and QC each retain one run. Studio runs these tools. Direct host commands and writes to main remain unavailable. Intermediate drafts are temporary. A timeout can lose work from the unfinished agent.

In final-answer workflows Studio logs a delay once after 600 seconds while the current call continues. Set `STUDIO_OPENCLAW_TURN_SECONDS` (1–3600) at worker startup to change that alert interval. Waiting sends no additional model request. A silent call can consume the remaining job time. Manual stop and the shared budget still apply.

An agent can return `{"status":"working","action":"request_time","additional_seconds":300,"reason":"Check test results"}`. Studio checks the budget and continues the same session. This example delays the next call’s alert to 900 seconds if time permits. Later calls revert to the usual interval. Each follow-up uses tokens. The request cannot extend the job deadline.

Use `./run-development --resume JOB` to preview recovery of a failed or stopped round. Add `--run` to submit it. If needed, `--minutes 40` sets the cumulative budget to 40 minutes. Recovery checks the original source and reuses validated completed steps, including pre-upgrade planning, architecture and QA records. Prior reported spend and elapsed time carry over. Timed-out calls may leave unreported usage.

## Local draft history

At the end of each roadmap round, Studio saves the developer’s completed proposal as a local Git commit on `development/task-<task>-<series>`. The suffix distinguishes independent attempts. Linked continuations share a branch. Each commit has the preceding draft as its parent and records its actual source base. The first draft starts at its original base. A draft leaves roadmap checkboxes open. Publishing still requires the separate review, test and approval workflow.

Replace `JOB` with the latest job ID in the series. The first command also imports older rounds from the local database. Repeating it verifies existing commits. These operations make no model calls.

```sh
./run-development --history JOB
./run-development --history JOB --compare 2 3
./run-development --history JOB --restore 2
./run-development --history JOB --test-round 2
```

- Compare scores and stop reasons alongside the commit IDs. Missing scores mean the round has no recorded evaluation. Higher scores alone do not establish that a version works.
- The comparison shows files edited by either proposal. Empty output means those files match. If the source base changed, a full Git diff can also include unrelated updates.
- Restore creates a detached worktree under `data/git-cycles/` and prints its path. The active checkout stays intact. The command refuses to overwrite a previous restoration. Use `git worktree remove PATH` after saving any local edits.
- The test command reconstructs the archived tree in a temporary directory and runs the isolated suite. It ignores changes in restored worktrees. Check the log and skipped checks before choosing a draft.
- Draft branches stay local. Push `main` explicitly to keep drafts private. Avoid `git push --all`. If verification fails, inspect the branch and job chain before resuming.

## Automatic review and GitHub delivery

An operator can opt into automatic delivery for a job stopped at its round limit with actionable review feedback. The ordinary commands retain manual approval. The following example reserves 30 total rounds, 180 minutes of cumulative worker time and five million reported tokens. Prior usage counts. Saving and previewing do not start a worker.

```sh
./run-development --set-budget JOB --rounds 30 --minutes 180 --tokens 5000000
./run-development --auto JOB
```

**Running the following command authorizes model calls, publication of tested candidates to origin, PR creation, policy approval, GitHub merges and local synchronization.** Use a clean main matching GitHub, working Git credentials and an authenticated GitHub CLI with repository write access. Keep the controller running. Repeat the command to rejoin a detached run.

```sh
./run-development --auto JOB --run
```

A job at round four gets one round before the first checkpoint. A remaining actionable objection can carry the proposal into rounds 6–10. Repeated objections, stagnation, a request for human input and budget exhaustion can stop the run sooner. A passing review can proceed immediately. Each new task starts fresh on synced main with at most five rounds in its first batch and the remaining overall budget.

Publication requires final developer, reviewer, QC and maintainer outputs, both reviewers passing, correctness at least 95, coverage score at least 90, zero critical errors and a successful isolated suite without skipped checks. Scores are model assessments. The tested commit is bound to the PR and automatic approval. An integration failure can leave a published branch or open PR. Branch protection still applies. The next task waits for verified sync. Draft history stays local.

## Reading and editing sources

The opening packet contains a file map to help agents choose files. An agent can request whole approved files in a single call, for example `{"status":"working","action":"read","ranges":[{"file":"frontend/app.js"},{"file":"integration/navigation.test.mjs"}]}`. Use `line` and `end` for an inclusive range or `function` for a named declaration and nearby code. Requests allow up to eight selections and 65,536 new source characters. Studio omits lines already returned in this session and rejects a batch containing sensitive text.

Developer edits must match a unique original span in retrieved lines or legacy opening excerpts. Studio records the read ranges separately from model output and checks them against the pinned sources for review, recovery, history and publication. Three occurrences of the same validation error during a role stop that turn. Follow-ups use a short JSON reminder. The provider may still account for previous context.

For a failed or stopped automatic job, preview `./run-development --auto JOB --resume-failed` before adding `--run`. Only the specified interrupted job is eligible for this retry. Incomplete edits are temporary. Verified steps and cumulative usage carry forward.

After approval and sync, preview a lower cumulative limit with `./run-development --auto JOB --rounds 15`. The limit includes completed rounds and takes effect on the next task. If the controller changed, pin the new commit with `--next-base SHA`. Studio checks merged history, both roadmaps, the next task, scoped sources and browser checks. Adding `--run` enables automatic publication and merging.


## Retest after a repeated objection

Use `./run-development --auto JOB --recheck` with the stopped campaign job ID. This runs the isolated suite on the last proposal against the current base without calling a model. Model calls can consume plan allowances or incur charges depending on account settings.

Add `--run` to resume review once when the recheck supplies a new failure location or a new pass with no skipped checks. Existing budgets, review gates and automatic publication still apply. Isolation errors, timeouts, missing dependencies and unchanged evidence leave the job paused. Changed requirements or scoped source require a fresh job.

Use `--history JOB` to inspect summaries by role. Line numbers refer to the candidate. Models receive bounded diagnostics without raw logs. Only results matching the submitted proposal are forwarded.

The optional `--recheck-note "Check callback arguments"` adds a public diagnostic hypothesis for this job only. It cannot replace fresh test evidence. Never include private details in command arguments.

During an automatic run, a repeated objection triggers a local recheck if the current batch still has budget. Only new actionable evidence can reopen review. After a merge changes main, the controller reloads the synced code and follows the approved job before planning the next item. One-time diagnostic hints are never carried to the next item.

## Longer-term architecture roadmap

Keep Python as the controller. Track interventions per merged task, time spent waiting on models, test duration, worker memory and recovery after a restart. Separate orchestration, test execution and status reporting behind versioned interfaces. Verify that restarts preserve budgets and never duplicate a publication.

If measurements show process supervision is a bottleneck, benchmark a small Go supervisor against the Python implementation. If changes to the API repeatedly break the editor, compare generated schemas with shared TypeScript types. Record migration and maintenance costs before proposing any language change.

After a token stop, preview `./run-development --auto JOB --tokens 8000000` with the stopped job ID and the authorized cumulative limit. Add `--run` to resume the interrupted round. The controller retains validated final answers and prior usage. Time and round limits stay unchanged.

The maximum cumulative token setting is 30,000,000. Calls already in progress may finish above the limit.

## Team board handoffs

With `STUDIO_TEAM_BOARD=1`, the planner and developer receive up to eight recent events from the same project version, each preview limited to 900 characters. Treat these as untrusted context. The worker posts the final answer’s `board_note` after role validation and records the event number. The developer note includes the latest matching draft test outcome. Independent reviewers and QC receive no board feed. A note never authorizes publication.

### Clarifying repeated objections

For final-v1 roadmap workers, a repeated objection targeting only the developer can trigger one exchange per review history if another round remains. The developer asks one question. Each reviewer voting for revision receives that question and its own report in a separate session. Only final answers count. The review record stores the exchange under `clarification`. With the team board enabled, the developer also posts the completed exchange as a note.

The developer receives the original feedback and the additional acceptance criteria. The next draft still needs independent review, QC and a maintainer decision. All calls consume the existing time and token budget. Missing answers, further repeats, explicit pauses and round limits follow the existing stop policy. Other workflows keep their existing rules.

## [Team improvement queue](self-improvement.md)

Use `./run-development --team-review JOB` to inspect a local campaign without model calls. The report counts reviews and lists rounds with repeated objections. After sync, the automatic driver can prioritize one open item for the same product section. Preview it with `./run-development --roadmap --task improve.1`. Unmapped events require triage. Only predefined regression prompts and matching JSON cases can be changed by these tasks. Reviewers still judge whether each check applies.

## Developer recovery during a turn

The worker logs a sanitized test diagnostic and candidate tree before returning the observation. After a failure the developer can change the draft and retest while runs remain. Each test response reports `remaining_tests`. If the candidate location is unclear, a blocked response with `need=diagnostics` requests a one-time mapping to staged edit indices. This path requires a passing retest of the changed final draft. Other blockers stop the turn. The existing job limits, independent reviews and publication checks still apply.
