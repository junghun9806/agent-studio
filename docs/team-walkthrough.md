# Try the team editor

[한국어](team-walkthrough_Ko.md)

Use an example and a new project name for each walkthrough. All three work with live execution off. A simulation uses synthetic responses and saves its own history. Previewing a membership decision alone does not register an agent.

## Compare a skill with a handoff

Open **Projects**, choose the chart comparison example and select the analyst. Compare the charts in the inspector. Both paths use the same labels, values, units and source. The local route gives the analyst a chart procedure. The delegated route sends the same data to a chart agent. This comparison uses scripted responses, so its duration measures local processing. It cannot predict model latency or billing.

In the task editor, copy the existing procedure into a new version and assign it. Preview the proposed route and files, then simulate. Reopen **History** and check the selected version. A plan alone does not prove a model used a skill. The history shows unknown use when evidence is missing. An independent assessment still needs a separate reviewer.

## Trace a handoff

Open the research handoffs example. Inspect the Analysis group and its entry agent. Simulate a short brief. Compare the sequence with the resolved path, then choose **Show on organization**. Select the Analysis group to inspect incoming and outgoing work. Use **Routes** to inspect original endpoints when several connections appear together. Group membership by itself does not create a handoff.

## Preview a temporary reviewer

Save the chart example and open **Automation**. Enable automatic changes for this example, select the analyst as manager, allow the reviewer role and save the policy. Simulate an independent assessment. Look at the decision, affected IDs and membership before and after the report. A project with an equivalent reviewer may reuse an authorized route or block a duplicate.

Only enable persistence when the project should retain roles across runs. Quality here measures whether findings quote the submitted work. It does not measure factual accuracy. Usage arrives after model calls, so a call already in progress can exceed the token threshold. A persistent role uses a dedicated runtime registration for each run. Undo affects local design edits. Removing a membership, deleting a node and changing a live registration have separate effects. A manual unregistration review records intent. Redeployment applies the change.

## Inspect from another client

Use MCP tools `preview_organization`, `preview_skills`, `compare_chart`, `get_membership` and `simulate_membership`. Read the current membership version first. For HTTP clients the same record is available at `GET /api/projects/{id}/membership`. Owner controls remain separate from preview operations. If registration state is uncertain, reconcile it before trying again.

## Try the workflow lab

Open **Lab** in the editor. The seven exercises use built-in synthetic data. You can switch exercises without losing selections. Closing the window clears the practice session, including any team draft saved in the panel.

1. Pin the display width in **Diagnose a missing review**. Predict what needs to change and compare your answer with a passing trace. A missing output record leaves the diagnosis inconclusive.
2. Trace the measurement across two handoffs. Compare a missing delivery with an empty value. Try a valid change in width and a change of units.
3. Test whether both consumers accept a conversion. Remove the scale and check which conclusions are still supported.
4. Pin an instruction revision, choose reviewers and evaluate the four versions of the release report before saving a practice team.
5. Compare the order in which reviewers finish. Inspect the bytes sent to the editor when both replies arrive in a different order.
6. Minimize a stalled review and compare the result after changing one objection ID.
7. Keep the same limits while reserving reviewer capacity. Compare completed reviews and author wait time, including cases where a review starts but cannot finish.

For **recorded bottlenecks**, open **OpenClaw → Jobs** and show a job from the current project version on the organization view. Waiting time reflects observed prerequisite execution. Missing timing is unknown. This view does not predict the duration of unfinished work.
