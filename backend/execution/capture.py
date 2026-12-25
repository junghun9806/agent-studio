"""Translate host records to replay candidates. The store/history boundary validates them."""

from collections import defaultdict, deque

from . import store


def _team(design):
    if not design or not isinstance(design.get("agents"), dict):
        return None
    return {
        "agents": list(dict.fromkeys([*design["agents"], *design.get("members", {})])),
        "groups": [dict(id=name, parent=group.get("parent"), agents=list(group.get("agents", [])))
                   for name, group in design.get("groups", {}).items()],
    }


def _metrics(step):
    usage = step.get("usage") or {}
    tokens = usage.get("total", step.get("tokens"))
    if tokens is None and all(type(usage.get(k)) is int and usage[k] >= 0 for k in ("input", "output")):
        tokens = usage["input"] + usage["output"]
    return {k: v for k, v in (("tokens", tokens), ("duration_ms", step.get("duration_ms")))
            if type(v) is int and v >= 0}


def _plan(events, key, agent, route):
    if not route:
        return
    kind = route.get("kind")
    plan = dict(key=key, type="plan", basis="planned", agent=agent, status=kind)
    if kind == "skill":
        plan["skill"] = route.get("skill")
    elif kind == "handoff":
        plan.update(source=agent, target=route.get("target"))
    events.append(plan)


def _changes(events, changes, basis, reports=(), *, plans=None, actors=()):
    # Report records name both participants. Match in dispatch order, even
    # when independent callers finish out of order. Never inspect report text.
    pending = defaultdict(deque)
    for index, report in enumerate(reports):
        pending[report["actor"], report["agent"]].append((index, report))
    for index, change in enumerate(changes):
        key = f"team:{index}"
        actor, agent = change.get("actor"), change.get("agent")
        action = change.get("action")
        if action in ("register", "remove", "promote", "retire"):
            joining = action in ("register", "promote")
            # Persistent members are also registered and released per job.
            persistent = ((joining and agent in change.get("before", [])) or
                          (not joining and agent in change.get("after", [])))
            kind = "status" if persistent else ("join" if joining else "leave")
            events.append(dict(key=key, type=kind, basis=basis, agent=agent, status=action))
        elif change.get("plan"):
            if plans and change["plan"] == plans.get(actor):
                del plans[actor]  # simulation.simulate copied the first choice onto this step
            else:
                _plan(events, key, actor, change["plan"])
        elif action in ("blocked", "direct", "reuse"):
            event = dict(key=key, type="status", basis=basis, status=action)
            if actor in actors:
                event["agent"] = actor
            events.append(event)
        if change.get("dispatch") and action in ("register", "reuse"):
            if basis == "simulated":
                events.append(dict(key=key+":send", type="handoff", basis=basis, source=actor, target=agent))
            elif pending[actor, agent]:
                number, report = pending[actor, agent].popleft()
                events.append(dict(key=key+":send", type="handoff", basis=basis, source=actor, target=agent))
                events.append(dict(key=f"report:{number}", type="step", basis=basis,
                                   agent=agent, status="completed", **_metrics(report)))


def simulation_data(run):
    design = run.get("design") or {}
    events = []
    plans = {}
    path = run.get("path") or []
    source = path[0] if path and path[0] in design.get("channels", {}) else None
    for index, step in enumerate(run.get("steps", [])):
        key, agent = f"step:{index}", step["agent"]
        if source:
            events.append(dict(key=key+":in", type="handoff", basis="simulated", source=source, target=agent))
        plans[agent] = step.get("plan")
        _plan(events, key+":plan", agent, plans[agent])
        events.append(dict(key=key, type="step", basis="simulated", agent=agent, status="completed"))
        source = agent
    _changes(events, run.get("events", []), "simulated", plans=plans.copy(), actors=plans)
    events.append(dict(key="result", type="status", basis="simulated", status=run.get("status")))
    return _team(design), events


def _parents(job, design):
    path = job.get("path", [])
    if job.get("mode", "sequential") == "sequential":
        return {b: [a] for a, b in zip(path, path[1:])}
    parents = {}
    for edge in (design or {}).get("connections", []):
        if edge["source"] in path and edge["target"] in path:
            parents.setdefault(edge["target"], []).append(edge["source"])
    return parents


def attempt(job, round_number):
    """A restart invalidates completed steps within the same numbered round."""
    return sum(1 for e in job.get("escalations", [])
               if e.get("round") == round_number and e.get("reason") not in ("failed_checks", "manual_revision"))


def job_data(job, design=None):
    events = []
    status = job.get("status")
    path = job.get("path") or []
    if status == "running":
        events.append(dict(key="running", type="status", basis="observed", status=status))
    if path:
        _plan(events, "route", path[0], job.get("route"))
    parents = _parents(job, design)
    revisions = {review.get("round"): review.get("targets", [])
                 for review in [*job.get("reviews", []), *job.get("notes", [])]}
    reused = job.get("_execution_reused", {})
    # Old resume/seed records do not identify their copied prefix. Keep the
    # checkpoint identities without charging work or claiming new evidence.
    ambiguous = not reused and ("resumed_from" in job or "seed_job" in job)
    first = reused.get("round", 1)
    previous = {}
    rounds = job.get("rounds", [])
    for number, steps in enumerate([*rounds, job.get("steps", [])], 1):
        done = {}
        # Even byte-identical replies count when a revision invalidated the
        # vertex. Its descendants execute again in workflow completion order.
        revised = set(revisions.get(number - 1, []))
        current = number == len(rounds) + 1
        generation = attempt(job, number)
        prefix = f"round:{number}:{generation}:"
        active = job.get("running_agents", []) if current and status in ("running", "stopping") else []
        for index, step in enumerate([*steps, *(dict(agent=a) for a in active)]):
            agent = step["agent"]
            key = prefix + agent
            running = agent in active
            if any(parent in revised for parent in parents.get(agent, [])):
                revised.add(agent)
            if number < first or (number == first and generation == reused.get("attempt", 0)
                                  and index < reused.get("steps", 0)):
                done[agent] = step
                if number == first:
                    events.append(dict(key=key, type="status", basis="observed",
                                       agent=agent, round=number, status="reuse"))
                continue
            if not running and agent not in revised and previous.get(agent) == step:
                # quality.advance keeps unchanged vertices in the next round.
                done[agent] = step
                continue
            if ambiguous and not running:
                done[agent] = step
                events.append(dict(key=key, type="status", basis="observed", agent=agent,
                                   round=number, status="unknown"))
                continue
            sources = parents.get(agent, [])
            if job.get("mode") == "delegate":
                sources = [a for a in done if agent in done[a].get("next", [])]
            for source in sources:
                if source in done:
                    events.append(dict(key=key+":in:"+source, type="handoff", basis="observed",
                                       source=source, target=agent, round=number))
            if running:
                events.append(dict(key=key+":start", type="status", basis="observed",
                                   agent=agent, round=number, status="running"))
                continue
            done[agent] = step
            route = step.get("route") or {}
            if route and not (number == 1 and job.get("route")):
                _plan(events, key+":plan", agent, route)
            events.append(dict(key=key, type="step", basis="observed", agent=agent,
                               round=number, status="completed", **_metrics(step)))
            if route.get("kind") == "skill" and route.get("agent") == agent and route.get("use") == "confirmed":
                events.append(dict(key=key+":skill", type="evidence", basis="observed", agent=agent,
                                   round=number, skill=route["skill"], status="confirmed", ref_key=key))
        previous = done
        if current:
            for agent in job.get("skipped", []):
                events.append(dict(key=prefix+agent+":skip", type="status", basis="observed",
                                   agent=agent, round=number, status="skipped"))
    if not ambiguous:
        _changes(events, job.get("team_events", [])[reused.get("changes", 0):], "observed",
                 job.get("team_outputs", [])[reused.get("reports", 0):], actors=path)
    if status != "running":
        events.append(dict(key=f"result:{status}", type="status", basis="observed", status=status))
    return _team(design), events


def simulation(db, run):
    return store.append(db, "simulation", run["id"], run.get("version"), run["status"],
                        *simulation_data(run), team_version=run.get("team_version"))


def job(db, job, design=None):
    return store.append(db, "job", job["id"], job.get("version"), job["status"],
                        *job_data(job, design), team_version=job.get("team_version"))
