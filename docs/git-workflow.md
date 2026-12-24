# Git workflow implementation plan

1. Pin the starting commit on each new development job. Keep the original design, result and approval linked to the job ID.
2. Rebuild the proposed file from the passing review. Apply it to a temporary Git index and check its path, digest and content. Preserve the main checkout, index and local edits.
3. Test a disposable checkout. On success, create one local branch and one commit. Keep the full reports private under data/. Retry without duplicate commits.
4. Publish only on explicit request. Verify the destination and base, then push one branch and create a pull request with a public-safe summary.
5. Require human approval of the passing job and the reviewed commit before merging. Reject changed refs, preserve remote checks, and synchronize main by fast-forward only.
6. Exercise success, test failure, tampering, stale state and restart using disposable repositories. Do not publish a real test PR.

## Operator guide

[한국어](git-workflow_ko.md) · [Development team](improvement.md)

Start a new job from local `main` with the development team. Keep the same Studio language throughout. Jobs created before commit tracking can still use `--export`. The managed path requires a passing job with a recorded base commit and both reviewer votes. Git commands never start model calls.

Use Linux with Git, Python 3, Bubblewrap (`bwrap` with user and network namespaces enabled), and Node.js 20.10+ for JavaScript. For publishing, authenticate the GitHub CLI (`gh`) and Git separately. Check that the fetch and push URLs for `origin` name the same GitHub repository. Local and remote main must match the job base before publication.

```sh
JOB=replace_with_passing_job_id
python3 scripts/improve.py --git prepare "$JOB"
python3 scripts/improve.py --git status "$JOB"
```

Inspect the reported `tests_log` and use `git show <commit>` with the returned SHA. The candidate suite runs for up to ten minutes with a disposable filesystem, isolated networking and no checkout credentials. Missing isolation or failing tests stop preparation. Check for skipped optional suites, especially browser tests. Fix environment problems and repeat prepare. A changed proposal or stale base needs a new job.

Review the entire diff for secrets and private material before publishing. The pattern check on added lines can miss sensitive data. The next command publishes the branch and PR. The PR body omits prompts, logs and job IDs.

```sh
python3 scripts/improve.py --git pr "$JOB"
```

Review the GitHub checks, then approve the job in Studio under **Jobs**. Copy the full tested commit ID from status after inspecting it. Configure GitHub branch protection for required checks and up-to-date branches. GitHub validates the head SHA on merge, while the base check happens just before the request.

```sh
SHA=replace_with_reviewed_commit_id
python3 scripts/improve.py --git merge "$JOB" --confirm "$SHA"
python3 scripts/improve.py --git sync "$JOB"
python3 scripts/improve.py --next-from "$JOB"
```

Sync requires a clean main checkout and the exact tested tree in the merge commit. It stops on divergence. Use status for local records under `data/git-cycles/`. Keep these records until sync completes. The final command previews the next task. Only a separate live run starts another cycle.

## Branch cleanup

Enable automatic head branch deletion in GitHub repository settings to remove merged PR branches. After a successful Studio sync, the local controller removes its own merged `studio/*` branch only if the tip matches the approved commit and no worktree uses it. It drops the matching remote-tracking ref only after confirming the remote branch is gone. A late remote deletion may leave a stale tracking ref until a pruning fetch. The `development/*` histories used for draft recovery stay local. Check the sync receipt for `retired`, `preserved` or `deferred`.
