"""Playwright checks against a real Studio server and a temporary SQLite database.

Install browser tooling with `python3 -m pip install playwright` and
`python3 -m playwright install chromium`, then run
`python3 -m unittest discover -s tests/e2e -v` from the repository root.
"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
import unittest

try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
except ModuleNotFoundError as error:
    if error.name != "playwright":
        raise
    sync_playwright = None


ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "agent-designer" / "examples"
TASKFLOW_PATH = ["search-planner", "evidence-reviewer", "review-writer"]


def stop_server(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    process.stdout.close()


@unittest.skipIf(sync_playwright is None, "Python Playwright is not installed")
class StudioBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        server_log = TemporaryFile(mode="w+t", encoding="utf-8")
        cls.addClassCleanup(server_log.close)
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "studio.py"), "serve", "--port", "0",
             "--db", str(Path(temp.name) / "browser.sqlite3")],
            cwd=ROOT,
            env={**os.environ, "STUDIO_OPENCLAW_ENABLED":"0"},
            stdout=subprocess.PIPE,
            stderr=server_log,
            text=True,
        )
        cls.addClassCleanup(stop_server, process)
        with selectors.DefaultSelector() as ready:
            ready.register(process.stdout, selectors.EVENT_READ)
            if not ready.select(timeout=10):
                raise RuntimeError("Studio server did not start within 10 seconds")
        banner = process.stdout.readline().strip()
        url = re.search(r"http://127\.0\.0\.1:\d+", banner)
        if not url:
            server_log.seek(0)
            details = server_log.read().strip() or banner
            if "[Errno 1] Operation not permitted" in details:
                raise unittest.SkipTest(f"Sandbox denies local listening sockets ({details})")
            raise RuntimeError(f"Studio server failed to start ({details})")
        cls.base_url = url.group(0)
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        try:
            cls.browser = playwright.chromium.launch(executable_path=os.environ.get("STUDIO_CHROMIUM"))
        except PlaywrightError as error:
            if "Executable doesn't exist" in str(error):
                raise unittest.SkipTest("Chromium is unavailable; run python3 -m playwright install chromium") from error
            raise
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(base_url=self.base_url, viewport={"width": 1440, "height": 900})
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.goto("/")
        expect(self.page.locator('[data-node="search-planner"]')).to_be_visible()

    def test_team_board(self):
        page=self.page
        self.save_new()
        page.locator('#board').click()
        page.locator('#board-kind').select_option('task')
        page.locator('#board-draft').fill('<b>Check results</b>')
        page.locator('#board-form button').click()
        page.locator('[data-op=claim]').click()
        page.locator('[data-op=landed]').wait_for()
        page.locator('#board-draft').fill('Checks passed')
        page.locator('[data-op=landed]').click()
        expect(page.locator('#team-board')).to_contain_text('Checks passed')
        expect(page.locator('#team-board')).to_contain_text('<b>Check results</b>')
        expect(page.locator('[data-op=claim]')).to_have_count(0)

    def test_language_switch_preserves_design(self):
        page = self.page
        expect(page.locator("html")).to_have_attribute("lang", "en")
        expect(page.locator("#save")).to_contain_text("Save")
        page.locator("#project-name").fill("Save · 저장")
        project = self.save_new()
        page.locator("#language").click()
        expect(page.locator("html")).to_have_attribute("lang", "ko")
        expect(page.locator("#save")).to_contain_text("저장")
        expect(page.locator("#project-name")).to_have_value("Save · 저장")
        self.assertTrue(page.url.endswith("#" + project["id"]))
        page.locator("#projects").click()
        page.locator('[data-example="parallel-review"]').click()
        expect(page.locator('[data-node="manager"]')).to_contain_text("검토 책임자")
        page.locator("#run").click()
        page.locator("#execute").click()
        expect(page.locator("#result")).to_contain_text("[가상]")
        page.locator("#close").click()
        page.locator("#language").click()
        expect(page.locator("html")).to_have_attribute("lang", "en")
        expect(page.locator('[data-node="manager"]')).to_contain_text("검토 책임자")

    if 'id="tree"' in (ROOT / "frontend/index.html").read_text(encoding="utf8"):
        def test_navigation_keyboard_and_language(self):
            if __package__:
                from .navigation_checks import check_navigation
            else:
                from navigation_checks import check_navigation
            page = self.page
            page.locator("#manage").click()
            page.locator("#new-item").click()
            page.locator("#item-id").fill("review-team")
            page.locator("#item-name").fill("Review team")
            page.locator('[data-member="search-planner"]').select_option("member")
            page.locator("#apply-item").click()
            self.save_new()
            check_navigation(page, expect)

    def test_small_screen_management_and_korean_group_name(self):
        page = self.page
        page.set_viewport_size({"width": 390, "height": 660})
        page.locator("#manage").click()
        page.locator("#new-item").click()
        page.locator("#item-id").fill("review-team")
        page.locator("#item-name").fill("업무 검토팀")
        page.locator('[data-member="search-planner"]').select_option("member")
        page.locator("#apply-item").click()
        expect(page.locator("dialog")).not_to_be_visible()
        saved = self.save_new()
        self.assertEqual(saved["design"]["groups"]["review-team"]["name"], "업무 검토팀")
        page.reload()
        expect(page.locator('[data-node="search-planner"]')).to_be_visible()
        page.locator("#manage").click()
        expect(page.locator('[data-item="review-team"]')).to_contain_text("업무 검토팀")

    def test_korean_mobile_save_failure_and_keyboard_retry(self):
        page = self.page
        page.goto("/?lang=ko")
        expect(page.locator('[data-node="search-planner"]')).to_be_visible()
        status = page.locator('#status[role="status"]')
        save = page.locator("#save")
        writes = []

        def fail_first_write(route):
            writes.append(route.request.method)
            if len(writes) == 1:
                route.fulfill(status=503, json={"error": "저장 실패"})
            else:
                route.continue_()

        page.route("**/api/projects**", fail_first_write)

        def check_header():
            expect(save.locator("span")).to_be_visible()
            expect(save.locator("span")).to_have_text("저장")
            for element in (save, status):
                expect(element).to_be_in_viewport(ratio=1)
                self.assertTrue(element.evaluate("el => el.scrollWidth <= el.clientWidth"))
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

        for width, method in ((320, "POST"), (390, "PUT")):
            with self.subTest(width=width):
                page.set_viewport_size({"width": width, "height": 660})
                name = f"한국어 프로젝트 이름이 아주 긴 실험 결과 검토 및 보고서 작성 팀 {width}"
                page.locator("#project-name").fill(name)
                expect(status).to_have_text("저장 안 됨")
                check_header()
                writes.clear()
                save.press("Enter")
                expect(page.locator("#error")).to_contain_text("저장 실패")
                expect(page.locator("#project-name")).to_have_value(name)
                expect(status).to_have_text("저장 안 됨")
                self.assertEqual(writes, [method])

                status.evaluate("""el => {
                    window.savedUpdates = [];
                    window.statusObserver = new MutationObserver(() => window.savedUpdates.push(el.textContent));
                    window.statusObserver.observe(el, {childList: true, subtree: true, characterData: true});
                }""")
                with page.expect_response(lambda res: res.request.method == method) as response:
                    save.press("Enter")
                saved = response.value.json()
                self.assertEqual(saved["design"]["name"], name)
                label = f"저장됨 · v{saved['version']}"
                expect(status).to_have_text(label)
                check_header()
                page.evaluate("window.statusObserver.disconnect()")
                self.assertEqual(writes, [method, method])
                self.assertEqual(page.evaluate("window.savedUpdates"), [label])

    def test_korean_mobile_conflict_warning_and_export(self):
        page = self.page
        page.set_viewport_size({"width": 320, "height": 660})
        page.goto("/?lang=ko")
        expect(page.locator('[data-node="search-planner"]')).to_be_visible()
        project = self.save_new()
        page.locator("#project-name").fill("내 초안")
        page.route(f"**/api/projects/{project['id']}", lambda route: route.fulfill(
            status=409, json={"error": "저장 버전 충돌"}), times=1)
        self.save_draft(409)
        keep = page.locator("#keep-editing")
        expect(keep).to_be_focused()
        expect(keep).to_have_text("계속 편집")
        expect(page.locator("dialog")).to_have_attribute("aria-describedby", re.compile(r"\bconflict-warning\b"))
        expect(page.locator("#conflict-warning")).to_be_visible()
        expect(page.locator("#reload")).to_have_text("내 변경 사항을 버리고 최신 버전 열기")
        copy = page.locator("#copy")
        self.assertGreaterEqual(copy.bounding_box()["y"], keep.bounding_box()["y"] + keep.bounding_box()["height"])
        self.assertEqual(self.export_design("#copy")["name"], "내 초안")

    def get_project(self, page):
        project_id = page.url.split("#", 1)[1]
        response = page.request.get(f"/api/projects/{project_id}")
        self.assertEqual(response.status, 200, response.text())
        return response.json()

    def save_draft(self, expected_status=200):
        with self.page.expect_response(
            lambda res: res.request.method in ("POST", "PUT") and "/api/projects" in res.url
        ) as response:
            self.page.locator("#save").click()
        self.assertEqual(response.value.status, expected_status, response.value.text())
        return response.value.json()

    def save_new(self):
        project = self.save_draft(201)
        expect(self.page).to_have_url(f"{self.base_url}/#{project['id']}")
        return project

    def selected_agent(self, agent):
        node = self.page.locator(f'[data-node="{agent}"] .node')
        node.click()
        return node

    def export_design(self, button="#download", page=None):
        page = page or self.page
        with page.expect_download() as download:
            page.locator(button).click()
        return json.loads(download.value.path().read_bytes())

    def run_dialog(self, status):
        with self.page.expect_response(
            lambda res: res.request.method == "POST" and res.url.endswith("/runs")
        ) as response:
            self.page.locator("#execute").click()
        self.assertEqual(response.value.status, 200, response.value.text())
        expect(self.page.locator("#result")).to_have_attribute("data-status", status)
        return response.value.json()

    @contextmanager
    def fake_openclaw(self, example=None):
        # Always use a second server and a test CLI, even on a configured host.
        with TemporaryDirectory() as temp:
            cli = Path(temp) / "openclaw"
            shutil.copyfile(ROOT / "integration/fake_openclaw.py", cli)
            cli.chmod(0o700)
            server = subprocess.Popen(
                [sys.executable, str(ROOT / "studio.py"), "serve", "--port", "0",
                 "--db", str(Path(temp) / "test.db")], cwd=ROOT, stdout=subprocess.PIPE,
                text=True, env={**os.environ, "STUDIO_OPENCLAW_ENABLED":"1",
                                "STUDIO_OPENCLAW_BIN":str(cli), "STUDIO_OPENCLAW_POLICY":"",
                                "STUDIO_OPENCLAW_MODEL":"openai/studio-test"})
            try:
                address = server.stdout.readline().strip().split()[-1]
                self.assertIn("#access=", address)
                page = self.page
                page.on("dialog", lambda dialog: dialog.accept())
                page.goto(address)
                expect(page.locator('[data-node="search-planner"]')).to_be_visible()
                self.assertNotIn("access=", page.url)
                if example:
                    page.locator("#open").click()
                    page.locator(f'[data-example="{example}"]').click()
                    expect(page.locator("dialog")).not_to_be_visible()
                page.locator("#openclaw").click()
                page.locator("#oc-save").click()
                page.locator("#oc-deploy").click()
                page.locator("[data-gateway=start]").click()
                expect(page.locator("#oc-health")).to_contain_text("Healthy", timeout=15000)
                yield Path(temp)
                page.locator("#oc-setup").click()
                page.locator("[data-gateway=stop]").click()
                expect(page.locator("#oc-health")).to_contain_text("Stopped", timeout=15000)
            finally:
                stop_server(server)

    def test_openclaw_launch_secret_and_three_step_workflow(self):
        page = self.page
        with self.fake_openclaw():
            page.locator("#oc-run").click()
            page.locator("#oc-input").fill("Test only")
            page.locator("#oc-execute").click()
            expect(page.locator("#oc-content")).to_have_attribute("data-status", "succeeded", timeout=15000)
            expect(page.locator("#oc-results article")).to_have_count(3)

    def test_parallel_review_and_selective_delegation(self):
        page = self.page
        with self.fake_openclaw("parallel-review") as temp:
            # Both branches are enabled in the UI. Only the fixture chooses to skip evidence.
            (temp / "control.json").write_text(json.dumps({"delegate": {"manager": ["methods"]}}))
            for mode in ("parallel", "delegate"):
                with self.subTest(mode=mode):
                    page.locator("#oc-run").click()
                    page.locator("#oc-mode").select_option(mode)
                    expect(page.locator("#oc-start")).to_have_value("manager")
                    expect(page.locator("#oc-branches input:checked")).to_have_count(4)
                    page.locator("#oc-input").fill("Offline review")
                    with page.expect_response(lambda res: res.url.endswith("/api/openclaw/run")) as run:
                        page.locator("#oc-execute").click()
                    self.assertTrue(run.value.ok, run.value.text())
                    job = run.value.json()
                    self.assertEqual(job["mode"], mode)
                    self.assertFalse(job["stream"])
                    expect(page.locator("#oc-content")).to_have_attribute("data-status", "succeeded", timeout=15000)
                    results = page.locator("#oc-results article")
                    expect(results.first).to_contain_text("Response from manager")
                    expect(results.last).to_contain_text("Response from editor")
                    expect(page.locator("#oc-results")).to_contain_text("Response from methods")
                    if mode == "parallel":
                        expect(results).to_have_count(4)
                        expect(page.locator("#oc-results")).to_contain_text("Response from evidence")
                    else:
                        expect(results).to_have_count(3)
                        expect(results.first).to_contain_text("Delegated to · methods")
                        expect(page.locator("#oc-progress")).to_contain_text("Skipped · evidence")
                    page.locator("#oc-jobs").click()
                    page.locator(f'[data-job="{job["id"]}"]').click()
                    expect(page.locator("#oc-content")).to_have_attribute("data-status", "succeeded")

    def nested_canvas(self):
        page = self.page
        page.locator('#projects').click()
        page.locator('[data-example="nested-teams"]').click()
        expect(page.locator('[data-nav-group="empty"]')).to_be_visible()
        return page

    def drag_between(self, start, end):
        mouse = self.page.mouse
        mouse.move(*start)
        mouse.down()
        mouse.move(*end, steps=12)
        mouse.up()

    def center(self, selector):
        box = self.page.locator(selector).bounding_box()
        return (box['x']+box['width']/2,box['y']+box['height']/2)

    def test_drop_agent_on_group(self):
        page = self.nested_canvas()
        original = self.save_new()['design']
        target = '[data-nav-group="empty"]'
        page.locator(target).click()
        card = '[data-node="search-planner"] .node'
        self.drag_between(self.center(card),self.center(target))
        expect(page.locator(target+' + ul [data-nav-agent="search-planner"]')).to_be_visible(timeout=1200)
        self.drag_between(self.center(card),self.center(target))
        saved = self.save_draft()['design']
        original['groups']['empty'].update(agents=['search-planner'],membership_only=['search-planner'])
        self.assertEqual(saved,original)
        page.reload()
        expect(page.locator(target+' + ul [data-nav-agent="search-planner"]')).to_be_visible()

    def test_select_rectangle(self):
        page = self.nested_canvas()
        first = '[data-node="search-planner"] .node'
        second = '[data-node="evidence-reviewer"] .node'
        a = page.locator(first).bounding_box()
        b = page.locator(second).bounding_box()
        start = (a['x']-8,a['y']-10)
        end = (b['x']+b['width']+8,b['y']+b['height']+10)
        self.drag_between(end,start)
        expect(page.locator('.node[aria-pressed=true]')).to_have_count(2,timeout=1200)
        x,y=self.center(first)
        self.drag_between((x,y),(x+32,y+27))
        for selector,orig in [(first,a),(second,b)]:
            moved = page.locator(selector).bounding_box()
            self.assertAlmostEqual(moved['x']-orig['x'],32,delta=1)
            self.assertAlmostEqual(moved['y']-orig['y'],27,delta=1)
        page.locator('#undo').click()
        self.assertAlmostEqual(page.locator(second).bounding_box()['x'],b['x'],delta=1)
        self.drag_between(start,end)
        self.drag_between(self.center(second),self.center('[data-nav-group="empty"]'))
        group = '[data-nav-group="empty"] + ul [data-nav-agent]'
        expect(page.locator(group)).to_have_count(2)
        page.locator('#undo').click()
        expect(page.locator(group)).to_have_count(0)
        page.locator('#redo').click()
        expect(page.locator(group)).to_have_count(2)

    def test_create_group_from_selection(self):
        page = self.nested_canvas()
        page.locator('[data-node="search-planner"] .node').click()
        page.locator('[data-node="review-writer"] .node').click(modifiers=['Shift'])
        page.locator('#group-selection').click()
        page.locator('#item-id').fill('new-team')
        page.locator('#item-name').fill('New team')
        expect(page.locator('[data-member="search-planner"]')).to_have_value('only')
        expect(page.locator('[data-member="review-writer"]')).to_have_value('only')
        expect(page.locator('[data-member="evidence-reviewer"]')).to_have_value('')
        page.locator('#apply-item').click()
        expect(page.locator('[data-nav-group="new-team"] + ul [data-nav-agent]')).to_have_count(2)
        saved = self.save_new()['design']['groups']['new-team']
        self.assertEqual(saved['agents'],['search-planner','review-writer'])
        self.assertEqual(saved['membership_only'],saved['agents'])

    def test_cancel_drag_and_pan(self):
        page = self.nested_canvas()
        card = '[data-node="search-planner"] .node'
        original = self.save_new()['design']
        x,y = self.center(card)
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x+60,y+70,steps=6)
        page.keyboard.press('Escape')
        page.mouse.up()
        self.assertEqual(self.center(card),(x,y))
        page.locator('#pan').click()
        self.drag_between((x,y),(x+60,y+70))
        self.assertAlmostEqual(self.center(card)[0],x+60,delta=1)
        self.assertAlmostEqual(self.center(card)[1],y+70,delta=1)
        self.assertEqual(self.export_design(),original)

    def test_canvas_copy_and_history(self):
        page = self.nested_canvas()
        press = page.keyboard.press
        self.selected_agent('search-planner')
        page.locator('[data-node="evidence-reviewer"] .node').click(modifiers=['Control'])
        press('Control+c')
        press('Control+v')
        self.assertEqual(page.locator('.node').count(),5)
        expect(page.locator('.node[aria-pressed=true]')).to_have_count(2)
        press('Control+v')
        self.assertEqual(page.locator('.node').count(),7)
        press('Control+z')
        self.assertEqual(page.locator('.node').count(),5)
        press('Control+Shift+z')
        self.assertEqual(page.locator('.node').count(),7)
        press('Control+z')
        press('Control+y')
        saved=self.save_new()['design']
        self.assertEqual(len(saved['connections']),4)
        self.assertEqual(saved['groups']['analysis']['agents'],['evidence-reviewer'])
        for link in saved['connections'][2:]:
            self.assertEqual(saved['agents'][link['source']]['role'],saved['agents']['search-planner']['role'])
            self.assertEqual(saved['agents'][link['target']]['role'],saved['agents']['evidence-reviewer']['role'])
        self.assertEqual(len({(a['x'],a['y']) for a in saved['agents'].values()}),7)
        page.reload()
        expect(page.locator('.node')).to_have_count(7)

    def test_canvas_select_all_delete(self):
        page=self.nested_canvas()
        self.selected_agent('search-planner')
        page.keyboard.press('Control+a')
        self.assertEqual(page.locator('.node[aria-pressed=true]').count(),3)
        page.once('dialog',lambda d:d.dismiss())
        page.keyboard.press('Delete')
        self.assertEqual(page.locator('.node').count(),3)
        page.once('dialog',lambda d:d.accept())
        page.keyboard.press('Backspace')
        self.assertEqual(page.locator('.node').count(),0)
        page.keyboard.press('Control+z')
        self.assertEqual(page.locator('.node[aria-pressed=true]').count(),3)
        self.assertEqual(page.locator('[data-edge]').count(),2)
        page.keyboard.press('Escape')
        self.assertEqual(page.locator('.node[aria-pressed=true]').count(),0)

    def test_canvas_move_rename_duplicate(self):
        page=self.page
        press=page.keyboard.press
        self.selected_agent('search-planner')
        old=int(page.locator('#x').input_value())
        press('ArrowRight')
        press('Shift+ArrowRight')
        self.assertEqual(int(page.locator('#x').input_value()),old+11)
        press('Control+d')
        self.assertEqual(page.locator('.node').count(),4)
        press('F2')
        expect(page.locator('#name')).to_be_focused()
        page.keyboard.type('Draft')
        press('Enter')
        press('Control+g')
        expect(page.locator('#item-id')).to_be_focused(timeout=1200)
        page.keyboard.press('Escape')
        self.assertEqual(page.locator('#name').input_value(),'Draft')

    def test_canvas_cut_restore(self):
        page=self.nested_canvas()
        original=self.save_new()['design']
        self.selected_agent('evidence-reviewer')
        page.keyboard.press('Control+x')
        self.assertEqual(page.locator('.node').count(),2)
        page.keyboard.press('Control+v')
        self.assertEqual(self.export_design(),original)
        page.keyboard.press('Control+z')
        self.assertEqual(page.locator('.node').count(),2)
        page.keyboard.press('Control+z')
        self.assertEqual(self.export_design(),original)

    def test_canvas_input_shortcuts(self):
        page=self.page
        self.selected_agent('search-planner')
        page.keyboard.press('Control+c')
        role=page.locator('#role')
        role.fill('Native text')
        role.press('Control+a')
        role.press('Control+c')
        role.press('End')
        role.press('Control+v')
        expect(role).to_have_value('Native textNative text')
        role.press('Control+z')
        expect(role).to_be_focused(timeout=1200)
        expect(role).to_have_value('Native text')
        self.assertEqual(page.locator('.node').count(),3)

    def test_save_shortcut_keeps_role_selection_and_respects_focus_change(self):
        page = self.page
        self.selected_agent("search-planner")
        role = page.locator("#role")
        page.locator("#in").click()
        zoom = page.locator("#percent").text_content()
        role.fill("Draft text")
        role.evaluate("el => el.setSelectionRange(0, 5)")
        writes = []

        def save_request(route):
            writes.append(route.request.method)
            if route.request.method == "PUT":
                page.locator("#project-name").focus()
            route.continue_()

        page.route("**/api/projects**", save_request)
        with page.expect_response(lambda res: res.request.method == "POST") as response:
            page.keyboard.press("Control+s")
        project = response.value.json()
        self.assertEqual(project["design"]["agents"]["search-planner"]["role"], "Draft text")
        expect(page.locator("#status")).to_contain_text(f"Saved · v{project['version']}")
        expect(role).to_be_focused()
        self.assertEqual(role.evaluate("el => [el.selectionStart, el.selectionEnd]"), [0, 5])
        page.keyboard.press("f")
        expect(role).to_have_value("f text")
        expect(page.locator("#percent")).to_have_text(zoom)
        page.keyboard.press("Control+s")
        expect(page.locator("#status")).to_contain_text(f"Saved · v{project['version'] + 1}")
        expect(page.locator("#project-name")).to_be_focused()
        self.assertEqual(writes, ["POST", "PUT"])

    def test_canvas_card_menu_and_clipboard_scope(self):
        page=self.page
        page.locator('[data-node="review-writer"] .node').click(button='right')
        page.locator('[data-command="c"]').click()
        page.locator('#card-edit').click()
        page.locator('[data-command="v"]').click()
        self.assertEqual(page.locator('.node').count(),4)
        self.assertIn('Review Writer',page.locator('#name').input_value())
        page.locator('#card-edit').click()
        page.keyboard.press('ArrowDown')
        expect(page.locator('[data-command="x"]')).to_be_focused()
        page.keyboard.press('Escape')
        expect(page.locator('#card-menu')).to_be_hidden()
        page.once('dialog',lambda d:d.accept())
        page.locator('#projects').click()
        page.locator('[data-example="nested-teams"]').click()
        expect(page.locator('[data-nav-group="empty"]')).to_be_visible()
        page.locator('#card-edit').click()
        expect(page.locator('[data-command="v"]')).to_be_disabled()

    def test_canvas_zoom_pan_save_and_edge_delete(self):
        page=self.page
        press=page.keyboard.press
        self.selected_agent('search-planner')
        initial=page.locator('#percent').text_content()
        page.locator('#in').click()
        self.assertNotEqual(initial,page.locator('#percent').text_content())
        press('f')
        self.assertEqual(initial,page.locator('#percent').text_content())
        press('h')
        expect(page.locator('#pan')).to_have_attribute('aria-pressed','true')
        press('v')
        expect(page.locator('#select')).to_have_attribute('aria-pressed','true')
        page.locator('[data-edge="0"]').press('Enter')
        page.once('dialog',lambda d:d.accept())
        press('Delete')
        self.assertEqual(page.locator('[data-edge]').count(),1)
        press('Control+z')
        self.assertEqual(page.locator('[data-edge]').count(),2)
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/projects')) as saved:
            press('Control+s')
        self.assertEqual(saved.value.status,201)

    def test_canvas_modal_and_korean_shortcuts(self):
        page=self.page
        page.goto('/?lang=ko')
        self.selected_agent('search-planner')
        page.locator('#add-agent').click()
        page.locator('#node-id').fill('text')
        page.keyboard.press('Control+a')
        page.keyboard.press('Backspace')
        expect(page.locator('#node-id')).to_have_value('')
        page.keyboard.press('Escape')
        expect(page.locator('dialog')).to_be_hidden()
        page.evaluate("""document.body.dispatchEvent(new KeyboardEvent('keydown',
            {key:'ㅁ',code:'KeyA',ctrlKey:true,bubbles:true}))""")
        self.assertEqual(page.locator('.node[aria-pressed=true]').count(),3)
        page.locator('#card-edit').click()
        expect(page.locator('[data-command="c"]')).to_contain_text('복사')
        page.locator('[data-command="d"]').click()
        self.assertEqual(page.locator('.node').count(),6)

    def test_role_and_drag_persist_after_reload(self):
        initial = self.save_new()
        node = self.selected_agent("search-planner")
        role = "Develop and register reproducible search queries."
        self.page.locator("#role").fill(role)
        box = node.bounding_box()
        start_x = box["x"] + box["width"] / 2
        start_y = box["y"] + box["height"] / 2
        self.page.mouse.move(start_x, start_y)
        self.page.mouse.down()
        self.page.mouse.move(start_x + 70, start_y + 95, steps=8)
        self.page.mouse.up()
        moved_box = node.bounding_box()
        self.assertAlmostEqual(moved_box["x"], box["x"] + 70, delta=2)
        self.assertAlmostEqual(moved_box["y"], box["y"] + 95, delta=2)
        saved = self.save_draft()
        agent = initial["design"]["agents"]["search-planner"]
        moved_agent = saved["design"]["agents"]["search-planner"]
        x, y = moved_agent["x"], moved_agent["y"]
        self.assertGreater(x, agent["x"])
        self.assertGreater(y, agent["y"])
        agent.update(role=role, x=x, y=y)
        self.assertEqual(saved["design"], initial["design"])
        self.page.reload()
        self.selected_agent("search-planner")
        expect(self.page.locator("#role")).to_have_value(role)
        expect(self.page.locator("#x")).to_have_value(str(x))
        expect(self.page.locator("#y")).to_have_value(str(y))

    def test_two_tabs_keep_winning_revision_and_preserve_unsaved_conflict(self):
        original = self.save_new()
        other = self.context.new_page()
        other.goto(self.page.url)
        other.locator('[data-node="search-planner"] .node').click()
        other.locator("#role").fill("Unsaved second editor")

        self.selected_agent("search-planner")
        self.page.locator("#role").fill("Committed first editor")
        winner = self.save_draft()

        def check_draft():
            expect(other.locator("#role")).to_have_value("Unsaved second editor")
            expect(other.locator("#status")).to_have_text("Unsaved")
            self.assertEqual(self.get_project(other), winner)

        for key in ("Enter", "Escape", None):
            with other.expect_response(lambda res: res.request.method == "PUT") as response:
                if key == "Enter":
                    other.locator("#role").press("Control+s")
                else:
                    other.locator("#save").click()
            self.assertEqual(response.value.status, 409)
            expect(other.locator("#conflict")).to_be_visible()
            keep = other.locator("#keep-editing.primary")
            expect(keep).to_have_text("Keep editing")
            expect(keep).to_be_focused()
            check_draft()
            if key:
                other.keyboard.press(key)
                expect(other.locator("dialog")).to_be_hidden()
                check_draft()
                other.locator("#undo").click()
                expect(other.locator("#role")).to_have_value(original["design"]["agents"]["search-planner"]["role"])
                other.locator("#redo").click()
                check_draft()

        copy = self.export_design("#copy", other)
        self.assertEqual(copy["agents"]["search-planner"]["role"], "Unsaved second editor")
        other.once("dialog", lambda dialog: dialog.dismiss())
        with other.expect_event("dialog") as canceled:
            other.locator("#reload").click()
        self.assertEqual(canceled.value.type, "confirm")
        expect(other.locator("#conflict")).to_be_visible()
        check_draft()
        other.once("dialog", lambda dialog: dialog.accept())
        with other.expect_event("dialog") as confirmed:
            other.locator("#reload").click()
        self.assertEqual(confirmed.value.type, "confirm")
        expect(other.locator("#role")).to_have_value("Committed first editor")
        self.assertEqual(self.get_project(other), winner)

    def test_download_and_import_keep_raw_examples_and_reject_duplicate_keys(self):
        for name in ("task-review", "experiment-analysis", "parallel-review"):
            with self.subTest(example=name):
                source = EXAMPLES / f"{name}.json"
                self.page.locator("#open").click()
                self.page.locator(f'[data-example="{name}"]').click()
                expected = json.loads(source.read_bytes())
                expect(self.page.locator("#project-name")).to_have_value(expected["name"])
                with self.page.expect_download() as download:
                    self.page.locator("#download").click()
                exported = download.value.path()
                self.assertEqual(json.loads(exported.read_bytes()), expected)
                with self.page.expect_response(
                    lambda res: res.request.method == "POST" and res.url.endswith("/api/projects")
                ) as imported:
                    self.page.locator("#import-file").set_input_files(exported)
                self.assertEqual(imported.value.status, 201, imported.value.text())
                self.assertEqual(imported.value.json()["design"], expected)
                expect(self.page).to_have_url(f"{self.base_url}/#{imported.value.json()['id']}")

        with self.page.expect_response(
            lambda res: res.request.method == "POST" and res.url.endswith("/api/projects")
        ) as rejected:
            self.page.locator("#import-file").set_input_files({
                "name": "duplicate.json", "mimeType": "application/json",
                "buffer": b'{"name": "First", "name": "Second", "agents": {}, "connections": []}',
            })
        self.assertEqual(rejected.value.status, 422)
        expect(self.page.locator("#error")).to_be_visible()
        expect(self.page.locator("#project-name")).to_have_value(expected["name"])

    def test_editing_imported_role_preserves_fields_outside_the_inspector(self):
        source = EXAMPLES / "experiment-analysis.json"
        expected = json.loads(source.read_bytes())
        expected["metadata"] = {"registration": "OSF draft", "tags": ["pilot", "repeat"]}
        expected["agents"]["reviewer"]["annotations"] = {"notes": ["Retain full provenance"]}
        with self.page.expect_response(
            lambda res: res.request.method == "POST" and res.url.endswith("/api/projects")
        ) as imported:
            self.page.locator("#import-file").set_input_files({
                "name": "annotated-experiment.json",
                "mimeType": "application/json",
                "buffer": json.dumps(expected).encode(),
            })
        self.assertEqual(imported.value.status, 201, imported.value.text())
        self.selected_agent("reviewer")
        role = "Review the published results and record the evidence for each conclusion."
        self.page.locator("#role").fill(role)
        expected["agents"]["reviewer"]["role"] = role
        self.assertEqual(self.save_draft()["design"], expected)
        self.page.reload()
        self.selected_agent("reviewer")
        expect(self.page.locator("#role")).to_have_value(role)
        self.assertEqual(self.export_design(), expected)

    def test_permission_inspector_displays_read_only_and_denied(self):
        self.page.locator("#open").click()
        self.page.locator('[data-example="experiment-analysis"]').click()
        self.selected_agent("reviewer")
        self.page.locator("#access").click()
        expect(self.page.locator('[data-resource="analysis-notes"][data-mode="read"]')).to_be_visible()
        expect(self.page.locator('[data-resource="experiment-results"][data-mode="read"]')).to_be_visible()
        self.selected_agent("external-analyst")
        self.page.locator("#access").click()
        expect(self.page.locator('[data-resource="analysis-notes"][data-mode="none"]')).to_be_visible()

    def test_connection_editor_rejects_duplicates_and_saves_only_confirmed_changes(self):
        original = self.save_new()
        self.page.locator("#add-edge").click()
        self.page.locator("#source").select_option("search-planner")
        self.page.locator("#target").select_option("evidence-reviewer")
        self.page.locator("#create").click()
        expect(self.page.locator("#error")).to_be_visible()
        expect(self.page.locator("[data-edge]")).to_have_count(2)

        self.page.locator("#target").select_option("review-writer")
        self.page.locator("#create").click()
        expect(self.page.locator("[data-edge]")).to_have_count(3)
        self.page.locator("#undo").click()
        expect(self.page.locator("[data-edge]")).to_have_count(2)
        self.page.locator("#redo").click()
        expect(self.page.locator("[data-edge]")).to_have_count(3)
        project = self.save_draft()
        self.assertEqual(project["design"]["connections"][:2], original["design"]["connections"])
        self.assertEqual(project["design"]["connections"][2]["source"], "search-planner")
        self.assertEqual(project["design"]["connections"][2]["target"], "review-writer")
        self.page.reload()
        expect(self.page.locator("[data-edge]")).to_have_count(3)

    def test_execution_views_from_simulation_and_history(self):
        self.save_new()
        p = self.page
        p.locator("#run").click()
        p.locator("#run-input").fill("private simulation input")
        run = self.run_dialog("succeeded")
        p.locator("#run-execution").click()
        shell = p.locator("#ex-shell")
        expect(shell).to_be_visible()
        expect(shell).not_to_contain_text("private simulation input")
        expect(shell.locator("#ex-panel svg").first).to_be_visible()
        p.locator("#ex-prev").click()
        cursor = p.locator("#ex-cursor").input_value()
        for name in ("timeline", "lineage", "heatmap", "flow"):
            p.locator(f'[data-ex-view="{name}"]').click()
            expect(p.locator("#ex-cursor")).to_have_value(cursor)
        p.keyboard.press("Escape")
        expect(shell).not_to_be_visible()
        p.locator("#close").click()
        p.locator("#history").click()
        p.set_viewport_size({"width": 375, "height": 740})
        p.locator(f'[data-execution-run="{run["id"]}"]').click()
        expect(shell).to_be_visible()
        expect(shell.locator("#ex-close")).to_be_in_viewport()
        p.locator("#ex-close").click()
        expect(p.locator("[data-run]").first).to_be_visible()

    def test_virtual_runs_show_success_blocked_reason_and_history(self):
        self.save_new()
        self.page.locator("#run").click()
        expect(self.page.locator(".run-step")).to_have_count(3)
        prompt = "How does soil moisture affect seed germination?"
        self.page.locator("#run-input").fill(prompt)
        success = self.run_dialog("succeeded")
        self.assertEqual([step["agent"] for step in success["steps"]], TASKFLOW_PATH)
        expect(self.page.locator("#result")).to_contain_text(prompt)
        expect(self.page.locator("#result")).to_contain_text(success["steps"][-1]["output"])
        self.page.locator("#rerun").click()
        expect(self.page.locator("#run-input")).to_have_value(prompt)
        repeated = self.run_dialog("succeeded")
        self.assertNotEqual(repeated["id"], success["id"])
        self.assertEqual(repeated["steps"], success["steps"])
        self.page.locator("#close").click()

        self.page.locator("#run").click()
        self.page.locator(".remove-step").nth(1).click()
        blocked = self.run_dialog("blocked")
        self.assertEqual(blocked["path"], ["search-planner", "review-writer"])
        expect(self.page.locator("#result")).to_contain_text(blocked["error"])
        self.page.locator("#close").click()
        self.page.reload()
        self.page.locator("#history").click()
        self.page.locator(f'[data-run="{blocked["id"]}"]').click()
        expect(self.page.locator("#result")).to_have_attribute("data-status", "blocked")
        expect(self.page.locator("#result")).to_contain_text(blocked["error"])

    def test_repeated_node_path_records_failure_without_executing_steps(self):
        self.save_new()
        self.page.locator("#run").click()
        self.page.locator("#add-step").click()
        self.page.locator(".run-step").last.select_option("search-planner")
        failed = self.run_dialog("failed")
        self.assertEqual(failed["path"], [*TASKFLOW_PATH, "search-planner"])
        self.assertEqual(failed["steps"], [])
        expect(self.page.locator("#result")).to_contain_text(failed["error"])


if __name__ == "__main__":
    unittest.main()
