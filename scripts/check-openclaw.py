"""Exercise a disposable Studio deployment with the installed CLI, without connecting channels."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.service import Service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=os.getenv("STUDIO_OPENCLAW_MODEL"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--config-only", action="store_true", help="Validate generated config without starting a Gateway.")
    mode.add_argument("--live", action="store_true", help="Make three potentially billable calls using synthetic inputs.")
    args = parser.parse_args()
    if not args.model:
        parser.error("Specify --model provider/model.")
    os.umask(0o077)
    os.environ["STUDIO_OPENCLAW_ENABLED"] = "1"
    os.environ.pop("STUDIO_OPENCLAW_POLICY", None)
    os.environ.pop("STUDIO_OPENCLAW_IMPORT", None)
    os.environ["STUDIO_OPENCLAW_PORT"] = os.environ.get("STUDIO_OPENCLAW_TEST_PORT", "18899")
    with tempfile.TemporaryDirectory(prefix="studio-check-") as folder:
        service = Service(Path(folder) / "test.sqlite3")

        def call(route, data=None):
            status, result = service.request("GET" if data is None else "POST", "/api/" + route,
                                             json.dumps(data).encode() if data is not None else b"")
            if status >= 400:
                raise SystemExit(f"{route} ({status}): {result['error']}")
            return result

        info = call("openclaw/status")
        if not info["installed"]:
            sys.exit("OpenClaw CLI unavailable. Run scripts/install-openclaw.sh or set STUDIO_OPENCLAW_BIN.")
        print("CLI", info["version"], flush=True)
        design = json.loads((ROOT / "agent-designer/examples/task-review.json").read_bytes())
        # No agent knows the initial nonce or the other agents' suffixes in advance.
        path = ["search-planner", "evidence-reviewer", "review-writer"]
        challenge = "CHECK-" + secrets.token_hex(4)
        expected = challenge
        outputs = {}
        for agent_id, suffix in zip(path, ("-A", "-B", "-C")):
            agent = design["agents"][agent_id]
            agent.update(role=f"Append the literal suffix {suffix} to the incoming string. "
                              "Return only that concatenated string, with no quotes, markup, or commentary.",
                         input="A single string.", output="The concatenated string.")
            expected += suffix
            outputs[agent_id] = expected
        for edge in design["connections"]:
            edge.update(input="Pass the exact result unchanged.", output="One string.")
        project = call("projects", design)
        ref = {"project_id": project["id"], "version": project["version"]}
        call("openclaw/deploy", dict(ref, model=args.model))
        print("Configuration validated", flush=True)
        if args.config_only:
            return
        job = None
        try:
            health = call("openclaw/gateway", {"action":"start"})
            if not health["gateway"]["healthy"]:
                sys.exit("Gateway not ready")
            print("Gateway healthy", flush=True)
            if args.live:
                job = call("openclaw/run", dict(ref, path=path, input=challenge))
                while job["status"] in ("running", "stopping"):
                    time.sleep(1)
                    job = call("openclaw/jobs/" + job["id"])
                if job["status"] != "succeeded" or len(job["steps"]) != 3:
                    sys.exit(job["error"] or "Incomplete workflow")
                for agent, step in zip(path, job["steps"]):
                    if step["agent"] != agent or step["output"] != outputs[agent]:
                        sys.exit(f"Unexpected handoff result for {agent}. The three-step check failed.")
                    print(f"{agent}: handoff verified", flush=True)
                print("Three model turns and ordered handoffs verified", flush=True)
            else:
                print("Model calls skipped. Use --live only after approving potential costs.")
        finally:
            if job and job["status"] in ("running", "stopping"):
                route = "openclaw/jobs/" + job["id"]
                call(route + "/stop", {})
                for _ in range(60):
                    if call(route)["status"] not in ("running", "stopping"):
                        break
                    time.sleep(.2)
            call("openclaw/gateway", {"action": "stop"})


if __name__ == "__main__":
    main()
