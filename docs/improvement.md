# Using Agent Studio to improve Agent Studio

[한국어](improvement_ko.md) · [Home](../README.md)

[Manage branches, tests, pull requests and approvals](git-workflow.md)

## Plan

1. Give the team one small goal, a committed source file and any previously accepted follow-up. Keep job data outside Git.
2. Separate planning, design, implementation, quality assurance (QA), code review, quality control (QC) and the final decision. Use the existing scheduler and review policy.
3. Rework a candidate within one job. Preserve upstream decisions unless a reviewer identifies a design or scope problem.
4. Verify the proposed text against its exact source version. Keep source changes, execution of new code and publishing under human control.
5. Carry the accepted result and a proposed next goal into a new cycle. Stop if evidence is missing, the source changed unexpectedly or the budget ran out.

```mermaid
flowchart LR
  P[Planner] --> A[Architect]
  P --> Q[QA test design]
  A --> D[Developer]
  Q --> D
  D --> R[Code reviewer]
  D --> C[QC evidence check]
  Q --> C
  D --> M[Maintainer]
  R --> M
  C --> M
  M -->|Request revision| D
  M -->|Candidate| H[Human review and tests]
  H -->|Accepted change and next goal| P
```

The return arrows describe two control loops. Only the forward handoffs are canvas links. QA defines a failing case before implementation. QC checks what was actually observed. The two reviewers must agree before the maintainer can recommend approval.

## Run the project

| Model | Assignments |
|---|---|
| `openai/gpt-6-astra` | Planner, architect, maintainer |
| `openai/gpt-6-sol` | QA test designer, developer, code reviewer, QC inspector |

The model IDs are explicit. Check account availability before live runs. If necessary update [the project definition](../backend/improvement.py) and save it as a new project. No silent fallback changes the allocation.

```sh
python3 scripts/improve.py
python3 -m unittest backend.test_improvement -v
python3 scripts/improve.py --save
```

The first command uses the production decision engine on synthetic reports in a temporary database. The test uses scripted agent responses, exercises the real scheduler, applies a generated patch to a temporary fixture and checks the next cycle. The third command saves **Agent Studio · Development team** and its review profile. Repeating it reuses the same design and settings. Open it in Projects. In OpenClaw, select Parallel, enable repeated review, then load settings to inspect the policy.

## Review one change

Use the same language for all commands in a cycle. Deploy the saved project, authenticate and start the Gateway as described in the [live setup guide](../README.md#live-runs). Inspect the input locally before adding the live flag.

```sh
python3 scripts/improve.py --file backend/loop.py --goal "Make missing condition fields easier to diagnose"
STUDIO_OPENCLAW_ENABLED=1 python3 scripts/improve.py --run --file backend/loop.py --goal "Make missing condition fields easier to diagnose"
```

The second command sends the selected committed file and goal to the configured models. Watch **OpenClaw → Jobs**. Each job allows four rounds, 20 minutes and 80,000 reported tokens. A retry targeting the developer reuses planning, architecture and QA. The developer, code reviewer, QC inspector and maintainer run again. Passing requires both reviews, correctness ≥95, coverage ≥90 and no outstanding issues or critical errors.

After the job passes, replace the example job ID with the printed ID.

```sh
JOB=replace_with_job_id
python3 scripts/improve.py --export "$JOB"
git apply --stat "data/proposals/$JOB.patch"
cat "data/proposals/$JOB.patch"
```

The exporter accepts one exact replacement in the selected file. It verifies Python syntax for Python files and checks patch applicability. No candidate code runs during export. A passing review is a recommendation. Review the diff and test any changes in an isolated checkout before accepting them. Do not run untrusted test code with access to credentials. Skipped tests remain unverified.

## Start the next cycle

When satisfied, integrate and commit the reviewed change locally, and record approval under **Jobs**. Run the following to inspect the next task.

```sh
python3 scripts/improve.py --next-from "$JOB"
```

The script checks human approval and compares the committed file with the candidate digest. The next input contains the accepted file, the previous job ID and the maintainer's next goal. An empty goal ends the sequence. Adding `--run` with live execution enabled starts a separate paid job with a new budget. The controller never grants itself approval, pushes code or automatically schedules unlimited cycles. This first version accepts a single small UTF-8 code file per cycle and limits each input packet to 24,000 characters.
