import os
import unittest
from unittest.mock import patch
from backend import designer
from backend.i18n import language
from agent_tools import invoke


class LanguageTests(unittest.TestCase):
    def example(self, name):
        return invoke(None, 'get_example', {'name':name})['design']

    @patch.dict(os.environ, STUDIO_LANG='en')
    def test_translations_preserve_routes_and_access(self):
        for name in ('task-review', 'parallel-review', 'experiment-analysis',
                     'research-handoffs', 'chart-comparison'):
            original=self.example(name)
            token=language.set('ko')
            try:
                localized=self.example(name)
                self.assertNotEqual(original['name'], localized['name'])
                self.assertEqual(list(original['agents']), list(localized['agents']))
                def modes(design):
                    designer.validate(design)
                    access = designer.analyze(design)['resource_access']
                    return {(agent, key): entry['mode'] for agent, resources in access.items()
                            for key, entry in resources.items()}

                self.assertEqual(modes(original), modes(localized))

                def links(design):
                    return [(c['source'],c['target']) for c in design['connections']]
                self.assertEqual(links(original), links(localized))
            finally:
                language.reset(token)
            self.assertEqual(original, self.example(name))

    @patch.dict(os.environ, STUDIO_LANG='ko')
    def test_request_overrides_cli_default(self):
        self.assertIn('병렬', self.example('parallel-review')['name'])
        token=language.set('en')
        try:
            self.assertIn('Parallel', self.example('parallel-review')['name'])
        finally:
            language.reset(token)
