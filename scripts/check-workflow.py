"""Validate the v2 graph using a temporary DB. Live mode makes four real model requests."""
from pathlib import Path
import argparse
import json
import os
import secrets
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent_tools import invoke
from backend.service import Service
from backend.runtime import DEFAULT_MODEL


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use the account's subscription for four synthetic turns.")
    parser.add_argument("--delegate", action="store_true", help="Require the manager to select both reviewers.")
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.update(STUDIO_OPENCLAW_ENABLED="1", STUDIO_OPENCLAW_AUTH="siwc",
                      STUDIO_OPENCLAW_PORT=os.getenv("STUDIO_OPENCLAW_TEST_PORT", "18899"))
    os.environ.pop("STUDIO_OPENCLAW_POLICY", None)
    with tempfile.TemporaryDirectory(prefix="studio-graph-") as folder:
        service = Service(Path(folder) / "check.sqlite3")

        def call(tool, **data):
            result = invoke(service, tool, data)
            if result.get("http_status", 200) >= 400:
                raise SystemExit(tool+" — "+result["error"])
            return result

        design = call("get_example", name="parallel-review")["design"]
        roles = {
            "manager": "Pass the incoming string exactly unchanged to both methods and evidence.",
            "methods": "Append -M to the incoming string and pass the result to editor.",
            "evidence": "Append -E to the incoming string and pass the result to editor.",
            "editor": "Return the methods value and evidence value separated by a single | with no spaces or quotes.",
        }
        for key, task in roles.items():
            design["agents"][key].update(role=task+" Output only the result. If asked for JSON use the result as output.",
                                         input="Test string or JSON.", output="Test result only.")
        project = call("create_project", design=design)
        ref = {"project_id":project["id"], "version":project["version"]}
        dep = call("openclaw_deploy", **ref, model=DEFAULT_MODEL)
        if not dep["deployment"].get("streaming"):
            raise SystemExit("Streaming endpoint is disabled.")
        print("Workflow configuration validated", flush=True)
        if not args.live:
            return
        if dep.get("authenticated") is not True:
            raise SystemExit("Check shared ChatGPT OAuth first.")
        job = None
        try:
            call("openclaw_gateway", action="start")
            nonce = "TEST-" + secrets.token_hex(4)
            job = call("openclaw_workflow", **ref, path=list(roles), mode="delegate" if args.delegate else "parallel",
                       stream=True, input=nonce)
            last = None
            while job["status"] in ("running", "stopping"):
                progress = (job["running_agents"], len(job["steps"]))
                if progress != last:
                    print(f"Running {progress[0]} · completed {progress[1]}/4", flush=True)
                    last = progress
                time.sleep(.5)
                job = call("openclaw_job", job_id=job["id"])
            values = {step["agent"]:step["output"] for step in job["steps"]}
            if job["status"] != "succeeded":
                raise SystemExit(job["error"] or "Job interrupted")
            if values != {"manager":nonce, "methods":nonce+"-M", "evidence":nonce+"-E",
                          "editor":nonce+"-M|"+nonce+"-E"}:
                raise SystemExit("Graph output differs from the synthetic test expectation.")
            print("Streamed fan-out and join verified.")
        finally:
            if job and job["status"] in ("running","stopping"):
                call("openclaw_stop",job_id=job["id"])
                for _ in range(180):
                    if call("openclaw_job",job_id=job["id"])["status"] not in ("running","stopping"):
                        break
                    time.sleep(.25)
            call("openclaw_gateway",action="stop")


if __name__ == "__main__":
    main()
