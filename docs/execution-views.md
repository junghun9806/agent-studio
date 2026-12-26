# Execution views — implementation plan

[한국어](execution-views_Ko.md)

1. Capture ordered, versioned, sanitized events and organization snapshots for simulations and OpenClaw jobs. Preserve old records. Retain references to existing authorized content without copying raw prompts. Use the same read-only history for the web, API and MCP.
2. Project the organization at a selected event. Deduplicate shared agents, account for ungrouped members, retain directed handoffs and show boundary edges during drill-down. Test nested groups, membership changes and ambiguous evidence.
3. Build a linked flow diagram, collapsible timeline, evidence explorer and metric heatmap with one replay cursor. Support live updates, zoom-dependent detail, navigation by keyboard and localized controls. Keep playback separate from real execution.
4. Independently review privacy, history and aggregation. Run isolated backend, browser and synthetic scale checks. Record actual coverage and limits.

## Walk through a run

Open the research handoffs example and run a simulation. Choose **Execution views** on the result, a simulation history entry or an OpenClaw job. For an active job the viewer polls for new events every two seconds. Closing the viewer leaves the job alone.

- In **Live Flow**, switch from Agents to Groups. Open `visualization`, then `illustration`. The path above the diagram takes you back. External endpoints show where work crosses the boundary. At the top level the shared analyst has a separate card so both branches can include the analyst without doubling traffic.
- Expand a team in **Timeline**. Select an event and switch views to keep that position. The slider and arrows move through saved events. Play advances at 0.5–4 events per second. Live or Latest returns to the newest event. Spacing reflects event order, including reconstructed records. Parallel operations can overlap.
- **Lineage** separates plans, simulated activity and recorded execution. Confirmed skill evidence requires a matching earlier step. A handoff alone cannot establish the source of a sentence. See the [claim tracing guide](claim-tracing.md).
- **Heatmap** counts attributed events, completed steps, repeat completions per agent and outgoing handoffs. A repeat may be intentional. Tokens and step time use reported values. Unknown means no measurement and ≥ indicates a partial sum. Parallel durations can add up to more than elapsed time.

### Read the same history

Use the Studio API with the usual access controls. Request `GET /api/execution/simulation/{id}` or `GET /api/execution/job/{id}`. Append `/{last_seq}` to read later events. MCP exposes `get_execution` with `kind`, `id` and optional `after_seq`. Keep the last sequence per run. A missing historical team stays unknown. The execution feed includes identifiers and metrics and omits input and output bodies. Existing job and simulation records retain their original access rules.
