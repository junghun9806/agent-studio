import base64
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from analysis import load_design_file
from design import export_design, save_design
from github_skills import download_skill, preview_skill, skill_description, validate_bundle


STUDIO = Path(__file__).resolve().parent
REVISION = "a" * 40


class GitHubSkillTest(unittest.TestCase):
    def test_preview_reads_short_description_from_skill_markdown(self):
        markdown = b"---\r\nname: sample\r\ndescription: >-\r\n  Review experiment notes\r\n  before publishing.\r\n---\r\n"
        entry = {"path": "example/SKILL.md", "size": len(markdown), "sha": "b" * 40}
        with patch("github_skills.api", return_value={"content": base64.b64encode(markdown).decode("ascii")}):
            self.assertEqual(preview_skill("owner/example", [entry], "example/SKILL.md"),
                             "Review experiment notes before publishing.")
        self.assertEqual(skill_description('---\ndescription: "Draft: report"\n---\n'), "Draft: report")
        self.assertEqual(skill_description("# No metadata\ndescription: body text"), "")
        self.assertLessEqual(len(skill_description(f"---\ndescription: {'x' * 500}\n---")), 220)

    def test_download_survives_reopening_and_export(self):
        markdown = b"---\nname: sample-skill\ndescription: Sample\n---\n"
        assets = b"\x00\x01sample"
        data = {"b" * 40: markdown, "c" * 40: assets}
        entries = [
            {"path": "example/SKILL.md", "mode": "100644", "type": "blob", "size": len(markdown), "sha": "b" * 40},
            {"path": "example/assets/data.bin", "mode": "100644", "type": "blob", "size": len(assets), "sha": "c" * 40},
            {"path": "unrelated.txt", "mode": "100644", "type": "blob", "size": 5, "sha": "d" * 40},
        ]
        with patch("github_skills.api", side_effect=lambda path: {
            "content": base64.b64encode(data[path.rsplit("/", 1)[-1]]).decode("ascii"),
        }) as api:
            name, content, source = download_skill("owner/example", REVISION, entries, "example/SKILL.md")
            self.assertEqual(api.call_count, 2)
        design = load_design_file(STUDIO / "examples" / "experiment-analysis.json")
        agent = design["agents"]["analyst"]
        agent["skills"][name] = content
        agent["github_skills"] = {name: source}
        directory = (STUDIO / f".github-test-{uuid4().hex}").resolve()
        self.assertEqual(directory.parent, STUDIO)
        directory.mkdir()
        self.addCleanup(shutil.rmtree, directory)
        save_design(directory / "design.json", design)
        export_design(load_design_file(directory / "design.json"), directory / "export")
        folder = directory / "export" / "workspaces" / "analyst" / "skills" / name
        self.assertEqual((folder / "SKILL.md").read_text(encoding="utf-8"), markdown.decode("utf-8"))
        self.assertEqual((folder / "assets" / "data.bin").read_bytes(), assets)

    def test_unsafe_or_colliding_bundle_paths_are_rejected(self):
        for path in ("../../escape", "C:/escape", "assets/CON.txt", "assets\\escape", ".git/config", "skill.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_bundle({"repository": "owner/example", "revision": REVISION,
                                 "path": "example/SKILL.md", "files": {path: "YQ=="}})


if __name__ == "__main__":
    unittest.main()
