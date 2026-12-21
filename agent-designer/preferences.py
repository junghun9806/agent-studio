"""Application defaults shared by all Studio designs."""

import re

from design import ROOT, read_catalog


PREFERENCES = ROOT / ".openclaw-runtime" / "agent-studio-preferences.json"
MIDNIGHT = {
    "background": "#1c1e23", "grid": "#343841", "node": "#2e343e", "selected_node": "#344969",
    "outline": "#565f70", "selected_outline": "#86b5ff", "text": "#f4f6fa", "muted": "#b8c2d1",
    "group": "#232830", "group_border": "#515b6c", "group_header": "#394557", "group_text": "#f0f4ff",
    "route": "#69d3b8", "delegation": "#a8baf5", "selection": "#ffffff",
}
THEMES = {
    "Midnight": MIDNIGHT,
    "Slate": dict(
        MIDNIGHT, background="#222830", grid="#3c4654", node="#343e49", selected_node="#3b5063",
        outline="#566577", selected_outline="#a4d6ff", group="#2b3440", group_border="#576c83",
        group_header="#3d5368", route="#64d6b5", delegation="#a9cafa",
    ),
    "Paper": {
        "background": "#f7f9fd", "grid": "#c8d3e7", "node": "#ffffff", "selected_node": "#e8ebff",
        "outline": "#9daeca", "selected_outline": "#4b55c0", "text": "#17233b", "muted": "#52617b",
        "group": "#edf1fb", "group_border": "#a7b3cb", "group_header": "#dbe3f7", "group_text": "#263555",
        "route": "#177b68", "delegation": "#545db4", "selection": "#25365c",
    },
}
ZOOM_LEVELS = {"Fit to window": None, "75%": .75, "100%": 1., "125%": 1.25, "150%": 1.5}
WHEEL_MODES = ("Scroll", "Zoom")
GRID_SPACING = ("20", "28", "40", "56")
DEFAULTS = {
    "canvasTheme": "Midnight",
    "routeColor": "",
    "delegationColor": "",
    "showGrid": True,
    "gridSpacing": "28",
    "showModelNames": True,
    "showAllLinks": False,
    "startupZoom": "Fit to window",
    "mouseWheel": "Scroll",
    "confirmConnectionDelete": True,
    "copyExternalLinks": True,
    "doubleClickRename": True,
}


def load_preferences(path):
    values = DEFAULTS.copy()
    stored = read_catalog(path)
    choices = {
        "canvasTheme": THEMES, "gridSpacing": GRID_SPACING, "startupZoom": ZOOM_LEVELS, "mouseWheel": WHEEL_MODES,
    }
    for key, default in values.items():
        value = stored.get(key, default)
        if isinstance(default, bool) and isinstance(value, bool):
            values[key] = value
        elif isinstance(value, str):
            if key in choices and value in choices[key]:
                values[key] = value
            elif key in ("routeColor", "delegationColor") and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                values[key] = value
    return values
