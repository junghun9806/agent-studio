import unittest

from backend.source_map import dependency_report, describe


class SourceMapTest(unittest.TestCase):
    def test_direct_imports_only(self):
        sources = {
            "backend/a.py": """
raise AssertionError("must never run")
import backend.b as helper, backend.missing
from backend import b as duplicate
from .missing import absent
from ..backend import c
import external
comment = 'from . import c'
""",
            "backend/b.py": "def use():\n    from .c import value as result",
            "backend/c.py": "",
            "external.py": "invalid python",
            "backend/README.md": "invalid python",
        }
        original = sources.copy()
        expected = {
            "dependencies": {
                "backend/a.py": ["backend/b.py"],
                "backend/b.py": ["backend/c.py"],
                "backend/c.py": [],
            },
            "cycles": [],
        }
        self.assertEqual(dependency_report(sources), expected)
        self.assertEqual(sources, original)
        self.assertEqual(dependency_report(dict(reversed(sources.items()))), expected)

    def test_packages_and_parent_imports(self):
        sources = {
            "backend/sub/__init__.py": "from . import leaf",
            "backend/sub/leaf.py": "from .. import common as util",
            "backend/common.py": "",
            "backend/a.py": "from backend.sub import leaf as helper, constant",
            "backend/b.py": "from .sub import leaf",
        }
        report = dependency_report(sources)
        self.assertEqual(report["dependencies"], {
            "backend/a.py": ["backend/sub/__init__.py", "backend/sub/leaf.py"],
            "backend/b.py": ["backend/sub/leaf.py"],
            "backend/common.py": [],
            "backend/sub/__init__.py": ["backend/sub/leaf.py"],
            "backend/sub/leaf.py": ["backend/common.py"],
        })
        self.assertEqual(report["cycles"], [])

    def test_overlapping_cycles_and_self_import(self):
        report = dependency_report({
            "backend/d.py": "import backend.d",
            "backend/c.py": "from . import b, d",
            "backend/b.py": "from . import c, a",
            "backend/a.py": "from backend.b import *",
            "backend/entry.py": "import backend.a",
        })
        self.assertEqual(report["cycles"], [
            ["backend/a.py", "backend/b.py", "backend/c.py"],
            ["backend/d.py"],
        ])

    def test_empty_and_invalid_sources(self):
        self.assertEqual(dependency_report({}), {"dependencies": {}, "cycles": []})
        with self.assertRaises(SyntaxError):
            dependency_report({"backend/a.py": "from ."})

    def test_existing_description(self):
        self.assertEqual(describe("backend/runtime.py", "class Runtime:\n    pass"),
                         {"role": "worker and gateway", "lines": 2, "landmarks": ["Runtime@1"]})
