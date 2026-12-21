import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from analysis import load_design_file
from design import import_openclaw, validate
from model_catalog import installed_models
from studio_cli import main


class PortabilityTests(unittest.TestCase):
    def test_import_relative_workspaces_without_coordinator(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "worker").mkdir()
            (root / "worker/AGENTS.md").write_text("담당자", encoding="utf-8")
            config = root / "config.json"
            entries = {key: {"workspace": key} for key in ("worker", "reviewer")}
            config.write_text(json.dumps({"agents": {"entries": entries}}))
            agents = validate(import_openclaw(config))["agents"]
            self.assertEqual(agents["worker"]["role"], "담당자")
            self.assertLess(agents["worker"]["x"], agents["reviewer"]["x"])
            self.assertEqual(agents["worker"]["y"], agents["reviewer"]["y"])

    def test_cli_catalog_without_local_launcher(self):
        with tempfile.TemporaryDirectory() as directory, patch("model_catalog.ROOT", Path(directory)), \
                patch("model_catalog.shutil.which", return_value="/bin/openclaw"), \
                patch("model_catalog.subprocess.run") as run:
            run.return_value.stdout = '{"models":[null,{"key":"openai/test"},{"key":"other/test"}]}'
            self.assertEqual(installed_models("openai"), ("openai/test",))
            self.assertEqual(run.call_args.args[0][:3], ["/bin/openclaw", "models", "list"])

    def test_examples_export_and_refuse_overwrite(self):
        for name in ("experiment-analysis", "task-review"):
            source = Path(__file__).parent / "examples" / (name + ".json")
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
                output = Path(directory) / "export"
                args = ["export", str(source), str(output)]
                self.assertEqual(main(args), 0)
                self.assertEqual(load_design_file(output / "design.json"), load_design_file(source))
                self.assertTrue((output / "CODEX_HANDOFF.md").is_file())
                self.assertEqual(main(args), 1)

    def test_wheel_events(self):
        try:
            from app import Studio
        except ModuleNotFoundError as error:
            if error.name in ("tkinter", "_tkinter"):
                self.skipTest("Tk unavailable")
            raise
        for number, delta, expected in ((4, 0, 120), (5, 0, -120), ("??", -2, -2)):
            self.assertEqual(Studio.wheel_delta(SimpleNamespace(num=number, delta=delta)), expected)
