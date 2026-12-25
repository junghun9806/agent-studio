# Agent Studio

**English** · [Korean guide](README_Ko.md)

Design a team of AI agents on a canvas, test who can hand work to whom, and decide when a human should step in. The local web editor, CLI and MCP server share a project database. OpenClaw runs the agents when you enable live execution.

[Try skill routing, team handoffs and temporary reviewers](docs/team-walkthrough.md)
[Explore a run and replay its handoffs](docs/execution-views.md) · [Trace a claim to its sources](docs/claim-tracing.md)


[User interaction checklist and issue resolutions](docs/user-qa.md) · [UX proposals](docs/ux-ideas/)

![The review lead sends work to a procedure reviewer and an evidence reviewer. Both report to one editor.](docs/images/en/parallel.png)

[Quick start](#quick-start) · [Design a workflow](#design-a-workflow) · [Read the graph](#read-the-graph) · [Review loops](#review-loops) · [Live runs](#live-runs) · [CLI and MCP](#cli-and-mcp)

## Quick start

Use Python 3.10 or newer. The web editor and simulations use the Python standard library. The commands below assume a Linux shell.

```sh
git clone https://github.com/junghun9806/agent-studio.git
cd agent-studio
python3 studio.py serve
```

Open [Studio on localhost](http://127.0.0.1:8765). Keep the terminal open. Stop the server with Ctrl+C.

1. Open **Projects → Parallel review** and click **Save**.
2. Click **Simulate**. Choose `manager → methods → editor` and enter “Check the installation steps and evidence of success.” Click **Run**.
3. Open **History** to inspect the input, output and saved version. Repeat with `manager → evidence → editor`.
4. Try `manager → editor`. The stock design has no direct link, so the simulation stops at the handoff. The completed step remains visible.

<details>
<summary>What a blocked path looks like</summary>

![The manager ran but could not pass work directly to the editor.](docs/images/en/simulation.png)

A simulation walks **one ordered path** and generates placeholder text. It checks routing without a model, a live channel or a provider account. To test the decision rules without a model, use the [review preview](#review-loops).

</details>

**Language.** English is the default. The top bar switches languages and remembers your choice in this browser. You can also open [English](http://127.0.0.1:8765/?lang=en) or [Korean](http://127.0.0.1:8765/?lang=ko) directly. Save edits before switching. Existing project names, prompts and outputs keep their original text. Reopen an example to load its translated content. Use `STUDIO_LANG=ko` for Korean CLI messages and examples.

## Design a workflow

Start with a decision. For example, **can a new teammate install this release from the instructions alone?** One person needs to check step order. Another needs to decide which claims the supplied records actually support. The editor needs both findings to write a useful answer.

### 1. Choose a structure

| Task | Suggested design | What to check |
|---|---|---|
| Turn a request into an action plan | [Task review](agent-designer/examples/task-review.json) · sequential | Can each agent work from the previous answer? |
| Check a release guide from two perspectives | [Parallel review](agent-designer/examples/parallel-review.json) · parallel | Can both reviewers work independently? Who reconciles disagreement? |
| Triage a support request | Adapt Parallel review · selective delegation | Which branches can be skipped? Who handles missing information? |
| Share approved results across teams | [Experiment analysis](agent-designer/examples/experiment-analysis.json) · permissions | Can an analyst see approved results while raw data remains private? |

The last example contains groups and resources but no workflow links. Add links before trying to delegate across agents.

### 2. Give each agent a narrow job

Open **Parallel review**. Select a card and edit **Role**, **Input** and **Expected output**. Use the following as suggested instructions for the release guide.

| Agent ID | Responsibility | Useful output |
|---|---|---|
| `manager` | Extract the relevant steps and quoted facts. Keep assumptions separate. | A short brief with numbered source lines |
| `methods` | Follow the steps as a new user. Identify the first missing prerequisite. | Step number, blocker and proposed change |
| `evidence` | Match each success claim to a supplied log or documented check. | Supported claims, missing proof and source lines |
| `editor` | Resolve disagreements using the supplied evidence. Flag decisions that need a person. | Proposed revision, unresolved issues and next action |

Try this input. The distinction between a command and evidence that it worked is deliberate.

```text
L1  Requires Python 3.10 or newer.
L2  Start the service with python3 studio.py serve.
L3  The guide says startup succeeded. No terminal output is attached.
Question: What should a new user check before accepting this claim?
```

A useful final answer might say “Run the command from the repository root, open the local URL and verify the editor loads. Startup is still unverified because no output was supplied.” This is an illustrative answer. The simulator does not generate that judgment.

### 3. Draw the handoffs

[Canvas shortcuts and verification checklist](docs/canvas-shortcuts.md)

Use **Agent** to add a card, then drag from its right port to the receiver or use **Link**. Select an arrow to describe what should cross it. Stable IDs keep references predictable when a display name changes.

In **Select** mode (V), drag across empty canvas space to select cards. Shift-click toggles individual cards. Drag the selection to move it, or drop it on a group name in the navigation tree to add agents without moving them or changing their access. Previous memberships are kept. Channels cannot join groups. Use **Create group from selection** in Properties for a new group. Use the hand (H) to pan, Escape to cancel a drag and Ctrl+Z to undo.

```mermaid
flowchart LR
    M[Review lead] -->|Brief and excerpts| P[Procedure reviewer]
    M -->|Brief and excerpts| E[Evidence reviewer]
    P -->|Missing step| J[Editor]
    E -->|Unsupported claim| J
```

**What actually travels down a link?** The starting agent gets the run input. One active predecessor supplies its output text. With multiple active predecessors, the receiver gets a JSON object keyed by sender ID. The link labels document the intended handoff. They do not extract fields or attach files.

```json
{
  "methods": "L2 assumes the user is in the repository root.",
  "evidence": "L3 has no startup log. Keep the claim unverified."
}
```

Notice that the editor cannot see the original draft in this example unless a reviewer includes it. For a revision task, add `manager → editor` so the editor can compare the draft with both reviews. The [included demo](scripts/demo-review-loop.py) makes this change and assigns the manager to write the draft.

### 4. Pick how work moves

| OpenClaw mode | Behavior |
|---|---|
| Sequential | Runs the selected chain in order. Each consecutive pair needs a link. |
| Parallel | Runs independent branches when ready. A join waits for its predecessors and runs once. Conflicting access to a writable resource can serialize steps. |
| Selective delegation | A sender returns an output and a list of direct recipients. An empty list ends that branch. A join waits until every potential parent has finished or been skipped. |

For example, a support triage agent could return `{"output":"Check the supplied log","next":["evidence"]}` to skip the procedure branch. Only connected, selected recipients are valid. For a mandatory two-person check, choose parallel execution and configure both reviewers as required.

## Read the graph

| Question | Where to look | What to do |
|---|---|---|
| How is work divided? | Canvas and minimap | Put inputs on the left, independent checks in a column, and the decision on the right. Press **F** to fit. |
| Who can receive a result? | Select an agent → **Access & paths** | Check reachability. A downstream agent may be reachable through several links without being a direct recipient. |
| Who can read or change a resource? | **Manage** and **Access & paths** | Inspect ownership, inherited group grants and individual exceptions. |
| What changed since saving? | **Compare** | Look for new links, lost paths and access changes before saving. |
| What happened in a run? | **History** for simulations, **OpenClaw → Jobs** for live runs | Inspect completed steps, skipped branches, responses, reported usage and review decisions where available. |

Use **V** to select, **H** to pan, the wheel to zoom and the minimap to jump. **Ctrl+Z** undoes an edit, **Ctrl+Shift+Z** redoes it and **Ctrl+S** saves. The diagrams in this guide explain control flow. The screenshots show the bundled editor.

The [roadmap](docs/ROADMAP.md) describes proposed views for browsing nested teams, folding departments and tracing a run across teams. These views are planned work.

## Review loops

A loop answers two separate questions. **Is the result acceptable?** If it is still incomplete, **can an agent fix it with the evidence and budget available?**

```mermaid
flowchart TD
    A[Draft] --> B[Independent reviews]
    B --> C[Final evaluation]
    C --> D{Apply policy}
    D -->|All requirements met| E[Await human approval]
    D -->|Specific fix and budget left| F[Revise assigned work]
    F --> G[Recompute downstream steps]
    G --> C
    D -->|Missing evidence or stop rule| H[Pause for a person]
```

Keep the selected execution graph acyclic, with one starting agent and one final judge. The controller schedules another round. Drawing a return arrow to the writer would introduce a cycle.

### Test the policy without calling a model

```sh
python3 scripts/demo-review-loop.py
```

The demo uses a temporary database. Add `--save` to create a new project in the default database. Open it in **Projects**, then use **OpenClaw → Live run → Parallel → Repeat review until criteria are met → Load settings**.

| Demo case | Expected output | Interpretation |
|---|---|---|
| A reviewer requests a concrete correction | `Preview retry retry` | The writer can fix the outstanding issue. |
| Two critical errors trigger the pause rule | `Preview pause pause_condition` | A person should inspect the evidence first. |
| Scores, reviewers and the evidence rule pass | `Preview pass passed` | The result is ready for human approval. |

For a manual test, save **Parallel review**, select all four agents in parallel mode and enable repeated review. These values are a starting point.

| Setting | Example |
|---|---|
| Shared goal | A new user can reproduce and verify installation. |
| Minimum scores | `accuracy=95, clarity=85` |
| Revision target IDs | `manager` |
| Required reviewer IDs | `methods,evidence` |
| Round, time and token limits | 8 rounds, 20 minutes, 120000 reported tokens |

Open **Preview decision**, set the score to 95 and leave one open issue. Click **Test conditions**. The expected decision is **Review again**. Set open issues to zero and keep all checks passing to see the difference.

![A score of 95 and one open issue lead to another review.](docs/images/en/preview.png)

The preview evaluates one synthetic round. It does not simulate cumulative usage or progress history. **Save settings** persists the policy separately from the design. **Load settings** restores it for a later run.

<details>
<summary>Advanced conditions, disagreements and recovery</summary>

The demo requires reviewer consensus and either logs or an alternative reference. Paste this object into the extra pass condition field.

```json
{
  "all": [
    {"field": "consensus", "op": "eq", "value": true},
    {"any": [
      {"field": "check.logs", "op": "eq", "value": true},
      {"field": "check.reference", "op": "eq", "value": true}
    ]}
  ]
}
```

- The judge reports checks based on supplied evidence. A reported check does not execute a test. Extra conditions cannot override unresolved issues, critical errors, failed required votes or low scores.
- A retry needs stable issue IDs, allowed revision targets and concrete feedback. Only those targets and their descendants run again. A target receives its prior answer and the feedback. Optional progress sharing includes the last three rounds and open issues.
- Repeated issues, lack of progress, missing evidence and usage limits can pause a job. Calls already in flight may exceed the token budget.
- In **Jobs**, resume stopped or failed work, extend cumulative limits when eligible, or request a new review with specific corrections. Approval records a human decision. It does not deliver anything to a channel.

See the [policy evaluator](backend/loop.py) and [review contracts](backend/quality.py).

</details>

## Live runs

OpenClaw is optional. Live runs send the input and agent responses to model providers and may incur charges. Try the simulation first.

1. If needed, run `./scripts/install-openclaw.sh` on Linux with npm. The installer defaults to the current user. Use `--project` for a project-local installation.
2. Stop the ordinary server. Run `STUDIO_OPENCLAW_ENABLED=1 python3 studio.py serve` and open the private URL printed in the terminal. Keep the complete URL private.
3. Save the project. Under **OpenClaw → Setup & deployment**, select an available model, review agent overrides and deploy. Stop active jobs and the Gateway before replacing a deployment.
4. Follow the authentication prompt for your provider. For a ChatGPT sign-in deployment, run `./scripts/openclaw-operator.sh login-chatgpt` in another terminal at the project root while jobs and the Gateway are stopped. This login is shared by deployments of the same local user.
5. Start the Gateway. In **Live run**, select a mode, verify the starting agent and branches, review the input and confirm the run. Follow progress in **Jobs**.

Access shown in the design is calculated from the project. Real folder mounts require operator approval. Deployments with resources require Docker. Channel delivery is a separate operator action.

## Development team

[Use Studio to improve its own code](docs/improvement.md) with a seven-agent project. Astra plans, designs and makes the final recommendation. Sol handles implementation, QA, code review and QC. Run `python3 scripts/improve.py` to preview the rules without model calls.

[Manage branches, tests, pull requests and approvals](docs/git-workflow.md)

[Find reusable skills by symptom and review Workshop drafts](docs/skill-catalog.md)

[Run a roadmap item](docs/roadmap-development.md) with `./run-development --roadmap`. Preview the selected files and limits before adding `--run` for a paid cycle. Use `./run-development --history JOB` to save and compare [local draft commits](docs/roadmap-development.md#local-draft-history) across review rounds.

## CLI and MCP

The web editor, CLI and MCP tools use `data/studio.sqlite3` by default. These commands can run with the web server stopped.

```sh
python3 studio.py tool list
python3 studio.py tool get_example '{"name":"parallel-review"}'
python3 studio.py tool list_projects
python3 agent-designer/studio_cli.py analyze agent-designer/examples/experiment-analysis.json
```

**Try two paths from a script.** This example creates a temporary database, loads the bundled design and verifies a permitted and a blocked path. Run it from the repository root.

```sh
python3 - <<'PY'
import json, subprocess, sys, tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as folder:
    db = str(Path(folder) / "demo.sqlite3")
    def call(tool, **args):
        cmd = [sys.executable, "studio.py", "tool", "--db", db, tool, "-"]
        return json.loads(subprocess.check_output(cmd, input=json.dumps(args).encode()))

    project = call("create_project", **call("get_example", name="parallel-review"))
    for path, expected in [(["manager", "methods", "editor"], "succeeded"),
                           (["manager", "editor"], "blocked")]:
        run = call("simulate_path", project_id=project["id"], version=project["version"],
                   path=path, input="Check installation steps")
        print(path, run["status"])
        assert run["status"] == expected
PY
```

For an AI client, run `python3 scripts/mcp-config.py` and copy the generated configuration into your MCP client. It contains local paths. The default is read-only. Use `--write` for editing and simulations. Add `--openclaw` only when the client may launch live jobs.

| Client goal | Tool sequence |
|---|---|
| Inspect access | `list_projects` → `get_project` → `analyze_project` |
| Change a role | `preview_agent_edit` → inspect the diff → `edit_agent` with the saved version |
| Check a proposed design | `analyze_design` → `compare_designs` → `save_project` |
| Test a policy | `get_loop_profile` → `openclaw_preview` → `save_loop_profile` |

On a version conflict, reload and compare before saving. For HTTP integrations, start the local server and inspect `GET /api/projects`, `POST /api/designs/analyze` and the [route definitions](backend/service.py). See [agent_tools.py](agent_tools.py) for argument schemas.

## Desktop, storage and testing

- **Desktop** — Run `python3 agent-designer/app.py` with Tk installed. It edits design files. Use JSON export and import to move between the desktop and web editors. For Korean labels use `STUDIO_LANG=ko python3 agent-designer/app.py`.
- **Privacy** — The server listens on loopback. Project content, prompts and run records can be stored locally in plain text. Keep credentials, database copies, private URLs and provider configuration out of prompts and Git. Review exported JSON before sharing it.
- **Backup** — `python3 studio.py backup /tmp/studio-backup.sqlite3` creates a new database snapshot. Use a private location and a new file name. This does not archive external workspaces.
- **Tests** — Run `./scripts/test.sh` for the Python suite and available JavaScript and browser checks. Node.js runs graph tests, jsdom enables DOM tests, and Python Playwright with Chromium enables browser tests. Use `./scripts/check-browser.sh --install` to prepare a local browser test environment.

| Symptom | First check |
|---|---|
| A branch never runs | Check the selected nodes, direct links and delegation choices. |
| The final judge missed the original text | Add a direct link from the writer or include the exact passage in the review brief. |
| High scores still lead to a pause | Inspect open issues, required votes, missing checks, repeated issues and budget limits. |
| An edited project cannot run live | Save it and check that the deployed version matches the saved version. |

## Team board

Save the design and open **Board**. Post an announcement, leave a note, or create a subtask. A teammate can claim an open task, or you can assign it. The owner can release it or enter a result, check outcome and commit reference in the message box and press **Completed**. Refresh to see other writers. Each saved version has its own feed. Earlier versions remain readable by API.

The [Claude Fable team experiment](https://claude.dev/blog/safely-scaling-multi-agent-teams-with-fable-5-2/) inspired this workflow. Studio uses an append-only SQLite event log. Concurrent claims serialize in a transaction. The first succeeds and the others receive HTTP 409. Use a single trusted operator environment. Browser and MCP author names are selected labels, not authenticated identities. Keep secrets and private inputs out of notes.

- Read with MCP `board_read(project_id, version, cursor)` or GET `/api/projects/{id}/board/{version}/{cursor}`. Start at zero and follow the returned cursor while more is true. Each page includes up to 100 events and a summary of the ten most recent OpenClaw jobs.
- Write with MCP `board_post(project_id, version, kind, actor, target, task, body)` or POST the last five fields to `/api/projects/{id}/board/{version}`. Use an agent ID or `@operator` as actor. Use task 0 for announce, note and task. For assign, claim, release and landed, supply the task's creation sequence. Only assign uses a target agent ID. Otherwise pass an empty target string.
- To allow roadmap Planner and Developer turns to request this shared context, run `STUDIO_TEAM_BOARD=1 ./run-development --roadmap --run` under the usual live-run prerequisites. This starts live work and can consume model quota. The worker binds authorship and project version. Other roles keep their existing inputs. The board does not approve changes, merge code or bypass tests. Only enable it when board contents may be shared with those models.
