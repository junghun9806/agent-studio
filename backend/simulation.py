"""Preview selected handoffs, task choices and team changes without a runtime."""

from . import designer, workflow


def simulate(design, path, value, route=None, *, decisions=None, policy=None, members=None):
    """Return the path result and simulated team events for one saved run."""
    from . import handoffs, skills

    path = handoffs.resolve(design, path)
    status, steps, error = designer.simulate(design, path, value)
    # A channel receives input but never owns a task or manages the team.
    agents = [node for node in path if node in design["agents"]]
    plan = None
    # Preserve partial progress and the original edge error on blocked paths.
    if route is not None and status == "succeeded":
        try:
            plan = workflow.plan_route(design, agents, "sequential", route)
        except workflow.Problem as exc:
            raise ValueError(str(exc)) from exc

    for index, step in enumerate(steps):
        if index == 0 and plan:
            step["plan"] = skills.history(plan)
        else:
            choice = None
            if index + 1 < len(steps):
                choice = {"kind": "handoff", "target": steps[index + 1]["agent"]}
            step["plan"] = skills.plan(design, step["agent"], choice)

    events = []
    if decisions is not None and status == "succeeded":
        from . import dynamic
        events = dynamic.preview(design, policy, decisions, members=members, path=agents)
        # An explicit task route takes precedence. Keep every additional
        # planned selection in the event log without claiming execution.
        by_agent = {step["agent"]: step for step in steps}
        for event in events:
            if "plan" in event:
                step = by_agent[event["actor"]]
                if step["plan"]["kind"] == "direct" and not (route and step is steps[0]):
                    step["plan"] = event["plan"]
    return status, steps, error, events
