# E · Governing large AI teams

## E1 · Joint review for shared agents

In the Nested Teams example, Analysis wants to change the Result Analyst’s remit. Structure also depends on that analyst through membership alone.

Select the analyst and open a proposal. Show each team lead the changed responsibilities and effective access side by side. Collect independent decisions on the same revision. A changed proposal reopens review. Only the authorized owner can apply it.

`backend/organization.py::_memberships` distinguishes affiliation from access. Its comparison lacks a shared decision record across affected teams.

**Signal** — Every affected lead sees the synthetic change, and no stale decision counts toward approval.

## E2 · Consumer tests for handoffs

Research revises a brief that twelve downstream teams consume. Each consumer pins a sample and required fields to its incoming route.

Choose **Rehearse release** to replay synthetic briefs across all consumers. Open a failing edge to compare the missing field against its consumer’s example and assign the fix.

`backend/handoffs.py::validate` checks that input and output descriptions are strings. It cannot establish compatibility across releases.

**Signal** — Leads identify every seeded breaking change and its affected consumers before release.

## E3 · Reserved capacity for independent review

Parallel authors can exhaust a shared run budget before reviewers start.

On a rehearsal timeline, drag one registration into a protected review allocation. Replay a burst of requests and inspect which authors queue, who gets the next slot and why. Keep all existing limits and authorization checks.

`backend/budgets.py::Budget` pools capacity across branches without guaranteeing a particular team a turn.

**Signal** — Across synthetic bursts, measure reviewer start rate and author wait time under identical limits.
