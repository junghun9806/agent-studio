# D · Economics and organizational learning

## D1 · Fund outcomes across teams

Two directors need the same analyst before Friday. On a weekly planning board, drag one analyst slot from Icons to Research. Watch both queues replay synthetic arrivals, highlighting the exact deliverable displaced and the expected change in accepted work. Save a proposed schedule for human review.

`agent-designer/examples/nested-teams.json` shows one analyst in two groups. `backend/budgets.py` limits a single run. Neither shows the opportunity cost across projects.

**Success** More priority deliverables accepted on time under identical token and staffing limits, with no increase in overdue routine work.

## D2 · Trace the value of a review

An editor suspects duplicate work. Select a claim in the final report and trace which reviewer first caught a seeded error, who corroborated it and whether the correction survived synthesis. Toggle a second synthetic batch with independent briefs. Keep both reviews mandatory.

`agent-designer/examples/parallel-review.json` routes two reviews to an editor. `frontend/automation.js` displays budget impact. The missing link is cost per distinct correction reaching the reader.

**Success** Fewer tokens per corrected error with unchanged critical error detection on held-out briefs.

## D3 · Test whether a lesson travels

After repeated objections, a team lead wants another department to benefit. Turn a synthetic failure into a teaching case. Invite a second team to predict the failure, reveal the lesson, then test an unfamiliar case against an uncoached control. Pin the contexts where the lesson failed beside its recommendation.

`backend/team_learning.py` maps repeated objections to predefined checks. It lacks evidence of transfer between teams.

**Success** Lower recurrence on unseen cases one week later without more false alarms.
