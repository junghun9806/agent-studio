"""User journeys against temporary Studio servers. No provider credentials required."""
import unittest

if __package__:
    from . import test_browser as browser
else:
    import test_browser as browser


@unittest.skipIf(browser.sync_playwright is None, "Python Playwright is not installed")
class ExecutionViews(unittest.TestCase):
    setUpClass = classmethod(browser.StudioBrowserTests.setUpClass.__func__)
    setUp = browser.StudioBrowserTests.setUp
    fake_openclaw = browser.StudioBrowserTests.fake_openclaw
    run_dialog = browser.StudioBrowserTests.run_dialog

    def simulate(self, trace=False):
        p = self.page
        p.set_default_timeout(6000)
        p.locator('#projects').click()
        p.locator('[data-example="research-handoffs"]').click()
        p.locator('#run').click()
        p.locator('#run-input').fill('Synthetic private body ZEBRA-481')
        if trace:
            p.locator('#run-trace').check()
        return self.run_dialog('succeeded')

    def test_read_snapshot(self):
        run = self.simulate()
        api = self.page.request
        url = f"{self.base_url}/api/execution/simulation/{run['id']}"
        response = api.get(url)
        self.assertTrue(response.ok, response.status)
        self.assertNotIn('ZEBRA-481', response.text())
        record = response.json()
        agents = record['team']['agents']
        self.assertEqual(len(agents), 4)
        self.assertEqual(agents.count('result-analyst'), 1)
        self.assertIn('document-writer', agents)
        groups = record['team']['groups']
        self.assertEqual({g['id'] for g in groups if 'result-analyst' in g['agents']},
                         {'analysis', 'structure'})
        events = record['events']
        self.assertGreater(len(events), 4)
        seq = [event['seq'] for event in events]
        self.assertEqual(seq, list(range(1, len(events)+1)))
        self.assertEqual(api.get(f"{url}/{seq[1]}").json()['events'], events[2:])
        self.assertEqual(api.get(f"{url}/{seq[-1]}").json()['events'], [])
        self.assertEqual(api.get(url).json(), record)

    def test_nested_replay(self):
        p = self.page
        p.goto('/?lang=ko')
        self.simulate()
        writes = []
        p.on('request', lambda r: writes.append(r.method) if r.method != 'GET' else None)
        p.locator('#run-execution').click()
        expect = browser.expect
        expect(p.locator('#ex-title')).to_have_text('실행 기록')
        p.locator('#ex-zoom').select_option('.65')
        expect(p.locator('[data-flow-node="agent:result-analyst"]')).to_have_count(1)
        p.locator('[data-flow-node="group:visualization"]').click()
        p.locator('[data-flow-node="group:illustration"]').click()
        expect(p.locator('#ex-path')).to_contain_text('visualization')
        expect(p.locator('[data-kind="external"]').first).to_be_visible()
        p.locator('#ex-group').select_option('')
        p.locator('#ex-zoom').select_option('1.4')
        p.locator('[data-ex-view=timeline]').click()
        group = p.locator('[data-ex-toggle=research]')
        was = group.get_attribute('aria-expanded')
        group.click()
        expect(group).to_have_attribute('aria-expanded', 'false' if was == 'true' else 'true')
        p.locator('[data-ex-view=heatmap]').click()
        p.locator('[data-ex-metric]').select_option('tokens')
        expect(p.locator('[data-ex-heat]').filter(has_text='알 수 없음')).to_have_count(4)
        cursor = p.locator('#ex-cursor')
        end = cursor.input_value()
        cursor.press('Home')
        expect(cursor).to_have_value('0')
        p.locator('#ex-speed').select_option('4')
        p.locator('#ex-play').click()
        expect(cursor).not_to_have_value('0')
        p.locator('#ex-play').click()
        expect(p.locator('#ex-play')).to_have_text('재생')
        p.locator('#ex-live').click()
        expect(cursor).to_have_value(end)
        p.locator('#ex-close').click()
        self.assertEqual(writes, [])

    def test_parallel_job(self):
        p = self.page
        with self.fake_openclaw('parallel-review'):
            p.locator('#oc-run').click()
            p.locator('#oc-mode').select_option('parallel')
            p.locator('#oc-input').fill('Private marker ZEBRA-481')
            p.locator('#oc-execute').click()
            browser.expect(p.locator('#oc-content')).to_have_attribute('data-status', 'succeeded', timeout=15000)
            with p.expect_response(lambda r: '/api/execution/job/' in r.url) as response:
                p.locator('#oc-execution').click()
            self.assertNotIn('ZEBRA-481', response.value.text())
            events = response.value.json()['events']
            self.assertEqual({(e['source'], e['target']) for e in events
                              if e['type'] == 'handoff' and e['basis'] == 'observed'},
                             {('manager', 'methods'), ('manager', 'evidence'),
                              ('methods', 'editor'), ('evidence', 'editor')})
            p.locator('[data-ex-view=lineage]').click()
            browser.expect(p.locator('#ex-panel')).to_contain_text('manager')
            p.locator('#ex-close').click()

    def test_optional_claims(self):
        run = self.simulate(trace=True)
        p = self.page
        p.locator('#run-execution').click()
        p.locator('[data-ex-view=claims]').click()
        def add(kind, text, parent=None):
            p.locator('[data-claim-add]').click()
            p.locator('[data-claim-kind]').select_option(kind)
            p.locator('[data-claim-text]').fill(text)
            p.locator('[data-claim-seq]').fill('1')
            if parent:
                p.locator(f'[data-claim-ref="{parent}"]').select_option('derived')
            with p.expect_response(lambda r: '/api/claims/' in r.url and r.request.method=='POST') as res:
                p.locator('[data-claim-save]').click()
            self.assertTrue(res.value.ok, res.value.text())
            return res.value.json()['claims'][-1]['id']
        source = add('source','Sample dataset ZEBRA-928')
        result = add('claim','The batch passed',source)
        p.locator('[data-claim-select]').select_option(result)
        p.locator(f'[data-claim-node="{source}"]').click()
        browser.expect(p.locator(f'[data-claim-node="{result}"]')).to_be_visible()
        p.locator('[data-claim-seek]').click()
        browser.expect(p.locator('#ex-cursor')).to_have_value('1')
        self.assertNotIn('ZEBRA-928', p.request.get('/api/execution/simulation/'+run['id']).text())

    def test_agent_claim_chain(self):
        p = self.page
        with self.fake_openclaw() as temp:
            (temp / 'control.json').write_text('{"claims_fixture":true}')
            p.locator('#oc-run').click()
            p.locator('#oc-input').fill('Offline sample')
            p.locator('#oc-trace').check()
            p.locator('#oc-execute').click()
            browser.expect(p.locator('#oc-content')).to_have_attribute('data-status', 'succeeded', timeout=15000)
            browser.expect(p.locator('#oc-results')).not_to_contain_text('STUDIO_CLAIMS:')
            p.locator('.ex-statement').wait_for(timeout=5000)
            with p.expect_response(lambda r: '/api/claims/job/' in r.url) as response:
                p.locator('.ex-statement').click()
            rows = response.value.json()['claims']
            self.assertEqual([c['kind'] for c in rows],['source','calculation','claim'])
            browser.expect(p.locator('[data-claim-select]')).to_have_value(rows[-1]['id'])
            browser.expect(p.locator('[data-claim-tree=evidence]')).to_contain_text('5 orders')
            browser.expect(p.locator('.cv-paper .ex-statement')).to_have_text('10 units are needed')
            p.locator('#ex-close').click()

    def test_evidence_views(self):
        p = self.page
        p.goto('/?lang=ko')
        self.simulate(trace=True)
        p.locator('#run-execution').click()
        p.locator('[data-ex-view=claims]').click()
        for kind,text in [('source','Stock record'), ('claim','Ready today')]:
            p.locator('[data-claim-add]').click()
            p.locator('[name=kind]').select_option(kind)
            p.locator('[data-claim-text]').fill(text)
            p.locator('[data-claim-locator]').fill('inventory.csv')
            if kind=='claim':
                p.locator('[data-claim-ref]').select_option('contradicts')
            p.locator('[data-claim-save]').click()
            p.locator('[data-claim-save]').wait_for(state='hidden')
        p.locator('[data-mode=river]').click()
        expect = browser.expect
        edge = p.locator('[data-cv-edge=contradicts] .cv-stream')
        expect(edge).to_have_css('stroke','rgb(210, 70, 96)')
        p.locator('[data-scale="1"]').click()
        expect(p.locator('[data-scale="0"]')).to_have_text('110%')
        p.locator('[data-kind=source].cv-card').click()
        p.locator('[data-route]').click()
        expect(p.locator('.cv-card')).to_have_count(2)
        p.locator('[data-mode=hierarchy]').click()
        p.locator('[data-collapse]').click()
        expect(p.locator('.cv-tree details[open]')).to_have_count(0)
        p.locator('[data-expand]').click()
        expect(p.locator('.cv-tree [aria-pressed=true]')).to_contain_text('Stock record')
        p.set_viewport_size(dict(width=375,height=760))
        requests = []
        p.on('request', lambda r: requests.append(r.url))
        p.locator('[data-mode=document]').click()
        p.locator('[data-paste]').click()
        p.locator('[data-local] textarea').fill('Example <img> Ready today')
        p.locator('[data-apply]').click()
        p.locator('.cv-paper .ex-statement').click()
        expect(p.locator('.cv-paper img')).to_have_count(0)
        expect(p.locator('.ex-claim-current')).to_contain_text('Ready today')
        p.locator('[data-clear]').click()
        expect(p.locator('.cv-paper')).not_to_contain_text('Example')
        self.assertEqual(requests,[])
