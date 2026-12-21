# Roadmap development plan

1. Read the committed English roadmap and its Korean translation together. Start with the next numbered milestone. Show the proposed task, scope and cost limits before live use.
2. Give a separate development project a bounded set of source excerpts, a task-specific procedure and acceptance criteria. Keep independent review and the existing model split.
3. Collect one reviewed set of exact edits. Validate file scope and source identity. Include both checklist updates and evidence links in the candidate.
4. Run the isolated suite and prepare one Git branch. Preserve the job ID across interruption. Publish, approve, merge and sync through explicit operator actions.
5. Verify selection, failure handling, repeat execution, approval and progression using local repositories and scripted replies.

[한국어](roadmap-development_ko.md) · [Backlog](ROADMAP.md) · [Git workflow](git-workflow.md)

## Run from the repository root

```sh
./run-development --roadmap
./run-development --roadmap --check
./run-development --roadmap --input
```

These commands preview the next open task, check the isolated tools, and print the exact model input locally. Keep input private. The default order is numbered milestones, then the task routing and agent management proposals. Use `--task agents.1` to prioritize automatic role selection or `--task routing.1` for instructions and skills. IDs use the current section and checkbox position, including completed rows. Keep both languages in the same order.

The selector uses committed main, a file list per milestone and keyword matches within long files. The planner receives selected excerpts, the checkbox, milestone context and a short procedure. It breaks down the work. The developer also receives the original packet via the review policy's `input_agents` list, restricted to direct recipients of the first agent. Other agents follow their configured handoffs. The team uses seven fixed roles and the [development model split](improvement.md). Procedures are supplied as text. Automatic registration and removal remain backlog tasks.

## Start or rejoin a paid cycle

```sh
./run-development --roadmap --run
```

Use Linux, Git, Python 3.10+, Bubblewrap with network namespaces, Node.js 20.10+ for frontend tasks, and authenticated OpenClaw with both models available. Keep main clean. Before submitting a new paid job, Studio checks isolation, saves or reuses the separate **Agent Studio · Roadmap** project, deploys it if there is no deployment and starts its Gateway if needed. If switching deployments, stop existing work and the Gateway, then run `./run-development --deploy`. For missing ChatGPT authentication use `./scripts/openclaw-operator.sh login-chatgpt` with the Gateway stopped. Keep the same language throughout.

One submission allows up to four review rounds with a 20-minute and 1,000,000-token budget. In-flight calls can exceed limits. Ctrl+C detaches the terminal. Repeat the same command to find the latest matching input in SQLite and rejoin it. Check Jobs before using `--run --retry`, which requests a new paid attempt for a finished, unapproved job. A different base commit or input creates a different task identity.

Preview an earlier token stop with `./run-development --continue JOB`. Add `--run` to extend the cumulative token limit to 1,000,000 and reuse the saved steps. The time limit, prior usage and review decisions remain in effect.

The developer proposes up to 12 disjoint edits in existing scoped files including code and regression tests. Both reviewers must pass. Studio applies the changes to an isolated checkout together with evidence links and both roadmap updates. Check the returned test log for skipped checks. The suite must succeed before a branch is created. If tests fail, inspect the log and retry preparation after resolving any environment issue. No automatic paid retry follows a test failure.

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

Sync fast-forwards clean main to the verified merge and previews the next item. The next paid cycle needs another explicit run. A proposed checkmark becomes part of main only on merge.

## Rework a stopped proposal

When both reviews are available and the team now has the missing evidence, inspect the checkpoint before requesting a paid repair.

```sh
./run-development --repair JOB
./run-development --repair JOB --run
```

Use the original Studio language and deployment. Repair accepts a token stop or a request for human input on an unapproved job. It preserves the original record, elapsed time, reported usage and upstream steps. The developer receives the proposal and reviewer objections. Both reviewers and the maintainer must evaluate the revised proposal. Repeating the command rejoins the child job.

If main advanced, the original commit must be an ancestor and both roadmaps and all previously selected source files must be unchanged. The new round uses the current commit and test fixtures. Changes to the original scope require a fresh review. Final Git checks still require an exact match.

The shared brief distinguishes each checkbox from its milestone. For UI work, the editor harness imports a nested team fixture into temporary SQLite. Test interactions in `integration/navigation.test.mjs`. The DOM suite needs jsdom and cannot establish real viewport layout. A reviewer can supply a structured repair for a fixable issue. A human decision still pauses automation.

A repeated objection can be reopened for a developer revision when a new navigation browser test has become available since the previous attempt. Use the latest job ID with `--repair`. The prior usage, elapsed time and round limit still apply. The review uses specific issue IDs when an old job carried a generic feedback label.

The browser probe looks for Playwright in `.venv/browser` at the repository root or its parent, and Chromium in the standard Playwright cache. Only the required packages and Chromium directories are mounted read-only. If missing, run `./scripts/check-browser.sh --install` on the host. The navigation candidate must pass keyboard and language-switch checks in Chromium.
