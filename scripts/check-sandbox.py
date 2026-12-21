"""Verify a disposable OpenClaw deployment without starting a Gateway or calling a model."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.deployment import build_deployment
from backend.openclaw_cli import execute, RuntimeErrorResponse

EXPECTED = {
    "experimenter": ({"experiment-raw": True, "experiment-results": True}, {"read", "write", "edit"}),
    "analyst": ({"experiment-results": False, "analysis-notes": True}, {"read", "write", "edit", "exec"}),
    "reviewer": ({"experiment-results": False, "analysis-notes": False}, {"read"}),
    "external-analyst": ({}, set()),
}

# This independent Python probe runs only inside disposable Docker containers.
PROBE = """
from pathlib import Path
import json, os, sys
assert os.getuid() != 0
assert not Path('/var/run/docker.sock').exists()
assert set(os.listdir('/sys/class/net')) == {'lo'}
for key, mode in json.loads(sys.argv[1]).items():
    folder = Path('/resources') / key
    if mode is None:
        assert not folder.exists(), key
        continue
    assert (folder / 'input').read_text() == key
    try:
        (folder / sys.argv[2]).write_text('ok')
    except OSError as error:
        import errno
        assert error.errno == errno.EROFS and not mode, key
    else:
        assert mode, key
"""


def check_docker(folder, config):
    docker = config["agents"]["defaults"]["sandbox"]["docker"]
    if not shutil.which("docker"):
        sys.exit("Docker CLI missing. Container checks did not run.")
    if os.getuid() == 0:
        sys.exit("Run the Docker checks as a non-root user.")
    names = {name for grants, _ in EXPECTED.values() for name in grants}
    for name in names:
        (folder / "resources" / name / "input").write_text(name)
    for key, (grants, _) in EXPECTED.items():
        cmd = ["docker", "run", "--rm", "--pull=never", "--read-only", "--network=none",
               "--security-opt=no-new-privileges", "--cap-drop=ALL", "--user", f"{os.getuid()}:{os.getgid()}",
               "--memory", docker["memory"], "--cpus", str(docker["cpus"]), "--pids-limit", str(docker["pidsLimit"])]
        for bind in config["agents"]["entries"][key]["sandbox"]["docker"]["binds"]:
            cmd.extend(["--volume", bind])
        modes = {name: grants.get(name) for name in names}
        cmd.extend(["--entrypoint", "python3", docker["image"], "-I", "-c", PROBE, json.dumps(modes), key])
        subprocess.run(cmd, check=True, timeout=60)
        for name in names:
            output = folder / "resources" / name / key
            if output.exists() != bool(grants.get(name)):
                sys.exit(f"Docker write check failed for {key}/{name}")
        print(f"PASS  Docker  {key}", flush=True)


def check(base, docker):
    design = json.loads((ROOT / "agent-designer/examples/experiment-analysis.json").read_bytes())
    design["agents"]["analyst"]["skills"]["studio-check"] = "Read the synthetic observations."
    os.environ.pop("STUDIO_OPENCLAW_POLICY", None)
    args = (18899, secrets.token_hex(32), "openai/gpt-5")
    first = build_deployment(design, base / "preview", *args)
    policy = base / "policy.json"
    policy.write_text(json.dumps({"design_sha256": first["design_sha256"],
                                  "skills": {"analyst": ["studio-check"]}, "exec": ["analyst"]}))
    os.environ["STUDIO_OPENCLAW_POLICY"] = str(policy)
    folder = base / "check"
    build_deployment(design, folder, *args)
    config = json.loads((folder / "openclaw.json").read_bytes())
    if not execute(folder, "config", "validate", "--json", timeout=90).get("valid"):
        sys.exit("OpenClaw rejected the generated configuration.")
    for key, (grants, allowed) in EXPECTED.items():
        info = execute(folder, "sandbox", "explain", "--agent", key, "--json", timeout=90)
        box = info["sandbox"]
        tools = box["tools"]
        effective = set() if "*" in tools["deny"] else set(tools["allow"]) - set(tools["deny"])
        mounts = {(m["hostRoot"], m["containerRoot"], m["writable"])
                  for m in box["workspaceMounts"] if m["source"] == "bind"}
        expected = {(str(folder / "resources" / name), "/resources/" + name, write)
                    for name, write in grants.items()}
        if (info["agentId"] != key or info["elevated"]["enabled"] or not box["sessionIsSandboxed"]
                or box["backend"] != "docker" or box["scope"] != "agent" or box["workspaceAccess"] != "none"
                or box["refusedBinds"] or mounts != expected or effective - {"view_image"} != allowed):
            sys.exit(f"Unexpected OpenClaw sandbox policy for {key}.")
        print(f"PASS  OpenClaw sandbox explain  {key}", flush=True)
    if docker:
        check_docker(folder, config)
    else:
        print("SKIP  Docker mount and Python checks (use --docker).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true", help="Also probe synthetic mounts with a local Docker image.")
    options = parser.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="studio-sandbox-") as tmp:
        try:
            check(Path(tmp).resolve(), options.docker)
        except RuntimeErrorResponse as error:
            sys.exit(str(error))
