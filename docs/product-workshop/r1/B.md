# B · Live operations and sensemaking

All trials use synthetic records.

## B1 · Follow a fact

In Research Handoffs, a lead suspects a display width lost its unit. Select “1280 px” in the designer’s output and pin it across the organization. As steps finish, each branch shows matching excerpts, changed units, or missing evidence. Click the first discrepancy to compare what arrived with what left. Partial text stays provisional.

`frontend/handoffs.js` exposes requests and outputs in `liveRows`. Following one measurement across agents still requires reading each step.

**Target** — Eight of ten leads locate the first unit change within 30 seconds.

## B2 · Disagreement at the merge

In Parallel Review, two reviewers draw opposite conclusions from one passage. Select the passage in the brief to gather linked reviewer quotes side by side. Mark the disagreement and watch the synthesis arrive alongside it. A human marks whether the synthesis addressed both positions.

`frontend/handoffs.js` groups steps by team in `traceRun`. That view leaves operators to reconcile claims sharing a source.

**Target** — Reviewers catch nine of ten seeded omissions before accepting a summary.

## B3 · Change of watch

An incoming operator inherits twelve active jobs. Choose the previous shift’s checkpoint to replay only changes affecting open commitments. Scrub from a claimed task through its explicitly linked job failure to the latest owner. Pin unresolved items for the next shift. Keep unlinked jobs visible separately.

`frontend/board.js` rebuilds current ownership in `teamBoard` on refresh. It lacks a checkpoint tying ownership changes to job outcomes.

**Target** — A replacement operator identifies every failed commitment and its owner within two minutes.
