import json
from pathlib import Path
from unittest import TestCase

from . import team_learning as learning


class TeamChecks(TestCase):
    def test_committed_examples(self):
        files = {name:(Path(__file__).resolve().parents[1]/name).read_text() for name in learning.FILES}
        rules = learning.read(files)
        for section, keys in rules.items():
            self.assertTrue(all(learning.CHECKS[key] for key in keys))

    def test_no_untrusted_check_content_or_downgrade(self):
        files = dict(zip(learning.FILES, ('{"2":["stable_layout"],"3":["stable_membership"]}',
                                           '{"2.1":["stable_layout"],"3.1":["stable_membership"]}')))
        for value in ('"free text"','"zoom_drag"','"stable_layout","zoom_drag"','"stable_layout","stable_layout"'):
            changed = {k:v.replace('"stable_layout"',value) for k,v in files.items()}
            with self.assertRaises(ValueError):
                learning.validate_change("improve.1",files,changed)

    def test_select_once_after_repeat(self):
        job = dict(input='{"task":"2.2"}',reviews=[])
        queue = ["2.3","improve.1","improve.2"]
        self.assertIsNone(learning.assessment(job,queue)["proposal"])
        job["reviews"] = [dict(round=2,reason="repeated_objection",feedback="private",votes={"qc":"revise"}),
                          dict(round=3,reason="passed")]
        report = learning.assessment(job,queue)
        self.assertEqual(report["proposal"],"improve.1")
        self.assertNotIn("private",json.dumps(report))
        self.assertIsNone(learning.assessment(job,["improve.2"])["proposal"])
        job["input"] = '{"task":"improve.1"}'
        self.assertIsNone(learning.assessment(job,queue)["proposal"])
