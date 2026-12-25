"""End-to-end user paths through the local editor, without live model calls."""
import unittest

if __package__:
    from . import test_browser as browser
else:
    import test_browser as browser


@unittest.skipIf(browser.sync_playwright is None, "Python Playwright is not installed")
class UserPaths(unittest.TestCase):
    setUpClass = classmethod(browser.StudioBrowserTests.setUpClass.__func__)
    setUp = browser.StudioBrowserTests.setUp

    def example(self, name):
        self.page.set_default_timeout(6000)
        self.page.locator("#projects").click()
        self.page.locator(f'[data-example="{name}"]').click()
        browser.expect(self.page.locator('dialog')).not_to_be_visible()

    def test_chart_and_route(self):
        self.example('chart-comparison')
        p = self.page
        p.locator('[data-node="analyst"] .node').click()
        p.locator('#compare-chart').click()
        charts = p.locator('#body img[src^="data:image/svg+xml"]')
        browser.expect(charts).to_have_count(2)
        for chart in charts.all():
            chart.evaluate("img => img.decode()")
        browser.expect(p.locator('#body .route-checks .fail')).to_have_count(0)
        p.locator('#close').click()
        p.locator('#edit-route').click()
        p.locator('#task-library summary').click()
        p.locator('#copy-ref').click()
        p.locator('#task-version').fill('1.1')
        p.locator('#task-content').fill('Label each axis and cite the source.')
        p.locator('#create-ref').click()
        p.locator('#task-preview').click()
        browser.expect(p.locator('#task-report')).to_contain_text('chart @ 1.1')
        p.locator('#task-simulate').click()
        p.locator('#run-input').fill('Chart with units')
        p.locator('#execute').click()
        browser.expect(p.locator('#result')).to_have_attribute('data-status', 'succeeded')
        p.locator('#close').click()
        p.reload()
        p.locator('#history').click()
        p.locator('[data-run]').first.click()
        browser.expect(p.locator('.route-log')).to_contain_text('chart @ 1.1')

    def test_history_overlay(self):
        self.example('research-handoffs')
        p = self.page
        p.locator('#run').click()
        p.locator('#run-input').fill('Synthetic test brief')
        p.locator('#execute').click()
        browser.expect(p.locator('.handoff-preview [data-state="succeeded"]')).to_have_count(4)
        p.locator('#show-handoffs').click()
        browser.expect(p.locator('[data-nav-group="structure"]')).to_have_attribute('data-handoff', 'succeeded')
        p.locator('[data-canvas-group="analysis"]').click()
        browser.expect(p.locator('aside .handoff-detail')).to_have_count(2)

    def test_policy_preview_and_history(self):
        self.example('chart-comparison')
        p = self.page
        with p.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/projects')):
            p.locator('#save').click()
        p.locator('#automation').click()
        p.locator('#team-settings [name="enabled"]').check()
        manager = p.locator('#team-settings [name="managers"][value="analyst"]')
        manager.check()
        p.locator('#team-settings .primary').click()
        p.locator('#team-preview [name="need"]').select_option('independent')
        p.locator('#team-preview .primary').click()
        browser.expect(p.locator('#team-output .team-event summary').first).to_be_visible()
        p.locator('#close').click()
        browser.expect(p.locator('#team-snapshot')).to_be_visible()
        p.reload()
        p.locator('#history').click()
        p.locator('#automation-history').click()
        browser.expect(manager).to_be_checked()

    def test_board_accepted_message_after_read_failure(self):
        p = self.page
        p.set_default_timeout(6000)
        with p.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/projects')):
            p.locator('#save').click()
        p.locator('#board').click()
        draft = p.locator('#board-draft')
        draft.fill('Saved once · 메모')
        posts = []
        reads = []

        def interrupt_first_read(route):
            if route.request.method == 'POST':
                posts.append(route.request.post_data_json['body'])
            elif route.request.method == 'GET':
                reads.append(route.request.url)
                if len(reads) == 1:
                    return route.fulfill(status=503, json={'error': 'Temporary read failure'})
            route.continue_()

        p.route('**/board/**', interrupt_first_read)
        with p.expect_response(lambda r: r.status == 503):
            p.locator('#board-form button').click()
        browser.expect(draft).to_have_value('')
        p.locator('#board-refresh').click()
        browser.expect(p.locator('#team-board article p')).to_have_text(['Saved once · 메모'])
        self.assertEqual(posts, ['Saved once · 메모'])

    def test_lab_exercises_are_local_and_leave_design_unchanged(self):
        p = self.page
        p.set_default_timeout(6000)
        writes = []
        errors = []
        p.on('request', lambda r: writes.append(r.url) if r.method != 'GET' else None)
        p.on('pageerror', lambda error: errors.append(str(error)))
        for lang, width in [('en', 1440), ('ko', 390)]:
            with self.subTest(language=lang):
                p.set_viewport_size({"width": width, "height": 800})
                p.goto('/?lang=' + lang)
                p.locator('[data-node="search-planner"]').wait_for()
                original = p.locator('#world').inner_html()
                p.locator('#lab').click()
                selector = p.locator('#workflow-lab > label select')
                browser.expect(selector.locator('option')).to_have_count(7)
                panel = p.locator('#lab-panel')
                panel.locator('input').first.check()
                panel.locator('form select').select_option('delegate')
                panel.locator('form button').click()
                browser.expect(panel.locator('.lab-result')).to_contain_text('Correct' if lang=='en' else '정답')
                for i in range(1, 7):
                    selector.select_option(index=i)
                    browser.expect(panel.locator('input,button,select').first).to_be_visible()
                selector.select_option(index=0)
                browser.expect(panel.locator('input').first).to_be_checked()
                p.keyboard.press('Escape')
                self.assertEqual(p.locator('#world').inner_html(), original)
        self.assertEqual(writes, [])
        self.assertEqual(errors, [])
