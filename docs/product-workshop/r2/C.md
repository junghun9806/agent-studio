# C · Round two

## Challenges

**B1** A designer and an analyst both mention “1280 px” for different displays. One drops the unit while the other preserves it. Matching text across branches can falsely reassure the lead. Ask the lead to identify the display and source passage before following the measurement. That adds a click and reduces ambiguity.

**E2** An editor requires both reviews. If the manager skips the evidence reviewer, every delivered brief can pass its field checks. Testing every possible edge unconditionally would also flag legitimate optional branches. Consumers need a way to specify when delivery is required.

## P-C · Diagnose a missing review

Combine E2 consumer tests, B1 fact tracking and C1 delegation replay.

In Parallel Review, the editor pins a fictional display’s width and marks evidence delivery mandatory for briefs containing measurements. A lead runs a rehearsal and opens the first failed expectation. The view highlights where delegation stopped or shows the reviewer’s input and output around the lost unit. The lead predicts which change would restore the evidence, then reveals a paired passing trace.

**Pilot** Use four offline synthetic traces covering manager omission, reviewer omission, unit loss and a valid optional skip.

**Prerequisite** Each fixture links a source ID, expected recipient, delivery condition and recorded delegation choices.

**Guardrail** Keep both traces read-only. Label missing records inconclusive and never infer what a skipped reviewer would have written.

**Metric** Eight of ten leads locate all three seeded failures within two minutes without flagging the optional skip.
