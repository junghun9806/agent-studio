"""Playwright checks for a saved project with a group containing search-planner."""


def check_navigation(page, expect):
    tree = page.locator("#tree")
    overview = tree.locator("[data-nav-overview]")
    group = tree.locator('[data-nav-group="review-team"]')
    member = tree.locator('[data-nav-agent="search-planner"]')
    canvas = page.locator('[data-node="search-planner"] .node')
    project = page.url.split("#")[1]
    for lang, title, home, other in [
        ("en", "Project navigation", "Project overview", "Ungrouped"),
        ("ko", "프로젝트 탐색", "프로젝트 개요", "미분류"),
    ]:
        if lang == "ko":
            page.locator("#language").click()
        expect(page.locator("html")).to_have_attribute("lang", lang)
        expect(tree.locator("summary")).to_have_text(title)
        expect(overview).to_have_text(home)
        expect(tree.locator("h3")).to_have_text(other)
        assert page.url.endswith("#" + project)
        overview.focus()
        page.keyboard.press("Tab")
        expect(group).to_be_focused()
        page.keyboard.press("Space")
        expect(member).to_be_hidden()
        expect(group).to_be_focused()
        page.keyboard.press("Enter")
        expect(member).to_be_visible()
        expect(group).to_be_focused()
        page.keyboard.press("Tab")
        expect(member).to_be_focused()
        page.keyboard.press("Enter")
        expect(canvas).to_have_attribute("aria-pressed", "true")
        overview.press("Space")
        expect(overview).to_have_attribute("aria-current", "true")
        expect(canvas).to_have_attribute("aria-pressed", "false")

    page.set_viewport_size({"width": 390, "height": 660})
    tree.locator("summary").press("Enter")
    expect(overview).to_be_hidden()
    expect(page.locator("#canvas")).to_be_visible()
    tree.locator("summary").press("Space")
    expect(overview).to_be_visible()
