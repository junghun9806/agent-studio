# C · Debugging and reproducibility

All three proposals use offline synthetic fixtures.

## C1 · Break at the missing handoff

In `parallel-review.json`, the editor receives only the procedure review. The lead pins “evidence must reach editor” and scrubs backward to the first delegation that made delivery impossible. Selecting the missing edge shows whether the manager omitted evidence or the reviewer stopped forwarding. Fork that decision and compare the editor’s reconstructed inputs side by side.

`backend/workflow.py` computes active parents in `Workflow.advance` and assembles inputs in `message`. The proposed debugger traces an absent input back to its cause.

Success means leads identify the responsible sender in under a minute across both cases.

## C2 · Race two schedules

A team designer suspects completion order changes a synthesis brief. Drag reviewer finish markers past each other, then explore all legal orders for the tiny team. Compare editor readiness and exact input bytes. Save any divergent pair as a regression fixture with fixed reviewer replies.

`backend/simulation.py::simulate` previews one path. `backend/workflow.py::Workflow.run` schedules concurrent work. Neither systematically compares schedules.

Success means both legal orders produce identical briefs and a seeded early join yields a reproducible counterexample.

## C3 · Shrink a stalled review

A maintainer needs to explain why an improving draft still paused. Select “Minimize this history” to remove irrelevant synthetic rounds while preserving the pause reason. Open the resulting case to see matching issue IDs highlighted and replay it alongside a control with one changed ID.

`backend/loop.py::evaluate` checks repeated objections before stalled progress. A shareable minimal case would expose that precedence.

Success means another maintainer reproduces the pause and predicts the control outcome from the case alone.
