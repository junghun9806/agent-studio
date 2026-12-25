"""Measure first paint before any locator action can scroll the target into view."""
import unittest

if __package__:
    from . import test_browser as browser
else:
    import test_browser as browser


@unittest.skipIf(browser.sync_playwright is None, "Python Playwright is not installed")
class Discovery(unittest.TestCase):
    setUpClass = classmethod(browser.StudioBrowserTests.setUpClass.__func__)
    setUp = browser.StudioBrowserTests.setUp

    def load(self, lang):
        p = self.page
        p.set_viewport_size({"width": 320, "height": 800})
        p.goto("/?lang=" + lang)
        p.locator('[data-node="search-planner"]').wait_for()
        browser.expect(p.locator("html")).to_have_attribute("lang", lang)
        p.evaluate("document.fonts.ready.then(() => true)")
        return p

    def test_D1_overview(self):
        for lang in ("en", "ko"):
            with self.subTest(lang=lang):
                p = self.load(lang)
                overview = p.locator("[data-nav-overview]")
                browser.expect(overview).to_be_in_viewport(ratio=1, timeout=1500)

    def test_D2_actions_or_visible_cue(self):
        for lang in ("en", "ko"):
            with self.subTest(lang=lang):
                p = self.load(lang)
                hidden = p.locator("nav").evaluate("""bar => {
                    const edge = bar.getBoundingClientRect().right;
                    return [...bar.querySelectorAll('button')]
                        .filter(b => b.getBoundingClientRect().left >= edge)
                        .map(b => b.id);
                }""")
                if hidden:
                    # Persistent cue for devices with auto-hidden scrollbars.
                    cue = p.locator('nav [aria-haspopup="menu"], [data-nav-more], [data-nav-scroll]')
                    self.assertTrue(any(c.is_visible() and c.bounding_box()["x"] < 320
                                        for c in cue.all()), (lang, hidden))
                    for direction, target in (("right", "#help"), ("left", "#projects")):
                        arrow = p.locator(f'[data-nav-scroll="{direction}"]')
                        browser.expect(arrow).to_be_in_viewport(ratio=1)
                        browser.expect(arrow).to_be_enabled()
                        for _ in range(p.locator("nav button").count()):
                            if arrow.get_attribute("aria-disabled") == "true":
                                break
                            arrow.click()
                        browser.expect(arrow).to_have_attribute("aria-disabled", "true")
                        browser.expect(p.locator(target)).to_be_in_viewport(ratio=0.95)

    def test_D3_tab_to_help_and_return(self):
        for lang in ("en", "ko"):
            with self.subTest(lang=lang):
                p = self.load(lang)
                p.locator("#automation").focus()
                for control in ("compare", "history", "board", "openclaw", "help"):
                    p.keyboard.press("Tab")
                    button = p.locator("#" + control)
                    browser.expect(button).to_be_focused()
                    browser.expect(button).to_be_in_viewport(ratio=0.95)
                p.keyboard.press("Enter")
                browser.expect(p.locator("dialog")).to_be_visible()
                p.keyboard.press("Escape")
                browser.expect(p.locator("#help")).to_be_focused()

    def test_D4_first_shortcut_and_zoom(self):
        for lang in ("en", "ko"):
            with self.subTest(lang=lang):
                p = self.load(lang)
                p.keyboard.press("h")
                browser.expect(p.locator("#pan")).to_have_attribute("aria-pressed", "true")
                p.keyboard.press("v")
                browser.expect(p.locator("#select")).to_have_attribute("aria-pressed", "true")
                p.locator("#percent").click(timeout=2500)
                p.locator("#in").click(timeout=2500)
                browser.expect(p.locator("#percent")).to_have_text("120%")

    def test_D5_card_focus(self):
        p = self.page
        for lang in ("en", "ko"):
            for action in ("copy", "move"):
                with self.subTest(lang=lang, action=action):
                    p.goto("/?lang=" + lang)
                    node = p.locator('[data-node="search-planner"] .node')
                    node.click()
                    if action == "copy":
                        p.locator("#card-edit").click()
                        p.keyboard.press("Enter")
                        browser.expect(p.locator("#card-menu")).to_be_hidden()
                        browser.expect(p.locator("#notice")).to_be_visible()
                        self.assertTrue(p.evaluate("""() => document.activeElement.matches(
                            '#card-edit, [data-node="search-planner"] .node')"""))
                    else:
                        node.focus()
                        p.keyboard.press("Shift+ArrowRight")
                        browser.expect(p.locator("#undo")).to_be_enabled()
                        browser.expect(node).to_be_focused(timeout=1500)

    def test_D6_skill_escape(self):
        p = self.page
        for lang in ("en", "ko"):
            with self.subTest(lang=lang):
                p.goto("/?lang=" + lang)
                p.locator('[data-node="search-planner"]').wait_for()
                for selector in ("#projects", '[data-example="chart-comparison"]',
                                 '[data-node="analyst"] .node', "#edit-route",
                                 "#task-library summary", "#copy-ref"):
                    p.locator(selector).click(timeout=5000)
                p.locator("#task-version").fill("1.1")
                p.locator("#task-content").fill("Check labels · 단위 확인")
                p.keyboard.press("Escape")
                browser.expect(p.locator("#task-keep")).to_be_visible(timeout=1500)
                p.locator("#task-keep").click()
                browser.expect(p.locator("#task-version")).to_have_value("1.1")
                browser.expect(p.locator("#task-content")).to_have_value("Check labels · 단위 확인")
