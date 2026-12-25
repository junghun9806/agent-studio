"""Cross-check the visualizations against persisted, browser-created runs."""
import json
import unittest

if __package__:
    from . import test_browser as browser
else:
    import test_browser as browser


@unittest.skipIf(browser.sync_playwright is None, "Python Playwright is not installed")
class VisualExamples(unittest.TestCase):
    setUpClass = classmethod(browser.StudioBrowserTests.setUpClass.__func__)
    fake_openclaw = browser.StudioBrowserTests.fake_openclaw
    run_dialog = browser.StudioBrowserTests.run_dialog

    def setUp(self):
        browser.StudioBrowserTests.setUp(self)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.set_default_timeout(5000)

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def start(self, name, lang="en"):
        p = self.page
        p.goto("/?lang=" + lang)
        p.locator('[data-node="search-planner"]').wait_for()
        p.locator('#projects').click()
        p.locator(f'[data-example="{name}"]').click()
        p.locator('#run').click()
        p.locator('#run-input').fill('Inspect the delivery batch')

    def view(self, name):
        p = self.page
        p.locator(f'[data-ex-view="{name}"]').click()
        browser.expect(p.locator(f'[data-ex-view="{name}"]')).to_have_attribute('aria-pressed','true')

    def check_layout(self, tag):
        overflow = self.page.evaluate("""() => ['#ex-shell','#ex-workspace','#ex-panel','.ex-transport']
          .map(q=>[q,document.querySelector(q)])
          .map(([q,el])=>[q,el.scrollWidth-el.clientWidth]).filter(([,px])=>px>1)""")
        self.assertFalse(overflow, (tag,overflow))

    def test_gallery(self):
        p = self.page
        for lang,width,height in [('en',1366,820),('ko',360,740)]:
            for path in sorted(browser.EXAMPLES.glob('*.json')):
                with self.subTest(lang=lang, example=path.stem):
                    p.set_viewport_size(dict(width=1366,height=820))
                    self.start(path.stem, lang)
                    run = self.run_dialog('succeeded')
                    p.locator('#run-execution').click()
                    agents = set(run['design']['agents'])
                    events = p.request.get('/api/execution/simulation/'+run['id']).json()['events']
                    steps = [s['agent'] for s in run['steps']]
                    self.assertEqual([e['agent'] for e in events if e['type']=='step'], steps)
                    p.set_viewport_size(dict(width=width,height=height))
                    browser.expect(p.locator('[data-flow-node]')).to_have_count(len(agents))
                    self.check_layout('flow')
                    self.assertEqual(p.locator('[data-flow-link][data-basis=simulated]').count(),
                                     sum(e['type']=='handoff' for e in events))
                    self.view('timeline')
                    self.check_layout('timeline')
                    self.assertEqual(set(p.locator('[data-ex-seq]').evaluate_all(
                        'els => els.map(el=>Number(el.dataset.exSeq))')),set(range(1,len(events)+1)))
                    self.view('lineage')
                    self.check_layout('lineage')
                    self.assertEqual(p.locator('[data-lineage-seq]').count(),
                                     sum(e['type'] in ('step','plan','handoff','evidence') for e in events))
                    self.view('claims')
                    browser.expect(p.locator('.ex-claims')).to_contain_text('꺼져' if lang=='ko' else 'off')
                    self.check_layout('claims')
                    self.view('heatmap')
                    p.locator('[data-ex-metric]').select_option('steps')
                    self.check_layout('heatmap')
                    for agent in agents:
                        browser.expect(p.locator(f'[data-ex-heat="agent:{agent}"] strong')).to_have_text(str(steps.count(agent)))
                    p.locator('#ex-zoom').select_option('.65')
                    self.assertEqual(sum(map(int,p.locator('[data-ex-heat] strong').all_text_contents())),len(steps))
                    p.locator('#ex-cursor').press('Home')
                    self.assertEqual(set(p.locator('[data-ex-heat] strong').all_text_contents()),{'0'})
                    p.locator('#ex-live').click()
                    browser.expect(p.locator('#ex-cursor')).to_have_value(str(len(events)))
                    p.locator('#ex-close').click()
                    browser.expect(p.locator('#result')).to_be_visible()

    def test_live_checkpoint_and_playback(self):
        p = self.page
        expect = browser.expect
        with self.fake_openclaw() as temp:
            control = temp / 'control.json'
            control.write_text(json.dumps(dict(pause_agent='evidence-reviewer',claims_fixture=True)))
            p.locator('#oc-run').click()
            p.locator('#oc-trace').check()
            p.locator('#oc-input').fill('Test warehouse availability')
            p.locator('#oc-execute').click()
            expect(p.locator('#oc-results article')).to_have_count(1, timeout=10000)
            p.locator('#oc-execution').click()
            expect(p.locator('#ex-meta')).to_contain_text('Running')
            cursor = p.locator('#ex-cursor')
            end = int(cursor.get_attribute('max'))
            self.assertGreater(end,1)
            p.locator('#ex-prev').click()
            control.write_text('{"claims_fixture":true}')
            expect(p.locator('#ex-meta')).to_contain_text('Succeeded',timeout=12000)
            expect(cursor).to_have_value(str(end-1))
            self.assertGreater(int(cursor.get_attribute('max')),end)
            p.locator('#ex-live').click()
            expect(cursor).to_have_value(cursor.get_attribute('max'))
            self.view('heatmap')
            p.locator('[data-ex-metric]').select_option('tokens')
            self.assertEqual(p.locator('[data-ex-heat] strong').all_text_contents(),['3']*3)
            self.view('claims')
            p.locator('[data-mode=hierarchy]').click()
            p.locator('[data-expand]').click()
            expect(p.locator('.cv-tree [data-pick]')).to_have_count(3)
            p.locator('[data-mode=river]').click()
            expect(p.locator('[data-cv-edge=derived]')).to_have_count(2)
            p.locator('#ex-close').click()

    def test_blocked_and_failed(self):
        p = self.page
        for status in ('blocked','failed'):
            with self.subTest(status=status):
                self.start('task-review')
                if status=='blocked':
                    p.locator('.remove-step').nth(1).click()
                else:
                    p.locator('#add-step').click()
                    p.locator('.run-step').last.select_option('search-planner')
                record = self.run_dialog(status)
                p.locator('#run-execution').click()
                browser.expect(p.locator('#ex-meta')).to_contain_text(status.title())
                browser.expect(p.locator('[data-flow-link]')).to_have_count(0)
                self.view('heatmap')
                p.locator('[data-ex-metric]').select_option('steps')
                self.assertEqual(sum(map(int,p.locator('[data-ex-heat] strong').all_text_contents())),len(record['steps']))
                self.view('timeline')
                p.locator('#ex-cursor').press('Home')
                browser.expect(p.locator('[data-ex-seq]')).to_have_count(0)
                p.locator('#ex-panel').press('ArrowRight')
                browser.expect(p.locator('#ex-cursor')).to_have_value('1')
                p.locator('#ex-close').click()

    def test_mobile_nested_timeline_and_recovery(self):
        p = self.page
        self.start('nested-teams')
        self.run_dialog('succeeded')
        p.route('**/api/execution/**', lambda route: route.fulfill(status=503,json={'error':'Unavailable'}), times=1)
        p.locator('#run-execution').click()
        p.locator('#ex-retry').click()
        p.set_viewport_size(dict(width=320,height=660))
        p.locator('#ex-group').select_option('empty')
        browser.expect(p.locator('.ex-flow-empty')).to_be_visible()
        p.locator('#ex-path button').first.click()
        self.view('timeline')
        scroll = p.locator('.ex-tl-scroll')
        offset = scroll.evaluate('el=>el.scrollLeft')
        self.assertGreater(offset,0)
        for _ in range(2):
            p.locator('[data-ex-toggle=research]').click()
            self.assertEqual(scroll.evaluate('el=>el.scrollLeft'), offset)
        current = p.locator('.ex-tl-axis [aria-current]')
        for width in (1024,360):
            p.set_viewport_size(dict(width=width,height=720))
            browser.expect(current).to_be_in_viewport(ratio=0.95)
        scroll.evaluate('el=>el.scrollLeft=70')
        p.locator('[data-ex-toggle=research]').click()
        self.assertEqual(scroll.evaluate('el=>el.scrollLeft'),70)
        p.locator('#ex-cursor').press('Home')
        p.locator('#ex-play').click()
        browser.expect(p.locator('#ex-cursor')).not_to_have_value('0')
        p.locator('#ex-play').click()
        self.check_layout('paused')
        p.keyboard.press('Escape')
        browser.expect(p.locator('#result')).to_be_visible()

    def test_shared_evidence_branching_and_history(self):
        p = self.page
        expect = browser.expect
        self.start('research-handoffs')
        p.locator('#run-trace').check()
        run = self.run_dialog('succeeded')
        url = '/api/claims/simulation/'+run['id']
        rows = [
            ('orders','source','20 orders',[]),
            ('stock','source','12 available',[]),
            ('delay','source','Inspection pending',[]),
            ('need','calculation','20 × 2 = 40',['orders']),
            ('gap','calculation','40 − 12 = 28',['need','stock']),
            ('rush','inference','More units are needed',['gap']),
            ('decision','claim','Request a second shipment',['rush','!delay']),
            ('related','claim','Less than half available',['need','stock']),
            ('orphan','claim','Approved by supplier',[]),
        ]
        for key,kind,text,parents in rows:
            refs = [dict(id=x.lstrip('!'), relation='contradicts' if x.startswith('!') else 'derived') for x in parents]
            response = p.request.post(url,data=dict(id=key,kind=kind,text=text,refs=refs,
                seq=1, locator='batch-a.csv' if kind=='source' else 'summary.md'))
            self.assertTrue(response.ok,response.status)
        p.locator('#close').click()
        p.reload()
        p.locator('#history').click()
        p.locator(f'[data-execution-run="{run["id"]}"]').click()
        self.view('claims')
        p.locator('[data-mode=river]').click()
        p.set_viewport_size(dict(width=360,height=720))
        self.check_layout('evidence flow')
        expect(p.locator('[data-cv-edge]')).to_have_count(8)
        p.locator('[data-route]').click()
        expect(p.locator('.cv-card')).to_have_count(7)
        expect(p.locator('[data-cv-edge=contradicts]')).to_have_count(1)
        p.locator('[data-claim-select]').select_option('orders')
        p.locator('[data-impact]').click()
        expect(p.locator('.cv-card')).to_have_count(6)
        expect(p.locator('[data-impact]')).to_contain_text('5')
        p.locator('[data-mode=hierarchy]').click()
        self.check_layout('hierarchy')
        p.locator('[data-claim-select]').select_option('orphan')
        expect(p.locator('.ex-claim-current .ex-claim-gap')).to_be_visible()
        p.locator('[data-mode=document]').click()
        p.locator('[data-paste]').click()
        p.locator('[data-local] textarea').fill('Approved by supplier. Approved by supplier. Request a second shipment')
        p.locator('[data-apply]').click()
        self.check_layout('document')
        expect(p.locator('.cv-paper .ex-statement')).to_have_count(1)
        p.locator('.cv-paper .ex-statement').click()
        expect(p.locator('[data-claim-select]')).to_have_value('decision')
        expect(p.locator('[data-claim-tree=evidence]')).to_contain_text('Inspection pending')
        p.locator('[data-claim-seek]').click()
        self.view('timeline')
        expect(p.locator('#ex-cursor')).to_have_value('1')
        self.view('claims')
        expect(p.locator('.cv-paper .ex-statement')).to_have_count(1)
        p.locator('#ex-close').click()
        p.locator(f'[data-execution-run="{run["id"]}"]').click()
        self.view('claims')
        p.locator('[data-mode=document]').click()
        expect(p.locator('.cv-paper .ex-statement')).to_have_count(0)

    def test_dense_graph_selection_and_zoom(self):
        p = self.page
        self.start('chart-comparison')
        p.locator('#run-trace').check()
        run = self.run_dialog('succeeded')
        for n in range(45):
            row = dict(id='s'+str(n),kind='source' if not n else 'claim',
                       text='Report '+str(n), refs=[] if not n else [dict(id='s'+str(n-1),relation='supports')])
            self.assertTrue(p.request.post('/api/claims/simulation/'+run['id'],data=row).ok)
        p.locator('#run-execution').click()
        self.view('claims')
        p.locator('[data-mode=river]').click()
        p.set_viewport_size(dict(width=375,height=760))
        p.locator('[data-claim-select]').select_option('s44')
        chosen = p.locator('[data-pick=s44]')
        browser.expect(chosen).to_be_in_viewport()
        for delta in ['-1','0','1']:
            p.locator(f'[data-scale="{delta}"]').click()
            browser.expect(chosen).to_be_in_viewport()
        p.locator('[data-impact]').click()
        browser.expect(p.locator('.cv-card')).to_have_count(1)
        p.locator('[data-route]').click()
        browser.expect(p.locator('.cv-card')).to_have_count(45)
        p.locator('[data-claim-select]').select_option('s0')
        browser.expect(p.locator('.cv-card[aria-pressed=true]')).to_be_in_viewport()
