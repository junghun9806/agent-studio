import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from copy import deepcopy
from pathlib import Path
from tkinter import colorchooser, filedialog, font as tkfont, messagebox, simpledialog, ttk
from uuid import uuid4

from desktop_locale import tr
from analysis import compare, load_design_file
from design import (
    ACCESS_MODES, AGENT_IDENTIFIER, CHANNEL_DOCS, CONFIG, IDENTIFIER, RESOURCE_TYPES, THINKING_LEVELS,
    bundled_skills, channel_catalog, descendants, export_design, group_agents, group_lineage, import_openclaw, new_design,
    promote_group, remove_resource, resolve_access, save_design, set_agent_access, simulate, validate,
    validate_resource_sources, write_json,
)
from model_catalog import PROVIDERS, bundled_models, installed_models
from github_skills import download_skill, list_skills, preview_skill, search_repositories, skill_description, source_url
from preferences import DEFAULTS, GRID_SPACING, PREFERENCES, THEMES, WHEEL_MODES, ZOOM_LEVELS, load_preferences


ACCESS_MODES = {k: tr(v) for k, v in ACCESS_MODES.items()}
RESOURCE_TYPES = {k: tr(v) for k, v in RESOURCE_TYPES.items()}

BACKGROUND = "#1b1d21"
BAR = "#272a30"
PANEL = "#292c32"
WELL = "#21242a"
HOVER = "#353b45"
SELECTED = "#304869"
LINE = "#414650"
INK = "#eef0f4"
MUTED = "#b2bac8"
ACCENT = "#3b70d7"
ACCENT_HOVER = "#3769ca"
DANGER = "#f5a3af"
NODE_W, NODE_H = 188, 62
GRAPH_W, GRAPH_H = 740, 510


class Studio:
    def __init__(self, root, *, auto_import=True):
        self.root = root
        self.is_aqua = root.tk.call("tk", "windowingsystem") == "aqua"
        shortcut = "Command" if self.is_aqua else "Control"
        self.shortcut_label = "⌘" if self.is_aqua else "Ctrl+"
        self.design = new_design()
        self.channel_catalog = channel_catalog()
        self.settings = load_preferences(PREFERENCES)
        self.path = None
        self.selection = None
        self.selected_nodes = set()
        self.connecting = False
        self.source = None
        self.drag = None
        self.marquee = None
        self.dirty = False
        self.undo_history = []
        self.saved_design = deepcopy(self.design)
        self.fields = {}
        self.node_clipboard = None
        self.model_cache = {}
        self.model_loading = set()
        self.model_results = queue.SimpleQueue()
        self.active_model_picker = None
        self.inspector_tabs = None
        self.inspector_selection = None
        startup_zoom = ZOOM_LEVELS[self.settings["startupZoom"]]
        self.zoom = startup_zoom or 1.0
        self.fit_on_resize = startup_zoom is None
        self.show_all_links = tk.BooleanVar(value=self.settings["showAllLinks"])
        self.agent_filter = tk.StringVar()
        self.agent_count = tk.StringVar()
        self.workflow_count = tk.StringVar()
        self.zoom_label = tk.StringVar()
        self.project_name = tk.StringVar(value=self.design["name"])
        self.status = tk.StringVar(value=tr("Add an agent or import your existing OpenClaw design."))
        root.title("Agent Studio")
        root.geometry("1370x790")
        root.minsize(1010, 640)
        root.configure(bg=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)
        fonts = set(tkfont.families(root))
        default_font = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
        default_mono = tkfont.nametofont("TkFixedFont", root=root).actual("family")
        self.ui_font = next((name for name in ("Segoe UI Variable Text", "Segoe UI", "Inter") if name in fonts), default_font)
        self.mono_font = next((name for name in ("Cascadia Mono", "Consolas") if name in fonts), default_mono)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=(self.ui_font, 10), foreground=INK, background=PANEL,
                        bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL, fieldbackground=WELL,
                        selectbackground=SELECTED, selectforeground=INK, troughcolor=WELL)
        style.configure("Toolbar.TFrame", background=BAR)
        style.configure("Toolbar.TLabel", background=BAR, foreground=MUTED)
        style.configure("Status.TLabel", background=BACKGROUND, foreground=MUTED)
        style.configure("TPanedwindow", background=BACKGROUND)
        style.configure("TButton", padding=(11, 5), background="#31353d", bordercolor=LINE,
                        lightcolor="#31353d", darkcolor="#31353d", focuscolor="#8db8ff")
        style.map("TButton", background=[("disabled", WELL), ("pressed", SELECTED), ("active", HOVER)],
                  foreground=[("disabled", "#8992a2")], bordercolor=[("focus", "#8db8ff")])
        style.configure("Accent.TButton", background=ACCENT, foreground="white", bordercolor=ACCENT,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        style.map("Accent.TButton", background=[("disabled", WELL), ("pressed", "#2856ac"), ("active", ACCENT_HOVER)],
                  foreground=[("disabled", "#8992a2")])
        style.configure("TEntry", padding=5, insertcolor=INK)
        style.configure("TCombobox", padding=4, arrowcolor=INK, insertcolor=INK)
        style.map("TCombobox", fieldbackground=[("readonly", WELL), ("disabled", PANEL)],
                  foreground=[("disabled", MUTED)], arrowcolor=[("disabled", MUTED)])
        style.map("TCheckbutton", background=[("active", PANEL)],
                  indicatorbackground=[("selected", ACCENT), ("!selected", WELL)],
                  indicatorforeground=[("selected", "white")])
        style.configure("TNotebook", borderwidth=0, tabmargins=(0, 0, 0, 4),
                        bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL)
        style.configure("TNotebook.Tab", padding=(6, 5), font=(self.ui_font, 9), background=PANEL,
                        bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, foreground=MUTED,
                        focuscolor="#8db8ff")
        tab_colors = [("selected", SELECTED), ("active", HOVER), ("!selected", PANEL)]
        style.map("TNotebook.Tab", padding=[], background=tab_colors, bordercolor=tab_colors,
                  lightcolor=tab_colors, darkcolor=tab_colors, foreground=[("selected", "#d9e9ff")])
        style.configure("Roster.Treeview", rowheight=31, borderwidth=0, fieldbackground=WELL, background=WELL)
        style.map("Roster.Treeview", background=[("selected", SELECTED)], foreground=[("selected", INK)])
        for direction in ("Vertical", "Horizontal"):
            style.configure(f"{direction}.TScrollbar", troughcolor=WELL,
                            background="#535c6b", lightcolor="#535c6b", darkcolor="#535c6b",
                            arrowcolor=INK, arrowsize=10)
            style.map(f"{direction}.TScrollbar", background=[("active", "#697688"), ("pressed", "#7e8c9f")])
        root.option_add("*TCombobox*Listbox.background", WELL)
        root.option_add("*TCombobox*Listbox.foreground", INK)
        root.option_add("*TCombobox*Listbox.selectBackground", SELECTED)
        root.option_add("*TCombobox*Listbox.selectForeground", INK)

        header = tk.Frame(root, bg=BAR, padx=20, pady=10)
        header.pack(fill="x")
        mark = tk.Canvas(header, bg=BAR, width=44, height=44, highlightthickness=0)
        mark.pack(side="left", padx=(0, 11))
        self.rounded_box(mark, 1, 1, 43, 43, 15, fill=ACCENT, outline="")
        mark.create_line(14, 22, 29, 14, 14, 22, 29, 30, fill="white", width=2, capstyle="round")
        for x, y in ((14, 22), (29, 14), (29, 30)):
            mark.create_oval(x - 3, y - 3, x + 3, y + 3, fill="white", outline="")
        brand = tk.Frame(header, bg=BAR)
        brand.pack(side="left")
        tk.Label(brand, text="Agent Studio", font=(self.ui_font, 16, "bold"),
                 fg=INK, bg=BAR).pack(anchor="w")
        tk.Label(brand, text=tr("Workflow designer"), font=(self.ui_font, 9),
                 fg=MUTED, bg=BAR).pack(anchor="w")
        ttk.Button(header, text=tr("Export for Codex"), style="Accent.TButton", command=self.export).pack(side="right")
        ttk.Button(header, text=tr("Preferences"), command=self.preferences).pack(side="right", padx=(0, 8))
        ttk.Button(header, text=tr("Compare"), command=self.compare_design).pack(side="right", padx=8)

        toolbar = ttk.Frame(root, padding=(19, 7), style="Toolbar.TFrame")
        toolbar.pack(fill="x", pady=(1, 9))
        for label, command in (
            (tr("New"), self.new), (tr("Open"), self.open), (tr("Import OpenClaw"), self.import_config), (tr("Save"), self.save),
        ):
            ttk.Button(toolbar, text=label, command=command).pack(side="left", padx=(0, 6))
        ttk.Label(toolbar, text=tr("Design name"), style="Toolbar.TLabel").pack(side="left", padx=(18, 6))
        ttk.Entry(toolbar, textvariable=self.project_name, width=34).pack(side="left")
        self.project_name.trace_add("write", self.name_changed)
        ttk.Label(root, textvariable=self.status, padding=(16, 8), style="Status.TLabel").pack(side="bottom", fill="x")

        body = ttk.Panedwindow(root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=14)
        agents = ttk.Frame(body, padding=(13, 12))
        graph = ttk.Frame(body, padding=(13, 12))
        detail = ttk.Frame(body, padding=(13, 12), width=335)
        body.add(graph, weight=1)
        body.add(agents, weight=0)
        body.add(detail, weight=0)

        ttk.Label(agents, text=tr("LIBRARY"), font=(self.ui_font, 8, "bold"), foreground=MUTED).pack(anchor="w")
        ttk.Label(agents, text=tr("Agents"), font=(self.ui_font, 15, "bold")).pack(anchor="w")
        ttk.Label(agents, textvariable=self.agent_count, foreground=MUTED).pack(anchor="w", pady=(2, 8))
        ttk.Label(agents, text=tr("Search by name or ID"), foreground=MUTED).pack(anchor="w")
        ttk.Entry(agents, textvariable=self.agent_filter, width=19).pack(fill="x", pady=(4, 7))
        self.agent_filter.trace_add("write", self.refresh_agent_list)
        self.group_picker = ttk.Combobox(agents, state="readonly", width=19)
        self.group_picker.bind("<<ComboboxSelected>>", self.pick_group_from_roster)
        roster = self.roster = ttk.Frame(agents)
        roster.pack(fill="both", expand=True, pady=(0, 8))
        self.agent_list = ttk.Treeview(roster, show="tree", selectmode="browse", style="Roster.Treeview", height=9)
        self.agent_list.column("#0", width=164, minwidth=90)
        self.agent_list.tag_configure("alternate", background="#272b33")
        scroll = ttk.Scrollbar(roster, orient="vertical", command=self.agent_list.yview)
        self.agent_list.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.agent_list.pack(fill="both", expand=True)
        self.agent_list.bind("<<TreeviewSelect>>", self.select_list)
        ttk.Button(agents, text=tr("+ Add agent"), style="Accent.TButton", command=self.add_agent).pack(fill="x")

        graph_header = ttk.Frame(graph)
        graph_header.pack(fill="x")
        heading = ttk.Frame(graph_header)
        heading.pack(side="left")
        ttk.Label(heading, text=tr("DESIGN CANVAS"), font=(self.ui_font, 8, "bold"), foreground=MUTED).pack(anchor="w")
        ttk.Label(heading, text=tr("Workflow"), font=(self.ui_font, 18, "bold")).pack(anchor="w")
        ttk.Label(graph_header, textvariable=self.workflow_count, foreground=MUTED).pack(side="right")
        actions = ttk.Frame(graph)
        actions.pack(fill="x", pady=(9, 0))
        self.link_button = ttk.Button(actions, text=tr("+ Connect"), command=self.start_link)
        self.link_button.pack(side="left", padx=(0, 6))
        ttk.Button(actions, text=tr("+ Channel"), command=self.choose_channel).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text=tr("+ Group"), command=self.add_group).pack(side="left")
        ttk.Checkbutton(actions, text=tr("Show all links"), variable=self.show_all_links,
                        command=self.draw).pack(side="right", padx=8)
        graph_legend = ttk.Frame(graph)
        graph_legend.pack(fill="x", pady=(6, 8))
        self.route_swatch = tk.Frame(graph_legend, width=12, height=5, highlightthickness=1, highlightbackground=LINE)
        self.route_swatch.pack(side="left", padx=(0, 5))
        ttk.Label(graph_legend, text=tr("Channel route"), foreground=MUTED).pack(side="left")
        self.delegation_swatch = tk.Frame(graph_legend, width=12, height=5, highlightthickness=1, highlightbackground=LINE)
        self.delegation_swatch.pack(side="left", padx=(14, 5))
        ttk.Label(graph_legend, text=tr("Delegation"), foreground=MUTED).pack(side="left")
        ttk.Label(graph_legend, text=tr("Dashed: outbound message"), foreground=MUTED).pack(side="left", padx=(14, 0))
        surface = ttk.Frame(graph)
        self.canvas = tk.Canvas(surface, bd=0, highlightthickness=0, width=610, height=450)
        xscroll = ttk.Scrollbar(surface, orient="horizontal", command=self.canvas.xview)
        yscroll = ttk.Scrollbar(surface, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        surface.columnconfigure(0, weight=1)
        surface.rowconfigure(0, weight=1)
        graph_footer = ttk.Frame(graph)
        graph_footer.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(graph_footer, text=tr("Fit"), command=self.fit_graph).pack(side="right")
        ttk.Button(graph_footer, text="+", width=2, command=lambda: self.change_zoom(1.2)).pack(side="right", padx=4)
        ttk.Label(graph_footer, textvariable=self.zoom_label, width=6, anchor="center").pack(side="right")
        ttk.Button(graph_footer, text="−", width=2, command=lambda: self.change_zoom(1 / 1.2)).pack(side="right", padx=4)
        ttk.Label(graph_footer, text=f"Shift+click  ·  Box select  ·  {self.shortcut_label}G  ·  Delete",
                  foreground=MUTED).pack(side="left")
        surface.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.resize_graph)
        self.canvas.bind("<ButtonPress-1>", self.canvas_click)
        self.canvas.bind("<Double-Button-1>", self.canvas_rename)
        self.canvas.bind("<B1-Motion>", self.canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self.end_drag)
        self.canvas.bind("<Escape>", lambda _: self.cancel_link())
        self.canvas.bind("<MouseWheel>", self.scroll_graph)
        self.canvas.bind(f"<{shortcut}-MouseWheel>", self.zoom_wheel)
        if root.tk.call("tk", "windowingsystem") == "x11":
            for button in (4, 5):
                self.canvas.bind(f"<Button-{button}>", self.scroll_graph)
                self.canvas.bind(f"<Control-Button-{button}>", self.zoom_wheel)
        pan_button, menu_button = (3, 2) if self.is_aqua else (2, 3)
        self.canvas.bind(f"<ButtonPress-{pan_button}>", lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind(f"<B{pan_button}-Motion>", lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        self.canvas.bind(f"<Button-{menu_button}>", self.node_menu)
        if self.is_aqua:
            self.canvas.bind("<Control-Button-1>", self.node_menu)

        ttk.Label(detail, text=tr("PROPERTIES"), font=(self.ui_font, 8, "bold"), foreground=MUTED).pack(anchor="w")
        ttk.Label(detail, text=tr("Inspector"), font=(self.ui_font, 15, "bold")).pack(anchor="w")
        self.editor = ttk.Frame(detail, width=320)
        self.editor.pack(fill="both", expand=True, pady=(8, 0))
        root.bind(f"<{shortcut}-s>", lambda _: self.save())
        root.bind(f"<{shortcut}-c>", self.copy_shortcut)
        root.bind(f"<{shortcut}-v>", self.paste_shortcut)
        root.bind(f"<{shortcut}-d>", self.duplicate_shortcut)
        root.bind(f"<{shortcut}-z>", self.undo_shortcut)
        root.bind(f"<{shortcut}-g>", self.group_shortcut)
        root.bind("<Delete>", self.delete_shortcut)
        if self.is_aqua:
            root.bind("<BackSpace>", self.delete_shortcut)
        root.bind(f"<{shortcut}-comma>", lambda _: self.preferences())
        if auto_import and CONFIG.is_file():
            try:
                self.load(import_openclaw(), tr("Imported the existing OpenClaw workflow."))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                self.status.set(f"Could not import OpenClaw. {error}")
        self.refresh()

    def name_changed(self, *_):
        name = self.project_name.get()
        if name != self.design["name"]:
            self.record_undo()
            self.design["name"] = name
            self.dirty = True

    def flush(self):
        if not self.selection:
            return
        kind, key = self.selection
        if kind == "link":
            record = self.design["connections"][key]
        else:
            record = self.design[{"channel": "channels", "agent": "agents", "group": "groups"}[kind]][key]
        changes = {}
        for name, widget in self.fields.items():
            value = widget.get("1.0", "end-1c") if isinstance(widget, tk.Text) else widget.get().strip()
            if name == "thinking" and value == tr("Inherit default"):
                value = ""
            if name == "name" and not value:
                value = key
            if value != record.get(name, ""):
                changes[name] = value
        if changes:
            self.record_undo()
            record.update(changes)
            self.dirty = True

    def record_undo(self):
        self.undo_history.append((deepcopy(self.design), self.selection, self.selected_nodes.copy()))
        if len(self.undo_history) > 30:
            del self.undo_history[0]

    def undo_shortcut(self, event):
        if not self.editing_text(event):
            self.undo()
            return "break"

    def undo(self):
        self.flush()
        while self.undo_history and self.undo_history[-1][0] == self.design:
            self.undo_history.pop()
        if not self.undo_history:
            self.status.set(tr("Nothing to undo."))
            return
        snapshot, self.selection, self.selected_nodes = self.undo_history.pop()
        self.design.clear()
        self.design.update(snapshot)
        self.project_name.set(self.design["name"])
        self.drag = self.marquee = None
        self.dirty = self.design != self.saved_design
        self.cancel_link()
        self.refresh()
        self.status.set(tr("Undid the last design change."))

    def refresh(self):
        self.refresh_agent_list()
        self.refresh_group_picker()
        self.show_editor()
        self.draw()

    def refresh_group_picker(self):
        groups = self.design["groups"]
        self.visible_groups = sorted(groups, key=lambda key: (groups[key]["name"].casefold(), key))
        if not self.visible_groups:
            self.group_picker.pack_forget()
            return
        labels = [f"{groups[key]['name']} · {key}" for key in self.visible_groups]
        self.group_picker.configure(values=labels)
        if self.selection and self.selection[0] == "group":
            self.group_picker.current(self.visible_groups.index(self.selection[1]))
        else:
            self.group_picker.set(tr("Jump to group…"))
        self.group_picker.pack(fill="x", before=self.roster, pady=(0, 7))

    def pick_group_from_roster(self, _event):
        index = self.group_picker.current()
        if index >= 0:
            self.select_group(self.visible_groups[index])
            self.canvas.focus_set()

    def scrolling_list(self, parent, width, height):
        box = tk.Listbox(parent, width=width, height=height, font=(self.ui_font, 10),
                         bg=WELL, fg=INK, selectbackground=SELECTED,
                         selectforeground=INK, borderwidth=0, highlightthickness=1,
                         highlightbackground=LINE, exportselection=False, activestyle="none")
        scroll = ttk.Scrollbar(parent, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        box.pack(fill="both", expand=True)
        return box

    def refresh_agent_list(self, *_):
        existing = self.agent_list.get_children()
        if existing:
            self.agent_list.delete(*existing)
        visible = []
        query = self.agent_filter.get().strip().casefold()
        for key, agent in self.design["agents"].items():
            if query and query not in (agent["name"] + " " + key).casefold():
                continue
            tags = ("alternate",) if len(visible) % 2 else ()
            visible.append(key)
            self.agent_list.insert("", "end", iid=key, text=agent["name"], tags=tags)
            if self.selection == ("agent", key):
                self.agent_list.selection_set(key)
                self.agent_list.see(key)
        self.agent_count.set(f"{len(visible)} of {len(self.design['agents'])} agents")

    def select(self, selection, group=None):
        if group is None:
            group = {selection[1]} if selection and selection[0] in ("agent", "channel", "group") else set()
        group = self.selection_roots(group)
        if selection and selection[0] != "link" and selection[1] not in group:
            selection = self.node_selection(min(group, default=None))
        if selection == self.selection and group == self.selected_nodes:
            return
        self.flush()
        self.selection = selection
        self.selected_nodes = group
        self.refresh()

    def selection_parents(self):
        groups = self.design["groups"]
        parents = {key: [group["parent"]] for key, group in groups.items()}
        for key, group in groups.items():
            for agent in group["agents"]:
                parents.setdefault(agent, []).append(key)
        return parents

    def selection_roots(self, keys):
        groups = self.design["groups"]
        selected_groups = keys.intersection(groups)
        if not selected_groups:
            return keys
        parents = self.selection_parents()
        return {key for key in keys if all(selected_groups.isdisjoint(group_lineage(groups, parent))
                                           for parent in parents.get(key, []))}

    def expanded_selection(self):
        groups = self.design["groups"]
        expanded = self.selected_nodes.copy()
        for key in self.selected_nodes.intersection(groups):
            for child in descendants(groups, key):
                expanded.add(child)
                expanded.update(groups[child]["agents"])
        return expanded

    def select_list(self, _):
        selected = self.agent_list.selection()
        if selected and self.selection != ("agent", selected[0]):
            self.pick_agent(selected[0])
            self.reveal_node(selected[0])

    def add_agent(self):
        self.flush()
        key = simpledialog.askstring(tr("Add agent"), tr("Agent ID, for example hplc_analyst."), parent=self.root)
        if key is None:
            return
        key = key.strip()
        if not AGENT_IDENTIFIER.fullmatch(key) or key in self.design["channels"] | self.design["agents"] | self.design["groups"]:
            messagebox.showerror(
                tr("Agent ID"), tr("Use a unique ID of up to 48 characters. Start with a lowercase letter or digit. "
                "Use only lowercase letters, digits, hyphens, and underscores."), parent=self.root,
            )
            return
        x, y = self.free_position()
        self.record_undo()
        self.design["agents"][key] = {
            "name": key, "role": "", "input": "", "output": "", "model": "", "skills": {},
            "x": x, "y": y,
        }
        self.dirty = True
        self.agent_filter.set("")
        self.select(("agent", key))
        self.reveal_node(key)

    def free_position(self):
        nodes = self.design["agents"] | self.design["channels"] | self.design["groups"]
        index = 0
        while True:
            x, y = 110 + index % 3 * 240, 135 + index // 3 * 96
            if all(abs(node["x"] - x) > NODE_W + 12 or abs(node["y"] - y) > NODE_H + 12 for node in nodes.values()):
                return x, y
            index += 1

    def choose_channel(self):
        self.flush()
        taken = self.design["channels"] | self.design["agents"] | self.design["groups"]
        choices = {key: label for key, (label, _) in self.channel_catalog.items() if key not in taken}
        self.choose_item(
            tr("Add user channel"), tr("Choose an OpenClaw channel to place on the canvas."),
            choices, tr("Add channel"), self.add_channel,
            [(tr("Channel documentation"), lambda _dialog, _query: webbrowser.open(CHANNEL_DOCS))],
        )

    def add_channel(self, key):
        self.flush()
        x, y = self.free_position()
        self.record_undo()
        self.design["channels"][key] = {
            "name": self.channel_catalog[key][0], "account": "", "x": x, "y": y,
        }
        self.cancel_link()
        self.dirty = True
        self.select(("channel", key))
        self.reveal_node(key)
        self.status.set(f"Added {self.channel_catalog[key][0]}. Use Connections to choose its receiving agent.")

    def add_group(self, parent=""):
        self.flush()
        name = simpledialog.askstring(tr("Add group"), tr("Group name"), parent=self.root)
        if not name or not name.strip():
            return
        groups = self.design["groups"]
        selected = self.selected_nodes.intersection(groups | self.design["agents"]) if not parent else set()
        if selected.intersection(groups):
            parents = self.selection_parents()
            branches = [list(dict.fromkeys(ancestor for direct in parents.get(node, [])
                                           for ancestor in group_lineage(groups, direct))) for node in sorted(selected)]
            parent = next((candidate for candidate in branches[0] if all(candidate in branch for branch in branches)), "")
        elif selected:
            parents = self.selection_parents()
            common = set.intersection(*(set(parents.get(node, [])) for node in selected))
            peer_parents = {groups[group]["parent"] for group in common}
            if len(peer_parents) == 1:
                parent = peer_parents.pop()
        taken = self.design["agents"] | self.design["channels"] | groups
        number = 1
        while f"group-{number}" in taken:
            number += 1
        key = f"group-{number}"
        x, y = self.free_position()
        self.record_undo()
        groups[key] = {"name": name.strip(), "parent": parent, "x": x, "y": y, "agents": []}
        for child in selected.intersection(groups):
            groups[child]["parent"] = key
        self.set_group_members(key, selected)
        self.cancel_link()
        self.dirty = True
        self.select(("group", key))
        self.reveal_node(key)
        self.status.set(f"Created {name.strip()}. Drag its header to move the whole group.")

    def set_group_members(self, key, members):
        group = self.design["groups"][key]
        group["agents"] = [agent for agent in self.design["agents"] if agent in members]
        if "membership_only" in group:
            group["membership_only"] = [agent for agent in group["membership_only"] if agent in members]

    def edit_group_members(self, key):
        self.flush()
        groups = self.design["groups"]
        agents = self.design["agents"]
        dialog, panel = self.dialog(tr("Group members"), "440x400")
        ttk.Label(panel, text=tr("Select direct members. Agents can belong to multiple groups."),
                  wraplength=390, foreground=MUTED).pack(anchor="w", pady=(0, 10))
        membership_only = groups[key].get("membership_only", [])
        grant_access = tk.BooleanVar(dialog, value=False)
        if membership_only:
            ttk.Checkbutton(panel, text=tr("Grant folder access to selected membership-only agents"),
                            variable=grant_access).pack(anchor="w", pady=(0, 8))
        frame = ttk.Frame(panel)
        frame.pack(fill="both", expand=True)
        box = self.scrolling_list(frame, 35, 10)
        box.configure(selectmode="extended")
        keys = list(agents)
        for index, agent in enumerate(keys):
            location = ", ".join(group["name"] for group in groups.values() if agent in group["agents"]) or tr("Ungrouped")
            if agent in membership_only:
                location += " · Membership only"
            box.insert("end", f"{agents[agent]['name']}  ·  {location}")
            if agent in groups[key]["agents"]:
                box.selection_set(index)

        def finish():
            self.record_undo()
            self.set_group_members(key, {keys[index] for index in box.curselection()})
            if grant_access.get():
                groups[key].pop("membership_only", None)
            self.dirty = True
            dialog.destroy()
            self.refresh()

        ttk.Button(panel, text=tr("Apply membership"), style="Accent.TButton", command=finish).pack(side="right", pady=(10, 0))

    def group_bounds(self):
        groups = self.design["groups"]
        children = {key: [] for key in groups}
        order = []
        for key, group in groups.items():
            if group["parent"]:
                children[group["parent"]].append(key)
            else:
                order.append(key)
        for key in order:
            order.extend(children[key])
        bounds = {}
        for key in reversed(order):
            group = groups[key]
            boxes = [bounds[child] for child in children[key]]
            for agent in group["agents"]:
                node = self.design["agents"][agent]
                x, y = node["x"], node["y"]
                boxes.append((x - NODE_W / 2, y - NODE_H / 2, x + NODE_W / 2, y + NODE_H / 2))
            if boxes:
                left = max(3, min(box[0] for box in boxes) - 12)
                top = max(3, min(box[1] for box in boxes) - 33)
                bounds[key] = (left, top, max(left + NODE_W, max(box[2] for box in boxes) + 12),
                               max(box[3] for box in boxes) + 12)
            else:
                x, y = group["x"], group["y"]
                bounds[key] = (max(3, x - NODE_W / 2), max(3, y - 36), x + NODE_W / 2, y + 36)
        return [(key, bounds[key]) for key in order]

    @staticmethod
    def editing_text(event):
        return event.widget.winfo_class() in ("Text", "Entry", "TEntry", "TCombobox", "Spinbox", "TSpinbox")

    def copy_shortcut(self, event):
        if not self.editing_text(event):
            self.copy_node()
            return "break"

    def paste_shortcut(self, event):
        if not self.editing_text(event):
            self.paste_node()
            return "break"

    def duplicate_shortcut(self, event):
        if not self.editing_text(event):
            self.duplicate_node()
            return "break"

    def group_shortcut(self, event):
        if not self.editing_text(event) and self.selected_nodes.intersection(self.design["agents"] | self.design["groups"]):
            self.add_group()
            return "break"

    def delete_shortcut(self, event):
        if not self.editing_text(event) and self.selection and self.selection[0] != "link":
            self.remove_selected(all_selected=True)
            return "break"

    def ask_group_copy_name(self, original_name):
        name = simpledialog.askstring(
            tr("Copy group"), tr("Name for the new group"), initialvalue=f"{original_name} (copy)", parent=self.root,
        )
        return name.strip() if name else ""

    def copy_node(self):
        root_group = self.selection[1] if self.selection and self.selection[0] == "group" else None
        groups = self.design["groups"]
        agents = self.design["agents"]
        if len(self.selected_nodes) > 1 and not self.selected_nodes.isdisjoint(groups):
            self.status.set(tr("Select one group or select individual agents to copy."))
            return False
        group_keys = descendants(groups, root_group) if root_group else []
        members = set(group_agents(groups, root_group)) if root_group else self.selected_nodes
        keys = [key for key in agents if key in members]
        if not keys and not root_group:
            self.status.set(tr("Select an agent or group to copy."))
            return False
        self.flush()
        group_name = self.ask_group_copy_name(groups[root_group]["name"]) if root_group else ""
        if root_group and not group_name:
            return False
        links = [
            link for link in self.design["connections"]
            if link["source"] in agents and link["target"] in agents and (link["source"] in keys or link["target"] in keys)
        ]
        copied_agents = {key: agents[key] for key in keys}
        copied_groups = {key: groups[key] for key in group_keys}
        self.node_clipboard = self.design, root_group, deepcopy(copied_agents), deepcopy(copied_groups), deepcopy(links), group_name
        description = f"{group_name} and its contents" if root_group else f"{len(keys)} agent node(s)"
        self.status.set(f"Copied {description}. Press {self.shortcut_label}V to paste.")
        return True

    def paste_node(self):
        if self.node_clipboard is None:
            self.status.set(tr("Copy an agent or group before pasting."))
            return
        self.flush()
        agents = self.design["agents"]
        groups = self.design["groups"]
        original_design, root_group, copied_agents, copied_groups, links, group_name = self.node_clipboard
        if root_group and not group_name:
            group_name = self.ask_group_copy_name(copied_groups[root_group]["name"])
            if not group_name:
                return
        clipboard = copied_agents | copied_groups
        left = min(node["x"] for node in clipboard.values())
        top = min(node["y"] for node in clipboard.values())
        if len(clipboard) == 1:
            x, y = self.free_position()
        elif root_group:
            x, y = left, self.graph_h + 40 + 33 * len(copied_groups)
        else:
            x = left
            y = max((node["y"] for node in agents.values()), default=120) + NODE_H + 35
        dx, dy = x - left, y - top
        if any(node["x"] + dx > 100_000 or node["y"] + dy > 100_000 for node in clipboard.values()):
            self.status.set(tr("The copy would exceed the canvas bounds."))
            return
        existing_groups = set(groups)
        taken = set(agents) | existing_groups | set(self.design["channels"])
        copies = {}
        self.record_undo()
        for key, original in clipboard.items():
            number = 1
            while True:
                suffix = "-copy" if number == 1 else f"-copy-{number}"
                new_key = key[:48 - len(suffix)].rstrip("-") + suffix
                if new_key not in taken:
                    break
                number += 1
            taken.add(new_key)
            node = deepcopy(original)
            is_group = key in copied_groups
            if not is_group:
                node.pop("resource_access", None)
                if root_group:
                    node["name"] = f"{group_name} - {node['name']}"
                else:
                    node["name"] += " (copy)" if number == 1 else f" (copy {number})"
            elif key == root_group:
                node["name"] = group_name
            node["x"], node["y"] = original["x"] + dx, original["y"] + dy
            (groups if is_group else agents)[new_key] = node
            copies[key] = new_key
        if root_group:
            for key in copied_groups:
                group = groups[copies[key]]
                parent = group["parent"]
                keep_parent = original_design is self.design and parent in existing_groups
                group["parent"] = copies.get(parent, parent if keep_parent else "")
                group["agents"] = [copies[agent] for agent in group["agents"]]
                if "membership_only" in group:
                    group["membership_only"] = [copies[agent] for agent in group["membership_only"]]
        copied_links = 0
        allow_external = original_design is self.design and self.settings["copyExternalLinks"]
        for link in links:
            if not allow_external and not all(link[end] in copies for end in ("source", "target")):
                continue
            source = copies.get(link["source"], link["source"])
            target = copies.get(link["target"], link["target"])
            if source in agents and target in agents:
                self.design["connections"].append(dict(link, source=source, target=target))
                copied_links += 1
        self.cancel_link()
        self.dirty = True
        self.agent_filter.set("")
        if root_group:
            self.node_clipboard = original_design, root_group, copied_agents, copied_groups, links, ""
            new_group = copies[root_group]
            self.select_group(new_group)
            count = len(group_agents(groups, new_group))
            self.status.set(f"Created {groups[new_group]['name']} with {count} agents and {copied_links} delegation links.")
            return
        first = next(iter(copies.values()))
        self.select(("agent", first), set(copies.values()))
        self.reveal_node(first)
        self.status.set(f"Created {len(copies)} agent node(s) and {copied_links} delegation link(s).")

    def duplicate_node(self):
        if self.copy_node():
            self.paste_node()

    def start_link(self):
        if self.connecting:
            self.cancel_link()
            return
        self.connecting = True
        self.source = self.selection[1] if self.selection and self.selection[0] in ("agent", "channel") else None
        self.link_button.configure(text=tr("Cancel link"))
        self.connection_hint()

    def connection_hint(self):
        if self.source is None:
            self.status.set(tr("Select the sending channel or agent."))
        elif self.source in self.design["channels"]:
            self.status.set(tr("Select the receiving agent."))
        else:
            self.status.set(tr("Select an agent to delegate to, or a channel to send a message to."))

    def cancel_link(self):
        self.connecting, self.source = False, None
        self.link_button.configure(text=tr("+ Connect"))
        self.status.set(tr("Select a node or a link to edit its settings."))

    def pick_agent(self, key):
        self.pick_node("agent", key)

    def pick_node(self, kind, key):
        if not self.connecting:
            self.select((kind, key))
            return
        if self.source is None:
            self.source = key
            self.select((kind, key))
            self.connection_hint()
        elif key != self.source:
            self.add_connection(self.source, key)

    def add_connection(self, source, target, inspect=True):
        channels = self.design["channels"]
        if target in channels and (source in channels or target == "webchat"):
            self.status.set(tr("Choose an agent as the receiver.") if source in channels
                            else tr("WebChat uses replies within Gateway sessions. Choose an outbound messaging channel."))
            return
        links = self.design["connections"]
        index = next((i for i, link in enumerate(links) if (link["source"], link["target"]) == (source, target)), None)
        if index is None:
            if source in self.design["channels"] and any(link["source"] == source for link in links):
                self.status.set(tr("Remove the current channel route before adding a new one."))
                return
            self.flush()
            self.record_undo()
            links.append({"source": source, "target": target, "input": "", "output": ""})
            index = len(links) - 1
            self.dirty = True
        self.cancel_link()
        if inspect:
            self.select(("link", index))
        else:
            self.refresh()
        self.status.set(f"{source} → {target} is connected.")

    def draw(self):
        c = self.canvas
        highlighted = self.expanded_selection()
        theme = THEMES[self.settings["canvasTheme"]]
        route = self.settings["routeColor"] or theme["route"]
        delegation = self.settings["delegationColor"] or theme["delegation"]
        self.route_swatch.configure(bg=route)
        self.delegation_swatch.configure(bg=delegation)
        c.configure(background=theme["background"])
        c.delete("all")
        width, height = c.winfo_width(), c.winfo_height()
        if width < 2 or height < 2:
            width, height = 630, 470
        nodes = self.design["agents"] | self.design["channels"]
        group_boxes = self.group_bounds()
        self.workflow_count.set(f"{len(nodes)} nodes  ·  {len(group_boxes)} groups  ·  {len(self.design['connections'])} links")
        self.graph_w = max(GRAPH_W, max((item["x"] + NODE_W / 2 + 28 for item in nodes.values()), default=0),
                           max((box[2] + 28 for _, box in group_boxes), default=0))
        self.graph_h = max(GRAPH_H, max((item["y"] + NODE_H / 2 + 28 for item in nodes.values()), default=0),
                           max((box[3] + 28 for _, box in group_boxes), default=0))
        if self.fit_on_resize:
            self.zoom = min(1, width / self.graph_w, height / self.graph_h)
        self.scale = self.zoom
        self.zoom_label.set(f"{self.scale:.0%}")
        area_w, area_h = max(width, self.graph_w * self.scale), max(height, self.graph_h * self.scale)
        c.configure(scrollregion=(0, 0, area_w, area_h))
        if self.settings["showGrid"]:
            step = int(self.settings["gridSpacing"])
            for x in range(0, int(min(area_w, 1800)), step):
                for y in range(0, int(min(area_h, 1200)), step):
                    c.create_oval(x, y, x + 2, y + 2, fill=theme["grid"], outline="")
        for key, box in group_boxes:
            left, top, right, bottom = (value * self.scale for value in box)
            selected = key in self.selected_nodes
            self.rounded_box(c, left, top, right, bottom, 20 * self.scale, fill=theme["group"],
                             outline=theme["selected_outline"] if selected else theme["group_border"], width=2 if selected else 1)
            header = min(right, left + 168 * self.scale)
            tags = (f"group:{key}",)
            self.rounded_box(c, left + 3 * self.scale, top + 2 * self.scale, header, top + 26 * self.scale,
                             12 * self.scale, fill=theme["group_header"], outline="", tags=tags)
            c.create_text(left + 14 * self.scale, top + 14 * self.scale, anchor="w", fill=theme["group_text"],
                          text=self.ellipsize(self.design["groups"][key]["name"], 20),
                          font=(self.ui_font, max(6, round(10 * self.scale)), "bold"), tags=tags)
        agents = self.design["agents"]
        if not agents:
            c.create_text(width / 2, height / 2, text=tr("Add an agent to start your workflow"), fill=theme["muted"],
                          font=(self.ui_font, 13))
        source = "coordinator" if "coordinator" in agents else next(iter(agents), None)
        if self.selection:
            kind, key = self.selection
            if kind in ("agent", "channel"):
                source = key
            elif kind == "link":
                source = self.design["connections"][key]["source"]
        connections = self.design["connections"]
        pairs = {(link["source"], link["target"]) for link in connections}
        for index, link in enumerate(connections):
            outbound = link["target"] in self.design["channels"]
            channel = outbound or link["source"] in self.design["channels"]
            if not channel and link["source"] != source and not self.show_all_links.get() and link["source"] not in highlighted:
                continue
            a, b = (nodes[link[key]] for key in ("source", "target"))
            dx, dy = b["x"] - a["x"], b["y"] - a["y"]
            divisor = max(abs(dx) / (NODE_W / 2), abs(dy) / (NODE_H / 2), 1)
            xy = (a["x"] + dx / divisor, a["y"] + dy / divisor,
                  b["x"] - dx / divisor, b["y"] - dy / divisor)
            if (link["target"], link["source"]) in pairs:
                span = max(abs(dx), abs(dy), 1)
                ox, oy = -dy * 7 / span, dx * 7 / span
                xy = (xy[0] + ox, xy[1] + oy, xy[2] + ox, xy[3] + oy)
            points = tuple(p * self.scale for p in xy)
            c.create_line(*points, fill=theme["background"], width=9, tags=(f"link:{index}",))
            selected = self.selection == ("link", index)
            c.create_line(*points, fill=theme["selection"] if selected else route if channel else delegation,
                          width=3 if selected else 1.5, arrow="last", dash=(5, 4) if outbound else (),
                          tags=(f"link:{index}",))
        for key, agent in nodes.items():
            x, y = agent["x"] * self.scale, agent["y"] * self.scale
            w, h = NODE_W * self.scale / 2, NODE_H * self.scale / 2
            kind = "channel" if key in self.design["channels"] else "agent"
            selected = key in highlighted
            tags = (f"{kind}:{key}",)
            left, top, right, bottom = x - w, y - h, x + w, y + h
            self.rounded_box(
                c, left, top, right, bottom, 22 * self.scale,
                fill=theme["selected_node"] if selected else theme["node"],
                outline=theme["selected_outline"] if selected else route if kind == "channel" else theme["outline"],
                width=2 if selected else 1, tags=tags,
            )
            if self.scale >= .38:
                size = max(7, round(10 * self.scale))
                inset = 12 * self.scale
                badge = route if kind == "channel" else delegation
                c.create_oval(left + inset, y - 7 * self.scale, left + 26 * self.scale, y + 7 * self.scale,
                              fill=badge, outline="", tags=tags)
                c.create_text(left + 35 * self.scale, y - 9 * self.scale, anchor="w",
                              text=self.ellipsize(agent["name"], 22), fill=theme["text"],
                              font=(self.ui_font, size, "bold"), tags=tags)
                caption = tr("USER CHANNEL") if kind == "channel" else key
                if kind == "agent" and self.settings["showModelNames"]:
                    caption = agent["model"].split("/")[-1] or key
                c.create_text(left + 35 * self.scale, y + 11 * self.scale, anchor="w",
                              text=self.ellipsize(caption, 25), fill=theme["muted"],
                              font=(self.ui_font, max(6, size - 1)), tags=tags)
        if self.marquee:
            x0, y0, x1, y1, _ = self.marquee
            c.create_rectangle(x0, y0, x1, y1, outline=theme["selected_outline"], dash=(4, 3), width=2)

    @staticmethod
    def rounded_box(canvas, left, top, right, bottom, radius, **style):
        radius = min(radius, (right - left) / 2, (bottom - top) / 2)
        return canvas.create_polygon(
            left + radius, top, right - radius, top, right, top, right, top + radius,
            right, bottom - radius, right, bottom, right - radius, bottom, left + radius, bottom,
            left, bottom, left, bottom - radius, left, top + radius, left, top,
            smooth=True, splinesteps=16, **style,
        )

    @staticmethod
    def ellipsize(text, limit):
        return text if len(text) <= limit else text[:limit - 1] + "…"

    def resize_graph(self, _event):
        self.draw()

    def fit_graph(self):
        self.reset_canvas_view("Fit to window")

    def reset_canvas_view(self, zoom):
        level = ZOOM_LEVELS[zoom]
        self.fit_on_resize = level is None
        self.zoom = level or 1.0
        self.draw()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def change_zoom(self, factor, x=None, y=None):
        c = self.canvas
        x = c.winfo_width() / 2 if x is None else x
        y = c.winfo_height() / 2 if y is None else y
        origin_x, origin_y = c.canvasx(x) / self.scale, c.canvasy(y) / self.scale
        self.fit_on_resize = False
        self.zoom = max(.12, min(2.5, self.zoom * factor))
        self.draw()
        c.xview_moveto((origin_x * self.scale - x) / max(c.winfo_width(), self.graph_w * self.scale))
        c.yview_moveto((origin_y * self.scale - y) / max(c.winfo_height(), self.graph_h * self.scale))

    @staticmethod
    def wheel_delta(event):
        return {4: 120, 5: -120}.get(event.num, event.delta)

    def zoom_wheel(self, event):
        delta = self.wheel_delta(event)
        if delta:
            self.change_zoom(1.15 if delta > 0 else 1 / 1.15, event.x, event.y)
        return "break"

    def wheel_units(self, delta):
        return -delta if self.is_aqua else -delta // 120

    def scroll_graph(self, event):
        if self.settings["mouseWheel"] == "Zoom":
            return self.zoom_wheel(event)
        self.canvas.yview_scroll(self.wheel_units(self.wheel_delta(event)), "units")
        return "break"

    def reveal_node(self, key):
        node = (self.design["agents"] | self.design["channels"] | self.design["groups"]).get(key)
        if not node:
            return
        c = self.canvas
        x, y = node["x"], node["y"]
        if key in self.design["groups"]:
            left, top, _, _ = dict(self.group_bounds())[key]
            x, y = left + 72, top + 12
        x, y = x * self.scale, y * self.scale
        left, top = c.canvasx(0), c.canvasy(0)
        width, height = c.winfo_width(), c.winfo_height()
        if not left <= x <= left + width:
            c.xview_moveto((x - width / 2) / max(width, self.graph_w * self.scale))
        if not top <= y <= top + height:
            c.yview_moveto((y - height / 2) / max(height, self.graph_h * self.scale))

    def canvas_item_tags(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            yield from self.canvas.gettags(item)

    def node_menu(self, event):
        self.canvas.focus_set()
        for tag in self.canvas_item_tags(event):
            if tag.startswith("group:"):
                self.select_group(tag.split(":", 1)[1])
                break
            if tag.startswith("agent:"):
                key = tag.split(":", 1)[1]
                if key not in self.selected_nodes or (self.selection and self.selection[0] == "group"):
                    self.select(("agent", key))
                break
        menu = tk.Menu(self.canvas, tearoff=False, bg=BAR, fg=INK, activebackground=SELECTED, activeforeground=INK)
        is_group = self.selection and self.selection[0] == "group"
        selected = is_group or bool(self.selected_nodes.intersection(self.design["agents"]))
        label = "group" if is_group else "agent"
        menu.add_command(label=f"Copy {label}", accelerator=f"{self.shortcut_label}C", command=self.copy_node,
                         state="normal" if selected else "disabled")
        menu.add_command(label=tr("Paste"), accelerator=f"{self.shortcut_label}V", command=self.paste_node,
                         state="normal" if self.node_clipboard else "disabled")
        menu.add_command(label=f"Duplicate {label}", accelerator=f"{self.shortcut_label}D", command=self.duplicate_node,
                         state="normal" if selected else "disabled")
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def canvas_click(self, event):
        self.canvas.focus_set()
        shift = bool(event.state & 0x1)
        for tag in self.canvas_item_tags(event):
            if tag.startswith(("agent:", "channel:", "group:")):
                kind, key = tag.split(":", 1)
                if self.connecting:
                    if kind != "group":
                        self.pick_node(kind, key)
                elif shift:
                    group = self.selected_nodes ^ {key}
                    primary = key if key in group else next(iter(sorted(group)), None)
                    self.select(self.node_selection(primary), group)
                else:
                    group = self.selected_nodes if key in self.selected_nodes else {key}
                    self.select((kind, key), group)
                    self.start_drag(event, self.expanded_selection())
                return
            if tag.startswith("link:") and not self.connecting and not shift:
                self.select(("link", int(tag.split(":", 1)[1])))
                return
        if not self.connecting:
            group = self.selected_nodes.copy() if shift else set()
            x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
            self.marquee = (x, y, x, y, group)
            if not shift:
                self.select(None)

    def canvas_rename(self, event):
        if not self.settings["doubleClickRename"]:
            self.canvas_click(event)
            return
        tag = next((tag for tag in self.canvas_item_tags(event)
                    if tag.startswith(("agent:", "channel:", "group:", "link:"))), "")
        kind, _, key = tag.partition(":")
        if self.connecting or event.state & 0x1 or kind not in ("agent", "channel", "group") or self.selection != (kind, key):
            self.canvas_click(event)
            return
        self.flush()
        record = self.design[{"agent": "agents", "channel": "channels", "group": "groups"}[kind]][key]
        name = simpledialog.askstring(
            tr("Rename"), f"New name for {record['name']}", initialvalue=record["name"], parent=self.root,
        )
        if name and name.strip() and name.strip() != record["name"]:
            self.record_undo()
            record["name"] = name.strip()
            self.dirty = True
            self.refresh()
            self.status.set(f"Renamed {kind} to {record['name']}.")
        return "break"

    def node_selection(self, key):
        if key is None:
            return None
        if key in self.design["groups"]:
            return ("group", key)
        return ("channel" if key in self.design["channels"] else "agent", key)

    def start_drag(self, event, keys):
        nodes = self.design["agents"] | self.design["channels"] | self.design["groups"]
        positions = {key: (nodes[key]["x"], nodes[key]["y"]) for key in keys}
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        self.drag = positions, x / self.scale, y / self.scale, False

    def canvas_drag(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if self.marquee:
            x0, y0, _, _, group = self.marquee
            self.marquee = (x0, y0, x, y, group)
            self.draw()
        if self.drag:
            positions, start_x, start_y, recorded = self.drag
            dx = max(x / self.scale - start_x, NODE_W / 2 - min(x0 for x0, _ in positions.values()))
            dy = max(y / self.scale - start_y, NODE_H / 2 - min(y0 for _, y0 in positions.values()))
            dx = min(dx, self.graph_w - NODE_W / 2 - max(x0 for x0, _ in positions.values()))
            dy = min(dy, self.graph_h - NODE_H / 2 - max(y0 for _, y0 in positions.values()))
            if not recorded:
                if not (dx or dy):
                    return
                self.record_undo()
                self.drag = positions, start_x, start_y, True
                self.fit_on_resize = False
            nodes = self.design["agents"] | self.design["channels"] | self.design["groups"]
            for key, (x0, y0) in positions.items():
                nodes[key]["x"], nodes[key]["y"] = x0 + dx, y0 + dy
            self.dirty = True
            self.draw()

    def end_drag(self, _):
        self.drag = None
        if self.marquee:
            x0, y0, x1, y1, group = self.marquee
            self.marquee = None
            if abs(x0 - x1) >= 4 and abs(y0 - y1) >= 4:
                left, right = sorted((x0 / self.scale, x1 / self.scale))
                top, bottom = sorted((y0 / self.scale, y1 / self.scale))
                nodes = self.design["agents"] | self.design["channels"]
                group |= {
                    key for key, node in nodes.items()
                    if left <= node["x"] <= right and top <= node["y"] <= bottom
                }
                group |= {
                    key for key, (x, y, x_end, y_end) in self.group_bounds()
                    if left <= x <= x_end <= right and top <= y <= y_end <= bottom
                }
                group = self.selection_roots(group)
                primary = min(group, default=None)
                self.select(self.node_selection(primary), group)
                if group:
                    self.status.set(f"{len(group)} items selected. Drag a selected item to move them.")
            self.draw()

    def show_editor(self):
        keep_tab = None
        if self.inspector_tabs and self.inspector_selection == self.selection:
            keep_tab = self.inspector_tabs.index("current")
        for child in self.editor.winfo_children():
            child.destroy()
        self.inspector_tabs = None
        self.inspector_selection = self.selection
        self.fields.clear()
        self.active_model_picker = None
        if not self.selection:
            ttk.Label(self.editor, text=tr("Select an agent, group, channel, or link to edit its settings."),
                      foreground=MUTED, wraplength=280).pack(anchor="w", pady=10)
            return
        kind, key = self.selection
        actions = ttk.Frame(self.editor)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(actions, text=tr("Apply"), command=self.apply_fields).pack(side="left")
        ttk.Button(actions, text=tr("Delete"), command=self.remove_selected).pack(side="right")
        if kind == "agent":
            agent = self.design["agents"][key]
            self.inspector_heading(agent["name"], f"AGENT  /  {key}")
            tabs = ttk.Notebook(self.editor)
            self.inspector_tabs = tabs
            tabs.pack(fill="both", expand=True, pady=7)
            role = ttk.Frame(tabs, padding=8)
            model = ttk.Frame(tabs, padding=8)
            skills = ttk.Frame(tabs, padding=8)
            links = ttk.Frame(tabs, padding=8)
            access = ttk.Frame(tabs, padding=8)
            tabs.add(role, text=tr("Role"))
            tabs.add(model, text=tr("Model"))
            tabs.add(skills, text=tr("Skills"))
            tabs.add(links, text=tr("Connections"))
            tabs.add(access, text=tr("Access"))
            self.field(role, agent, "name", tr("Display name"))
            self.model_picker(model, agent["model"])
            self.thinking_picker(model, agent.get("thinking", ""))
            self.field(role, agent, "role", "AGENTS.md", lines=5)
            self.field(role, agent, "input", tr("Expected input"), lines=2)
            self.field(role, agent, "output", tr("Expected output"), lines=2)
            self.skill_panel(skills, key)
            self.connection_panel(links, key)
            self.access_panel(access, key)
            if keep_tab is not None:
                tabs.select(keep_tab)
        elif kind == "channel":
            channel = self.design["channels"][key]
            self.inspector_heading(channel["name"], f"USER CHANNEL  /  {key}")
            tabs = ttk.Notebook(self.editor)
            self.inspector_tabs = tabs
            tabs.pack(fill="both", expand=True, pady=7)
            settings = ttk.Frame(tabs, padding=8)
            links = ttk.Frame(tabs, padding=8)
            tabs.add(settings, text=tr("Channel"))
            tabs.add(links, text=tr("Connections"))
            self.field(settings, channel, "name", tr("Display name"))
            if key != "webchat":
                self.field(settings, channel, "account", tr("OpenClaw account ID (optional)"))
            detail = (tr("WebChat opens the receiving agent's session through the Gateway.") if key == "webchat"
                      else tr("Set channel credentials during deployment."))
            ttk.Label(settings, text=detail,
                      foreground=MUTED, wraplength=275).pack(anchor="w", pady=12)
            docs = self.channel_catalog.get(key, (key, CHANNEL_DOCS))[1]
            ttk.Button(settings, text=tr("Open setup documentation"), command=lambda: webbrowser.open(docs)).pack(anchor="w")
            self.connection_panel(links, key)
            if keep_tab is not None:
                tabs.select(keep_tab)
        elif kind == "group":
            self.show_group(key)
            if keep_tab is not None:
                self.inspector_tabs.select(keep_tab)
        else:
            link = self.design["connections"][key]
            nodes = self.design["agents"] | self.design["channels"]
            heading = nodes[link["source"]]["name"] + " → " + nodes[link["target"]]["name"]
            if link["target"] in self.design["channels"]:
                self.inspector_heading(heading, tr("OUTBOUND CHANNEL MESSAGE"))
                self.field(self.editor, link, "recipient", tr("Recipient or chat ID"))
                ttk.Label(self.editor, text=tr("Enter a destination for proactive delivery. Replies follow the channel's inbound route."),
                          foreground=MUTED, wraplength=245).pack(anchor="w", pady=(4, 3))
                self.field(self.editor, link, "input", tr("Message or question to send"), lines=5)
                self.field(self.editor, link, "output", tr("Expected response"), lines=3)
            else:
                self.inspector_heading(heading, tr("CHANNEL ROUTE") if link["source"] in self.design["channels"] else tr("DELEGATION PERMISSION"))
                self.field(self.editor, link, "input", tr("Information to send"), lines=6)
                self.field(self.editor, link, "output", tr("Information to return"), lines=6)

    def inspector_heading(self, title, category):
        ttk.Label(self.editor, text=category, foreground=MUTED, font=(self.ui_font, 8, "bold")).pack(anchor="w")
        ttk.Label(self.editor, text=title, wraplength=280, font=(self.ui_font, 16, "bold")).pack(anchor="w", pady=(2, 5))

    def show_group(self, key):
        groups = self.design["groups"]
        group = groups[key]
        nested = descendants(groups, key)
        members = group_agents(groups, key)
        self.inspector_heading(group["name"], f"GROUP  /  {len(members)} AGENTS  /  {len(nested) - 1} SUBGROUPS")
        tabs = ttk.Notebook(self.editor)
        self.inspector_tabs = tabs
        tabs.pack(fill="both", expand=True, pady=7)
        structure = ttk.Frame(tabs, padding=8)
        model = ttk.Frame(tabs, padding=8)
        resources = ttk.Frame(tabs, padding=8)
        skills = ttk.Frame(tabs, padding=8)
        tabs.add(structure, text=tr("Structure"))
        tabs.add(model, text=tr("Bulk model"))
        tabs.add(resources, text=tr("Resources"))
        tabs.add(skills, text=tr("Bulk skills"))
        self.resources_panel(resources, key)
        self.bulk_skill_panel(skills, key, members)
        self.field(structure, group, "name", tr("Group name"))
        self.field(structure, group, "description", tr("Group description"), lines=3)
        ttk.Label(structure, text=tr("Parent group")).pack(anchor="w", pady=(8, 2))
        parents = [""] + [other for other in groups if other not in nested]
        labels = [tr("Top level")] + [f"{groups[other]['name']}  /  {other}" for other in parents[1:]]
        picker = ttk.Combobox(structure, state="readonly", values=labels, width=24)
        picker.current(parents.index(group["parent"]))
        picker.pack(fill="x")

        def move_group(_event):
            target = parents[picker.current()]
            if target == group["parent"]:
                return
            self.flush()
            self.record_undo()
            if target:
                group["parent"] = target
            else:
                promote_group(groups, key)
            self.dirty = True
            self.refresh()
            if not target:
                self.status.set(f"Moved {group['name']} to top level and kept its shared memberships.")

        picker.bind("<<ComboboxSelected>>", move_group)
        inherit = tk.BooleanVar(structure, value=group.get("inherit_access", True))

        def change_inheritance():
            self.flush()
            self.record_undo()
            group["inherit_access"] = inherit.get()
            self.dirty = True
            self.refresh()

        ttk.Checkbutton(structure, text=tr("Inherit parent folder access"), variable=inherit,
                        command=change_inheritance).pack(anchor="w", pady=(6, 0))
        ttk.Button(structure, text=tr("Edit direct members"), command=lambda: self.edit_group_members(key)).pack(fill="x", pady=(10, 4))
        ttk.Button(structure, text="+ Add subgroup", command=lambda: self.add_group(key)).pack(fill="x", pady=(0, 6))
        children = [child for child in nested[1:] if groups[child]["parent"] == key]
        if children:
            ttk.Label(structure, text=tr("Direct subgroups"), foreground=MUTED).pack(anchor="w")
            frame = ttk.Frame(structure)
            frame.pack(fill="both", expand=True, pady=(3, 0))
            box = self.scrolling_list(frame, 24, 3)
            for child in children:
                box.insert("end", groups[child]["name"])

            def open_group(_event):
                if box.curselection():
                    self.select_group(children[box.curselection()[0]])

            box.bind("<Double-Button-1>", open_group)
            box.bind("<Return>", open_group)
        ttk.Label(model, text=f"Apply the same model to {len(members)} agents, including subgroups.",
                  foreground=MUTED, wraplength=260).pack(anchor="w")
        model_id = self.model_picker(model, "", bind_field=False)

        def apply_model():
            value = model_id.get().strip()
            if not value:
                self.status.set(tr("Choose a model before applying it to a group."))
                return
            self.flush()
            self.record_undo()
            for agent in members:
                self.design["agents"][agent]["model"] = value
            self.dirty = True
            self.draw()
            self.status.set(f"Set {value} on {len(members)} agents.")

        ttk.Button(model, text=tr("Apply model to group"), command=apply_model, style="Accent.TButton",
                   state="normal" if members else "disabled").pack(fill="x", pady=(10, 0))

    def select_group(self, key):
        self.select(("group", key))
        self.reveal_node(key)

    def bulk_skill_panel(self, parent, group, members):
        ttk.Label(parent, text=f"Add a skill to {len(members)} agents, including subgroups. Existing skills with the same ID are kept.",
                  wraplength=245, foreground=MUTED).pack(anchor="w", pady=(0, 10))
        agents = self.design["agents"]
        assigned_to_all = set.intersection(*(set(agents[agent]["skills"]) for agent in members)) if members else set()
        bundled = {key: path for key, path in bundled_skills().items() if key not in assigned_to_all} if members else {}
        existing = {
            f"{agent_id}/{name}": f"{name} · {record['name']}"
            for agent_id, record in agents.items()
            for name in record["skills"]
            if name not in assigned_to_all
        } if members else {}

        def add_bundled(name):
            try:
                content = bundled[name].read_text(encoding="utf-8-sig")
            except (OSError, ValueError) as error:
                messagebox.showerror(tr("Could not open skill"), str(error), parent=self.root)
                return
            self.add_group_skill(group, name, content, bundled=True)

        def copy_skill(selection):
            agent_id, name = selection.split("/", 1)
            source = agents[agent_id]
            self.add_group_skill(group, name, source["skills"][name],
                                 bundled=name in source.get("bundled_skills", []),
                                 github=source.get("github_skills", {}).get(name))

        ttk.Button(parent, text=tr("Add bundled skill"), style="Accent.TButton",
                   state="normal" if bundled else "disabled", command=lambda: self.choose_item(
                       tr("Add bundled skill to group"), tr("Choose an OpenClaw skill for the group and its subgroups."),
                       {name: name for name in bundled}, tr("Add to group"), add_bundled)).pack(fill="x", pady=(0, 6))
        ttk.Button(parent, text=tr("Copy skill from agent"), state="normal" if existing else "disabled",
                   command=lambda: self.choose_item(
                       tr("Copy an existing skill"), tr("Choose an agent's skill to copy to the group."),
                       existing, tr("Add to group"), copy_skill)).pack(fill="x", pady=(0, 6))
        ttk.Button(parent, text=tr("Browse GitHub"), state="normal" if members else "disabled",
                   command=lambda: self.github_browser(group, for_group=True)).pack(fill="x")

    def add_group_skill(self, group, name, content, bundled=False, github=None):
        self.flush()
        members = group_agents(self.design["groups"], group)
        added = 0
        for key in members:
            agent = self.design["agents"][key]
            if name in agent["skills"]:
                continue
            if added == 0:
                self.record_undo()
            agent["skills"][name] = content
            if bundled:
                agent.setdefault("bundled_skills", []).append(name)
            if github:
                agent.setdefault("github_skills", {})[name] = deepcopy(github)
            added += 1
        if added:
            self.dirty = True
            self.refresh()
        self.status.set(f"{name}: added to {added} agents. Kept {len(members) - added} existing copies.")

    def resources_panel(self, parent, group):
        resources = self.design["resources"]
        groups = self.design["groups"]
        lineage = group_lineage(groups, group, respect_access_boundaries=True)
        visible = [key for key, resource in resources.items()
                   if resource["owner"] in lineage or any(reader in lineage for reader in resource["readers"])]
        ttk.Button(parent, text="+ Add folder", style="Accent.TButton",
                   command=lambda: self.edit_resource(group)).pack(fill="x", pady=(0, 8))
        ttk.Label(parent, text=tr("Set member defaults per folder. Publish results to give another group read-only access."),
                  wraplength=245, foreground=MUTED).pack(anchor="w", pady=(0, 8))
        if not visible:
            ttk.Label(parent, text=tr("No folders available to this group."), foreground=MUTED).pack(anchor="w")
            return
        actions = ttk.Frame(parent)
        actions.pack(side="bottom", fill="x", pady=(8, 0))
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        box = self.scrolling_list(frame, 23, 7)
        for key in visible:
            resource = resources[key]
            mode = resource["default_access"] if resource["owner"] in lineage else "read"
            box.insert("end", f"{resource['name']}  ·  {ACCESS_MODES[mode]}")

        def selected_owned():
            if box.curselection():
                key = visible[box.curselection()[0]]
                if resources[key]["owner"] == group:
                    return key

        def edit(_event=None):
            key = selected_owned()
            if key:
                self.edit_resource(group, key)

        def remove():
            key = selected_owned()
            if key:
                if messagebox.askyesno(tr("Remove resource"), f"Remove {resources[key]['name']} and its access rules?",
                                       parent=self.root):
                    self.flush()
                    self.record_undo()
                    remove_resource(self.design, key)
                    self.dirty = True
                    self.refresh()

        box.bind("<Double-Button-1>", edit)
        box.bind("<Return>", edit)
        edit_button = ttk.Button(actions, text=tr("Edit folder"), command=edit)
        edit_button.pack(side="left")
        remove_button = ttk.Button(actions, text=tr("Remove"), command=remove)
        remove_button.pack(side="right")

        def update_actions(_event=None):
            state = "normal" if selected_owned() else "disabled"
            edit_button.configure(state=state)
            remove_button.configure(state=state)

        box.bind("<<ListboxSelect>>", update_actions)
        box.selection_set(0)
        update_actions()

    def edit_resource(self, group, key=None):
        self.flush()
        resources = self.design["resources"]
        groups = self.design["groups"]
        record = resources.get(key, {"name": "", "type": "private", "default_access": "none", "readers": []})
        dialog, panel = self.dialog(tr("Edit resource") if key else tr("Add resource"), "540x605")
        ttk.Label(panel, text=tr("Group resource folder"), font=(self.ui_font, 14, "bold")).pack(anchor="w")
        ttk.Label(panel, text=tr("Link a folder on this computer or create an empty folder on export."),
                  foreground=MUTED).pack(anchor="w", pady=(3, 8))
        ttk.Label(panel, text=tr("Folder name")).pack(anchor="w")
        name = ttk.Entry(panel)
        name.insert(0, record["name"])
        name.pack(fill="x", pady=(2, 7))
        ttk.Label(panel, text=tr("Folder ID (e.g. experiment-results)")).pack(anchor="w")
        identifier = ttk.Entry(panel)
        if key:
            identifier.insert(0, key)
            identifier.configure(state="readonly")
        identifier.pack(fill="x", pady=(2, 7))
        ttk.Label(panel, text=tr("Folder location")).pack(anchor="w")
        location = tk.StringVar(dialog, value=record.get("source_folder", ""))
        ttk.Entry(panel, textvariable=location, state="readonly").pack(fill="x", pady=(2, 4))
        location_actions = ttk.Frame(panel)
        location_actions.pack(fill="x", pady=(0, 7))
        location_hint = ttk.Label(location_actions, foreground=MUTED)
        location_hint.pack(side="left")

        def choose_folder():
            selection = filedialog.askdirectory(
                title=tr("Select a resource folder"), initialdir=location.get() or None,
                mustexist=True, parent=dialog,
            )
            if not selection:
                return
            try:
                folder = Path(selection).resolve(strict=True)
                if not folder.is_dir():
                    raise ValueError(tr("Select an existing directory."))
            except (OSError, ValueError) as error:
                messagebox.showerror(tr("Invalid folder"), str(error), parent=dialog)
                return
            location.set(str(folder))
            if not name.get().strip():
                name.insert(0, folder.name)
            if not key and not identifier.get().strip():
                slug = re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-")[:48].rstrip("-")
                if slug:
                    identifier.insert(0, slug)

        def show_location(*_):
            location_hint.configure(text=tr("Linked on this computer") if location.get() else tr("Managed on export"))

        ttk.Button(location_actions, text=tr("Browse…"), command=choose_folder).pack(side="right")
        ttk.Button(location_actions, text=tr("Use managed folder"), command=lambda: location.set("")).pack(side="right", padx=6)
        location.trace_add("write", show_location)
        show_location()
        ttk.Label(panel, text=tr("Folder type")).pack(anchor="w")
        kind = ttk.Combobox(panel, values=tuple(RESOURCE_TYPES.values()), state="readonly")
        kind.set(RESOURCE_TYPES[record["type"]])
        kind.pack(fill="x", pady=(2, 7))
        ttk.Label(panel, text=tr("Default access for members and subgroups")).pack(anchor="w")
        default = ttk.Combobox(panel, values=tuple(ACCESS_MODES.values()), state="readonly")
        default.set(ACCESS_MODES[record["default_access"]])
        default.pack(fill="x", pady=(2, 7))
        ttk.Label(panel, text=tr("Published to these groups and their subgroups (read only)")).pack(anchor="w")
        actions = ttk.Frame(panel)
        actions.pack(side="bottom", fill="x", pady=(8, 0))
        frame = ttk.Frame(panel)
        frame.pack(fill="both", expand=True, pady=(3, 0))
        readers = self.scrolling_list(frame, 27, 5)
        readers.configure(selectmode="multiple")
        other_groups = [other for other in groups if other != group]
        for index, other in enumerate(other_groups):
            readers.insert("end", f"{groups[other]['name']}  /  {other}")
            if other in record["readers"]:
                readers.selection_set(index)

        def update_readers(_event=None):
            readers.configure(state="normal" if kind.get() == RESOURCE_TYPES["published"] else "disabled")

        def save():
            resource_id = identifier.get().strip()
            title = name.get().strip()
            if not title or not IDENTIFIER.fullmatch(resource_id) or (not key and resource_id in resources):
                messagebox.showerror(tr("Invalid resource"), tr("Enter a name and a unique ID with lowercase letters, digits, or hyphens."),
                                     parent=dialog)
                return
            resource_type = tuple(RESOURCE_TYPES)[kind.current()]
            resource = {
                "name": title, "owner": group, "type": resource_type,
                "default_access": tuple(ACCESS_MODES)[default.current()],
                "readers": [other_groups[index] for index in readers.curselection()] if resource_type == "published" else [],
            }
            if location.get():
                resource["source_folder"] = location.get()
            try:
                validate_resource_sources(resources | {resource_id: resource})
            except ValueError as error:
                messagebox.showerror(tr("Invalid folder"), str(error), parent=dialog)
                return
            self.record_undo()
            resources[resource_id] = resource
            self.dirty = True
            dialog.destroy()
            self.refresh()

        kind.bind("<<ComboboxSelected>>", update_readers)
        update_readers()
        ttk.Button(actions, text=tr("Save folder"), command=save, style="Accent.TButton").pack(side="right")
        ttk.Button(actions, text=tr("Cancel"), command=dialog.destroy).pack(side="right", padx=6)
        name.focus_set()

    def access_panel(self, parent, agent_id):
        resources = self.design["resources"]
        ttk.Label(parent, text=tr("Effective folder access"), font=(self.ui_font, 10, "bold")).pack(anchor="w", pady=(0, 4))
        if not resources:
            ttk.Label(parent, text=tr("Add a folder in a group's Resources tab to set access."),
                      wraplength=245, foreground=MUTED).pack(anchor="w")
            return
        keys = [key for key in resources if resolve_access(self.design, agent_id, key)[2]]
        if not keys:
            ttk.Label(parent, text=tr("This agent's group has no resource folders. Add or share folders in Group Resources."),
                      wraplength=245, foreground=MUTED).pack(anchor="w")
            return
        ttk.Label(parent, text=tr("Group defaults include parent groups. Change access for this agent below."),
                  foreground=MUTED, wraplength=245).pack(anchor="w", pady=(0, 6))
        add_button = ttk.Button(parent, text="+ Add access", style="Accent.TButton")
        add_button.pack(fill="x", pady=(0, 8))
        details = ttk.Frame(parent)
        details.pack(side="bottom", fill="x", pady=(8, 0))
        explanation = ttk.Label(details, wraplength=245, foreground=MUTED)
        explanation.pack(anchor="w", pady=(0, 5))
        override = ttk.Combobox(details, state="readonly", width=19)
        override.pack(fill="x")
        actions = ttk.Frame(details)
        actions.pack(fill="x", pady=(6, 0))
        remove = ttk.Button(actions, text=tr("Remove access"))
        remove.pack(side="left")
        reset = ttk.Button(actions, text=tr("Use group default"))
        reset.pack(side="right")
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        box = self.scrolling_list(frame, 23, 5)
        agent = self.design["agents"][agent_id]

        def missing_access():
            return {key: resources[key]["name"] for key in keys
                    if resolve_access(self.design, agent_id, key)[0] == "none"}

        def selected():
            return keys[box.curselection()[0]] if box.curselection() else None

        def show(_event=None):
            key = selected()
            if key is None:
                return
            mode, source, modes = resolve_access(self.design, agent_id, key)
            explanation.configure(text=f"{key}\n{ACCESS_MODES[mode]} · {source}")
            labels = (tr("Inherit default"), *(ACCESS_MODES[value] for value in modes))
            override.configure(values=labels)
            stored = agent.get("resource_access", {}).get(key)
            override.set(ACCESS_MODES[stored] if stored in modes else labels[0])
            remove.configure(state="disabled" if mode == "none" else "normal")
            reset.configure(state="disabled" if stored is None else "normal")

        def populate(key):
            box.delete(0, "end")
            for resource_id in keys:
                mode, _, _ = resolve_access(self.design, agent_id, resource_id)
                box.insert("end", f"{resources[resource_id]['name']} · {ACCESS_MODES[mode]}")
            index = keys.index(key)
            box.selection_set(index)
            box.see(index)
            add_button.configure(state="normal" if missing_access() else "disabled")
            show()

        def apply(key, mode):
            if key is not None:
                self.flush()
                self.record_undo()
                set_agent_access(self.design, agent_id, key, mode)
                self.dirty = True
                populate(key)
                self.status.set(f"Updated {resources[key]['name']} access for {agent['name']}.")

        def change(_event):
            key = selected()
            if key is not None and override.current() >= 0:
                _, _, modes = resolve_access(self.design, agent_id, key)
                apply(key, (None, *modes)[override.current()])

        def add():
            self.choose_item(tr("Add folder access"), tr("Grant this agent read access to an eligible group folder. "
                             "You can change it to read and write where allowed."),
                             missing_access(), tr("Grant read access"), lambda key: apply(key, "read"))

        add_button.configure(command=add)
        remove.configure(command=lambda: apply(selected(), "none"))
        reset.configure(command=lambda: apply(selected(), None))
        box.bind("<<ListboxSelect>>", show)
        override.bind("<<ComboboxSelected>>", change)
        populate(keys[0])

    def connection_panel(self, parent, source):
        channels = self.design["channels"]
        is_channel = source in channels
        nodes = self.design["agents"] | channels
        links = [(i, link) for i, link in enumerate(self.design["connections"]) if link["source"] == source]
        title = tr("Default receiving agent") if is_channel else f"Allowed targets  ({len(links)})"
        header = ttk.Frame(parent)
        header.pack(fill="x", pady=(1, 7))
        ttk.Label(header, text=title, foreground=MUTED).pack(side="left")
        ttk.Button(header, text=tr("Remove all"), command=lambda: self.remove_all_connections(source),
                   state="normal" if links else "disabled").pack(side="right")
        add_row = tk.Frame(parent, bg=WELL, highlightthickness=1, highlightbackground=LINE, padx=8, pady=7)
        add_row.pack(fill="x", pady=(0, 9))
        add_button = tk.Button(
            add_row, text="+", width=2, font=(self.ui_font, 14), bd=0, bg=ACCENT, fg="white",
            activebackground=ACCENT_HOVER, activeforeground="white", disabledforeground=MUTED,
            command=lambda: self.choose_connection(source), state="disabled" if is_channel and links else "normal",
        )
        add_button.pack(side="left")
        tk.Label(add_row, text=tr("Add a connection"), bg=WELL, fg=INK,
                 font=(self.ui_font, 10, "bold")).pack(side="left", padx=8)
        if not links:
            ttk.Label(parent, text=tr("No outgoing connections yet."), foreground=MUTED).pack(anchor="w", pady=4)
            return
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        viewport = tk.Canvas(frame, bg=PANEL, highlightthickness=0, width=265, height=190)

        def scroll_connections(event):
            viewport.yview_scroll(self.wheel_units(self.wheel_delta(event)), "units")
            return "break"

        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=viewport.yview)
        viewport.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        viewport.pack(side="left", fill="both", expand=True)
        cards = tk.Frame(viewport, bg=PANEL)
        window = viewport.create_window(0, 0, anchor="nw", window=cards)
        cards.bind("<Configure>", lambda _: viewport.configure(scrollregion=viewport.bbox("all")))
        viewport.bind("<Configure>", lambda event: viewport.itemconfigure(window, width=event.width))
        for index, link in links:
            target = nodes[link["target"]]
            card = tk.Frame(cards, bg=WELL, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill="x", pady=(0, 6))
            card.columnconfigure(0, weight=1)
            title = tk.Button(card, text=target["name"], bg=WELL, fg=INK, bd=0, font=(self.ui_font, 10),
                              activebackground=SELECTED, activeforeground=INK, anchor="w", padx=8, pady=4,
                              command=lambda i=index: self.select(("link", i)))
            title.grid(row=0, column=0, sticky="ew")
            remove = tk.Button(card, text="⊖", bg=WELL, fg=DANGER, bd=0, font=(self.ui_font, 13),
                               activebackground="#4b3039", activeforeground="#ffbdc6",
                               command=lambda i=index: self.remove_connection(i))
            remove.grid(row=0, column=1, sticky="ne", padx=5)
            caption_text = f"Outbound · {link['target']}" if link["target"] in channels else link["target"]
            caption = tk.Label(card, text=caption_text, bg=WELL, fg=MUTED, font=(self.mono_font, 8),
                               padx=8, anchor="w")
            caption.grid(row=1, column=0, sticky="ew", pady=(0, 4))
            for widget in (card, title, remove, caption):
                widget.bind("<MouseWheel>", scroll_connections)
                if self.root.tk.call("tk", "windowingsystem") == "x11":
                    widget.bind("<Button-4>", scroll_connections)
                    widget.bind("<Button-5>", scroll_connections)

    def remove_all_connections(self, source):
        links = self.design["connections"]
        remaining = [link for link in links if link["source"] != source]
        count = len(links) - len(remaining)
        if not count:
            return
        node = (self.design["agents"] | self.design["channels"])[source]
        description = f"{count} outgoing connection{'s' if count != 1 else ''}"
        if not messagebox.askyesno(tr("Remove all connections?"),
                                   f"Remove {description} from {node['name']}?",
                                   default=messagebox.NO, parent=self.root):
            return
        self.flush()
        self.record_undo()
        links[:] = remaining
        self.dirty = True
        self.cancel_link()
        self.refresh()
        self.status.set(f"Removed {description} from {node['name']}.")

    def remove_connection(self, index):
        if self.settings["confirmConnectionDelete"]:
            link = self.design["connections"][index]
            dialog, panel = self.dialog(tr("Delete connection?"), "420x195")
            ttk.Label(panel, text=f"Remove {link['source']} → {link['target']} from this design?",
                      wraplength=365, font=(self.ui_font, 11, "bold")).pack(anchor="w")
            skip = tk.BooleanVar(value=False)
            ttk.Checkbutton(panel, text=tr("Don't ask again"), variable=skip).pack(anchor="w", pady=(12, 0))
            actions = ttk.Frame(panel)
            actions.pack(side="bottom", fill="x")

            def confirm():
                if skip.get():
                    self.save_preferences(dict(self.settings, confirmConnectionDelete=False))
                dialog.destroy()
                self.delete_connection(index)

            ttk.Button(actions, text=tr("Delete connection"), style="Accent.TButton", command=confirm).pack(side="right")
            cancel = ttk.Button(actions, text=tr("Cancel"), command=dialog.destroy)
            cancel.pack(side="right", padx=6)
            cancel.focus_set()
            return
        self.delete_connection(index)

    def delete_connection(self, index):
        self.flush()
        self.record_undo()
        link = self.design["connections"].pop(index)
        if self.selection and self.selection[0] == "link":
            current = self.selection[1]
            self.selection = self.node_selection(link["source"]) if current == index else ("link", current - (current > index))
            self.selected_nodes = {link["source"]} if current == index else set()
        self.dirty = True
        self.cancel_link()
        self.refresh()
        self.status.set(f"Removed {link['source']} → {link['target']}.")

    def choose_connection(self, source):
        self.flush()
        existing = {link["target"] for link in self.design["connections"] if link["source"] == source}
        agents = self.design["agents"]
        channels = self.design["channels"]
        targets = {key: agent["name"] for key, agent in agents.items() if key != source and key not in existing}
        if source in agents:
            targets.update({key: f"{channel['name']} · Outbound" for key, channel in channels.items()
                            if key not in existing and key != "webchat"})
        if not targets:
            self.status.set(tr("No eligible targets remain. Add a node or edit an existing connection."))
            return
        help_text = (
            tr("The target receives messages from this channel.") if source in self.design["channels"]
            else tr("Choose an agent for delegation or a channel for outbound messages.")
        )
        self.choose_item(f"Connect from {source}", help_text, targets, tr("Connect"),
                         lambda key: self.add_connection(source, key, inspect=False))

    def dialog(self, title, size):
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.geometry(size)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        panel = ttk.Frame(dialog, padding=18)
        panel.pack(fill="both", expand=True)
        return dialog, panel

    def choose_item(self, title, help_text, choices, action, callback, extras=()):
        dialog, panel = self.dialog(title, "530x435")
        ttk.Label(panel, text=title, font=(self.ui_font, 14, "bold")).pack(anchor="w")
        ttk.Label(panel, text=help_text, foreground=MUTED, wraplength=475).pack(anchor="w", pady=(4, 10))
        ttk.Label(panel, text=tr("Search by name or ID"), foreground=MUTED).pack(anchor="w")
        query = tk.StringVar()
        entry = ttk.Entry(panel, textvariable=query)
        entry.pack(fill="x", pady=8)
        frame = ttk.Frame(panel)
        frame.pack(fill="both", expand=True)
        box = self.scrolling_list(frame, 32, 8)
        visible = []

        def populate(*_):
            box.delete(0, "end")
            needle = query.get().strip().casefold()
            visible[:] = [key for key, label in choices.items() if needle in f"{label} {key}".casefold()]
            visible.sort(key=lambda key: choices[key].casefold())
            for key in visible:
                label = choices[key]
                box.insert("end", f"{label}  /  {key}" if label != key else key)
            if visible:
                box.selection_set(0)
            add.configure(state="normal" if visible else "disabled")
            count.configure(text=f"{len(visible)} available" if visible else tr("No matching items"))

        def finish(_event=None):
            if box.curselection():
                key = visible[box.curselection()[0]]
                dialog.destroy()
                callback(key)

        query.trace_add("write", populate)
        box.bind("<Double-Button-1>", finish)
        dialog.bind("<Return>", finish)
        footer = ttk.Frame(panel)
        footer.pack(fill="x", pady=(8, 0))
        add = ttk.Button(footer, text=action, style="Accent.TButton", command=finish)
        add.pack(side="right")
        count = ttk.Label(footer, foreground=MUTED)
        count.pack(side="left")
        if extras:
            links = ttk.Frame(panel)
            links.pack(fill="x", pady=(8, 0))
            for label, command in extras:
                ttk.Button(links, text=label, command=lambda run=command: run(dialog, query.get().strip())).pack(side="left", padx=(0, 5))
        populate()
        entry.focus_set()

    def model_picker(self, parent, current, bind_field=True):
        ttk.Label(parent, text=tr("Model provider")).pack(anchor="w", pady=(6, 2))
        labels = tuple(PROVIDERS)
        current_provider = current.partition("/")[0] if "/" in current else ""
        name = next((label for label, provider in PROVIDERS.items() if provider == current_provider), "Manual")
        provider = ttk.Combobox(parent, values=labels, state="readonly", width=27)
        provider.set(name)
        provider.pack(fill="x")
        ttk.Label(parent, text=tr("Model ID (optional)")).pack(anchor="w", pady=(5, 2))
        picker = ttk.Combobox(parent, width=27)
        picker.set(current)
        picker.pack(fill="x")
        hint = ttk.Label(parent, text="", foreground=MUTED, wraplength=268, font=(self.ui_font, 8))
        hint.pack(anchor="w", pady=(3, 0))
        if bind_field:
            self.fields["model"] = picker

        def update(clear=False):
            key = PROVIDERS[provider.get()]
            if clear and key and picker.get() and not picker.get().startswith(key + "/"):
                picker.set("")
            self.active_model_picker = key, picker, hint
            self.update_model_picker()
            if key and key not in self.model_cache and key not in self.model_loading:
                should_poll = not self.model_loading
                self.model_loading.add(key)
                threading.Thread(target=self.fetch_models, args=(key,), daemon=True).start()
                if should_poll:
                    self.root.after(120, self.receive_models)

        provider.bind("<<ComboboxSelected>>", lambda _: update(clear=True))
        update()
        return picker

    def thinking_picker(self, parent, current):
        ttk.Label(parent, text=tr("Thinking level")).pack(anchor="w", pady=(15, 3))
        labels = (tr("Inherit default"), *THINKING_LEVELS)
        picker = ttk.Combobox(parent, state="readonly", values=labels, width=25)
        picker.set(current or labels[0])
        picker.pack(fill="x")
        self.fields["thinking"] = picker
        ttk.Label(parent, text=tr("OpenClaw resolves the selected level for the model and runtime."),
                  foreground=MUTED, wraplength=265).pack(anchor="w", pady=(4, 0))

    def fetch_models(self, provider):
        try:
            values = installed_models(provider)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            values = ()
        self.model_results.put((provider, values))

    def receive_models(self):
        while not self.model_results.empty():
            key, values = self.model_results.get_nowait()
            self.model_cache[key] = values
            self.model_loading.discard(key)
        self.update_model_picker()
        if self.model_loading:
            self.root.after(120, self.receive_models)

    def update_model_picker(self):
        if not self.active_model_picker:
            return
        key, picker, hint = self.active_model_picker
        if not picker.winfo_exists():
            self.active_model_picker = None
            return
        live = self.model_cache.get(key)
        defaults = bundled_models(key) if key else ()
        picker.configure(values=live or defaults)
        if live:
            text = f"{len(live)} models from OpenClaw. Provider access is checked at runtime."
        elif defaults:
            text = tr("Bundled models. Provider access is checked at runtime.")
        elif key:
            text = tr("Loading model catalog…") if live is None else tr("No catalog available. Enter a model ID.")
        else:
            text = tr("Enter provider/model, or leave blank to use the default.")
        hint.configure(text=text)

    def field(self, parent, record, name, label, lines=0):
        ttk.Label(parent, text=label).pack(anchor="w", pady=(5, 2))
        if lines:
            widget = tk.Text(parent, height=lines, width=31, wrap="word", font=(self.ui_font, 10), undo=True,
                             relief="flat", bd=0, highlightthickness=1, highlightbackground=LINE,
                             highlightcolor=ACCENT, bg=WELL, fg=INK, insertbackground=INK,
                             selectbackground=SELECTED, selectforeground=INK, padx=7, pady=5)
            widget.insert("1.0", record.get(name, ""))
            widget.edit_reset()
            widget.pack(fill="both", expand=lines >= 5)
        else:
            widget = ttk.Entry(parent, width=31)
            widget.insert(0, record.get(name, ""))
            widget.pack(fill="x")
        self.fields[name] = widget

    def apply_fields(self):
        self.flush()
        self.refresh()
        self.status.set(tr("Changes applied. Save to write them to your design file."))

    def skill_panel(self, parent, key):
        agent = self.design["agents"][key]
        controls = ttk.Frame(parent)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Button(controls, text=tr("+ Add skill"), style="Accent.TButton",
                   command=lambda: self.choose_skill(key)).pack(side="left")
        ttk.Button(controls, text=tr("Browse GitHub"), command=lambda: self.github_browser(key)).pack(side="right")
        ttk.Label(parent, text=tr("Skills in this design"), foreground=MUTED).pack(anchor="w", pady=(0, 4))
        actions = ttk.Frame(parent)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        description = ttk.Label(parent, text=tr("Select a skill to see its description."),
                                foreground=MUTED, wraplength=245)
        description.pack(side="bottom", fill="x", pady=(6, 0))
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, show="tree", selectmode="browse", style="Roster.Treeview", height=7)
        tree.column("#0", width=205)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        scrollbar.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(fill="both", expand=True)
        categories = {"custom": [], "default": [], "github": []}
        github = agent.get("github_skills", {})
        bundled = agent.get("bundled_skills", [])
        for name in sorted(agent["skills"]):
            category = "github" if name in github else "default" if name in bundled else "custom"
            categories[category].append(name)
        for category, names in categories.items():
            label = "GitHub" if category == "github" else category.title()
            tree.insert("", "end", iid=category, text=f"{label} ({len(names)})", open=True)
            for name in names:
                tree.insert(category, "end", iid=f"skill:{name}", text=name)

        def selected():
            selection = tree.selection()
            if selection and selection[0].startswith("skill:"):
                return selection[0].split(":", 1)[1]

        def open_skill(_event=None):
            name = selected()
            if name:
                self.edit_skill(key, name)

        def open_source():
            name = selected()
            if name in github:
                webbrowser.open(source_url(github[name]))

        edit = ttk.Button(actions, text=tr("Open skill"), command=open_skill, state="disabled")
        edit.pack(side="left")
        source = ttk.Button(actions, text=tr("View source"), command=open_source, state="disabled")
        source.pack(side="right")

        def update(_event):
            name = selected()
            edit.configure(state="normal" if name else "disabled")
            source.configure(state="normal" if name in github else "disabled")
            description.configure(text=(skill_description(agent["skills"][name]) or tr("No description provided."))
                                  if name else tr("Select a skill to see its description."))

        tree.bind("<<TreeviewSelect>>", update)
        tree.bind("<Double-Button-1>", open_skill)
        tree.bind("<Return>", open_skill)

    def choose_skill(self, key):
        self.flush()
        agent = self.design["agents"][key]
        bundled = bundled_skills()
        choices = {name: name for name in bundled if name not in agent["skills"]}

        def add_bundled(name):
            try:
                content = bundled[name].read_text(encoding="utf-8-sig")
            except (OSError, ValueError) as error:
                messagebox.showerror(tr("Could not open skill"), str(error), parent=self.root)
                return
            self.record_undo()
            agent["skills"][name] = content
            agent.setdefault("bundled_skills", []).append(name)
            self.dirty = True
            self.refresh()
            self.status.set(f"Added the bundled {name} skill to {key}.")

        def custom(dialog, _query):
            dialog.destroy()
            self.edit_skill(key)

        def import_file(dialog, _query):
            dialog.destroy()
            filename = filedialog.askopenfilename(title=tr("Import a skill"), filetypes=[(tr("Skill Markdown"), "*.md")],
                                                  parent=self.root)
            if not filename:
                return
            path = Path(filename)
            name = path.parent.name if path.stem.casefold() == "skill" else path.stem
            self.edit_skill(key, initial_path=path, suggested_name=name)

        def browse_github(dialog, query):
            dialog.destroy()
            self.github_browser(key, query)

        self.choose_item(
            tr("Add skill"), tr("Pick a bundled skill, browse external skills, or import a downloaded SKILL.md."),
            choices, tr("Add bundled skill"), add_bundled,
            [("ClawHub", lambda _dialog, _query: webbrowser.open("https://clawhub.ai")),
             (tr("Browse GitHub"), browse_github), (tr("Import SKILL.md"), import_file), (tr("New custom skill"), custom)],
        )

    def github_browser(self, key, initial_query="", for_group=False):
        self.flush()
        agent = None if for_group else self.design["agents"][key]
        dialog, panel = self.dialog(tr("GitHub skills"), "690x525")
        dialog.minsize(570, 430)
        ttk.Label(panel, text=tr("Browse GitHub skills"), font=(self.ui_font, 16, "bold")).pack(anchor="w")
        ttk.Label(panel, text=tr("Search public repositories by topic or enter owner/repository."),
                  foreground=MUTED).pack(anchor="w", pady=(3, 7))
        search_row = ttk.Frame(panel)
        search_row.pack(fill="x")
        query = ttk.Entry(search_row)
        query.insert(0, initial_query)
        query.pack(side="left", fill="x", expand=True)
        search_button = ttk.Button(search_row, text=tr("Search"))
        search_button.pack(side="left", padx=6)
        popular_button = ttk.Button(search_row, text=tr("Popular"))
        popular_button.pack(side="right")
        info = ttk.Label(panel, foreground=MUTED, wraplength=610)
        info.pack(fill="x", pady=(9, 6))
        footer = ttk.Frame(panel)
        footer.pack(side="bottom", fill="x", pady=(9, 0))
        action = ttk.Button(footer, text=tr("Browse skills"), style="Accent.TButton", state="disabled")
        action.pack(side="right")
        back_button = ttk.Button(footer, text=tr("Back to results"), state="disabled")
        back_button.pack(side="left", padx=(0, 6))
        upstream = ttk.Button(footer, text=tr("View on GitHub"), state="disabled")
        upstream.pack(side="left")
        close_button = ttk.Button(footer, text=tr("Close"))
        close_button.pack(side="right", padx=6)
        details = ttk.Label(panel, foreground=MUTED, wraplength=510)
        details.pack(side="bottom", fill="x", pady=(6, 0))
        frame = ttk.Frame(panel)
        frame.pack(fill="both", expand=True)
        box = self.scrolling_list(frame, 48, 10)
        items = []
        repository = None
        revision = None
        entries = []
        results_message = ""
        previous_results = None
        busy = False
        poll_job = None
        result = queue.SimpleQueue()
        preview_job = None
        preview_results = queue.SimpleQueue()
        previews = {}

        def close(_event=None):
            for job in (poll_job, preview_job):
                if job is not None:
                    dialog.after_cancel(job)
            dialog.destroy()

        def selection():
            indexes = box.curselection()
            return items[indexes[0]] if indexes else None

        def update(_event=None):
            nonlocal preview_job
            item = selection()
            state = "normal" if item is not None and not busy else "disabled"
            action.configure(state=state)
            upstream.configure(state=state)
            back_button.configure(state="normal" if previous_results is not None and not busy else "disabled")
            if repository is None and item is not None:
                details.configure(text=item.get("description") or tr("No repository description."))
            elif item is not None:
                preview_key = (repository["full_name"], revision, item)
                summary = previews.get(preview_key, tr("Loading skill description…"))
                details.configure(text=f"{repository['full_name']} · {revision[:10]}\n{item}\n{summary}")
                if not busy and preview_key not in previews and preview_job is None:
                    preview_job = dialog.after(150, start_preview)
            else:
                details.configure(text="")

        def start_preview():
            nonlocal preview_job
            preview_job = None
            item = selection()
            if repository is None or item is None or busy:
                return
            name = repository["full_name"]
            preview_key = (name, revision, item)
            if preview_key in previews:
                return
            tree_entries = entries

            def run():
                try:
                    summary = preview_skill(name, tree_entries, item) or tr("No description provided.")
                except (OSError, ValueError, KeyError, TypeError):
                    summary = tr("Description unavailable. You can still open the source or download the skill.")
                preview_results.put(summary)

            def poll():
                nonlocal preview_job
                try:
                    previews[preview_key] = preview_results.get_nowait()
                except queue.Empty:
                    preview_job = dialog.after(80, poll)
                    return
                preview_job = None
                update()

            threading.Thread(target=run, daemon=True).start()
            preview_job = dialog.after(80, poll)

        def populate(values, labels, selected_index=0, scroll=0.0):
            items[:] = values
            box.delete(0, "end")
            for label in labels:
                box.insert("end", label)
            if items:
                box.selection_set(selected_index)
                box.activate(selected_index)
                box.yview_moveto(scroll)
            update()

        def request(label, work, on_success):
            nonlocal busy, poll_job
            if busy:
                return
            busy = True
            info.configure(text=label)
            search_button.configure(state="disabled")
            popular_button.configure(state="disabled")
            update()

            def run():
                try:
                    result.put((True, work()))
                except (OSError, ValueError, KeyError, TypeError) as error:
                    result.put((False, str(error)))

            def poll():
                nonlocal busy, poll_job
                try:
                    success, data = result.get_nowait()
                except queue.Empty:
                    poll_job = dialog.after(80, poll)
                    return
                busy = False
                poll_job = None
                search_button.configure(state="normal")
                popular_button.configure(state="normal")
                if success:
                    on_success(data)
                else:
                    info.configure(text=f"GitHub request failed. {data}")
                    update()

            threading.Thread(target=run, daemon=True).start()
            poll_job = dialog.after(80, poll)

        def show_repos(repositories, message, selected_index=0, scroll=0.0):
            nonlocal repository, results_message, previous_results
            repository = None
            previous_results = None
            results_message = message
            action.configure(text=tr("Browse skills"))
            info.configure(text=message)
            populate(repositories, (f"{repo['full_name']}   ·   ★ {repo['stargazers_count']:,}" for repo in repositories),
                     selected_index, scroll)

        def go_back(_event=None):
            if previous_results is not None and not busy:
                show_repos(*previous_results)
                box.focus_set()
                return "break"

        def search(term):
            def show_search_results(repositories):
                if term:
                    message = f"{len(repositories)} repositories found. Choose one to find SKILL.md files."
                else:
                    message = tr("Popular OpenClaw skill repositories · active in the last 90 days · ranked by stars.")
                    if not repositories:
                        message += " No repositories matched. Try a search."
                show_repos(repositories, message)

            request(tr("Loading GitHub repositories…"), lambda: search_repositories(term), show_search_results)

        def choose(_event=None):
            item = selection()
            if busy or item is None:
                return
            if repository is None:
                saved_results = items.copy(), results_message, box.curselection()[0], box.yview()[0]

                def show_skills(bundle):
                    nonlocal repository, revision, entries, previous_results
                    revision, entries, paths = bundle
                    repository = item
                    previous_results = saved_results
                    action.configure(text=tr("Download skill"))
                    info.configure(text=f"{len(paths)} skill folders in {item['full_name']}. "
                                   "Use Back to results to browse another repository.")
                    populate(paths, paths)

                request(tr("Looking for SKILL.md files…"), lambda: list_skills(item), show_skills)
                return

            def attach(download):
                name, content, source = download
                if for_group:
                    close()
                    self.add_group_skill(key, name, content, github=source)
                    return
                if name in agent["skills"]:
                    info.configure(text=f"A skill named {name} is already in this agent's design.")
                    update()
                    return
                self.record_undo()
                agent["skills"][name] = content
                agent.setdefault("github_skills", {})[name] = source
                self.dirty = True
                close()
                self.refresh()
                self.status.set(f"Downloaded {name} from {source['repository']} at {source['revision'][:10]}.")

            request(tr("Downloading the skill and supporting files…"),
                    lambda: download_skill(repository["full_name"], revision, entries, item), attach)

        def view_upstream():
            item = selection()
            if item is not None:
                if repository is None:
                    webbrowser.open(f"https://github.com/{item['full_name']}")
                else:
                    webbrowser.open(source_url({"repository": repository["full_name"], "revision": revision, "path": item}))

        query.bind("<Return>", lambda _: search(query.get().strip()))
        search_button.configure(command=lambda: search(query.get().strip()))
        popular_button.configure(command=lambda: search(""))
        action.configure(command=choose)
        back_button.configure(command=go_back)
        upstream.configure(command=view_upstream)
        close_button.configure(command=close)
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", close)
        dialog.bind("<Alt-Left>", go_back)
        box.bind("<<ListboxSelect>>", update)
        box.bind("<Double-Button-1>", choose)
        box.bind("<Return>", choose)
        query.focus_set()
        search(initial_query.strip())

    def edit_skill(self, key, name=None, initial_path=None, suggested_name=""):
        self.flush()
        skills = self.design["agents"][key]["skills"]
        creating = name is None
        if creating:
            name = simpledialog.askstring(tr("Add skill"), tr("Skill ID, for example taskflow-search."),
                                          initialvalue=suggested_name, parent=self.root)
            if name is None:
                return
            name = name.strip()
            if not IDENTIFIER.fullmatch(name) or name in skills:
                messagebox.showerror(tr("Skill ID"), tr("Use a unique ID with lowercase letters, digits, and hyphens."), parent=self.root)
                return
        content = skills.get(name, f"---\nname: {name}\ndescription: When to use this skill\n---\n\n## Procedure\n")
        if initial_path:
            try:
                content = initial_path.read_text(encoding="utf-8-sig")
            except (OSError, ValueError) as error:
                messagebox.showerror(tr("Could not open skill"), str(error), parent=self.root)
                return
        dialog = tk.Toplevel(self.root)
        dialog.title(f"{key} / {name} / SKILL.md")
        dialog.geometry("690x500")
        dialog.transient(self.root)
        dialog.grab_set()
        text = tk.Text(dialog, wrap="word", padx=12, pady=12, font=(self.ui_font, 11), undo=True,
                       bg=WELL, fg=INK, insertbackground=INK, selectbackground=SELECTED, selectforeground=INK,
                       relief="flat", highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT)
        text.pack(fill="both", expand=True, padx=10, pady=10)
        text.insert("1.0", content)
        text.edit_reset()
        actions = ttk.Frame(dialog, padding=(10, 0, 10, 10))
        actions.pack(fill="x")

        def finish(delete=False):
            self.record_undo()
            if delete:
                del skills[name]
                bundled = self.design["agents"][key].get("bundled_skills", [])
                if name in bundled:
                    bundled.remove(name)
                self.design["agents"][key].get("github_skills", {}).pop(name, None)
            else:
                skills[name] = text.get("1.0", "end-1c")
            self.dirty = True
            dialog.destroy()
            self.refresh()

        ttk.Button(actions, text=tr("Apply"), command=finish, style="Accent.TButton").pack(side="right")
        ttk.Button(actions, text=tr("Cancel"), command=dialog.destroy).pack(side="right", padx=5)
        if not creating:
            ttk.Button(actions, text=tr("Delete skill"), command=lambda: finish(True)).pack(side="left")
        text.focus_set()

    def remove_selected(self, all_selected=False):
        if not self.selection:
            return
        kind, key = self.selection
        if kind == "link":
            self.remove_connection(key)
            return
        nodes = self.selected_nodes.intersection(self.design["agents"] | self.design["channels"]) if all_selected else {key}
        if kind == "group":
            text = (tr("Remove this group? Its agents and subgroups will move to the parent level. "
                    "Its resource definitions and sharing grants will be removed from the design."))
        elif len(nodes) > 1:
            text = f"Remove the {len(nodes)} selected nodes and their connections from the design?"
        else:
            record = (self.design["agents"] | self.design["channels"])[key]
            text = f"Remove {record['name']} and its connections from the design?"
        if not messagebox.askyesno(tr("Delete"), text, parent=self.root):
            return
        self.flush()
        self.record_undo()
        if kind == "group":
            groups = self.design["groups"]
            resources = self.design["resources"]
            for resource_id, resource in list(resources.items()):
                if resource["owner"] == key:
                    remove_resource(self.design, resource_id)
                elif key in resource["readers"]:
                    resource["readers"].remove(key)
            group = groups.pop(key)
            parent = group["parent"]
            if parent:
                members = groups[parent]["agents"]
                blocked = [agent for agent in group.get("membership_only", []) if agent not in members]
                if blocked:
                    groups[parent].setdefault("membership_only", []).extend(blocked)
                groups[parent]["agents"] = list(dict.fromkeys(groups[parent]["agents"] + group["agents"]))
            for child in groups.values():
                if child["parent"] == key:
                    child["parent"] = parent
        else:
            for node in nodes:
                self.design["agents"].pop(node, None)
                self.design["channels"].pop(node, None)
            for group in self.design["groups"].values():
                group["agents"] = [agent for agent in group["agents"] if agent not in nodes]
                if "membership_only" in group:
                    group["membership_only"] = [agent for agent in group["membership_only"] if agent not in nodes]
            self.design["connections"] = [
                link for link in self.design["connections"] if link["source"] not in nodes and link["target"] not in nodes
            ]
        self.selection = None
        self.selected_nodes.clear()
        self.dirty = True
        self.cancel_link()
        self.refresh()

    def save_preferences(self, settings):
        draft = PREFERENCES.with_name(f".{PREFERENCES.name}-{uuid4().hex}.tmp")
        try:
            PREFERENCES.parent.mkdir(parents=True, exist_ok=True)
            write_json(draft, settings)
            draft.replace(PREFERENCES)
        except OSError as error:
            try:
                draft.unlink(missing_ok=True)
            except OSError:
                pass
            messagebox.showerror(tr("Preferences could not be saved"), str(error), parent=self.root)
            return False
        self.apply_preferences(settings)
        return True

    def apply_preferences(self, settings):
        previous, self.settings = self.settings, settings
        if previous["showAllLinks"] != settings["showAllLinks"]:
            self.show_all_links.set(settings["showAllLinks"])
        if previous["startupZoom"] != settings["startupZoom"]:
            self.reset_canvas_view(settings["startupZoom"])
        else:
            self.draw()

    def preferences(self):
        original = self.settings
        original_show_links = self.show_all_links.get()
        original_zoom, original_fit = self.zoom, self.fit_on_resize
        original_x, original_y = self.canvas.xview()[0], self.canvas.yview()[0]
        dialog, panel = self.dialog(tr("Preferences"), "570x445")
        dialog.minsize(535, 420)
        x = max(0, self.root.winfo_rootx() + self.root.winfo_width() - 590)
        y = max(0, self.root.winfo_rooty() + 75)
        dialog.geometry(f"+{x}+{y}")
        ttk.Label(panel, text=tr("Preferences"), font=(self.ui_font, 17, "bold")).pack(anchor="w")
        ttk.Label(panel, text=tr("Preview changes live. Save to use them across designs."), foreground=MUTED).pack(anchor="w", pady=(3, 12))
        values = {
            key: (tk.BooleanVar if isinstance(value, bool) else tk.StringVar)(dialog, value=value)
            for key, value in self.settings.items()
        }
        actions = ttk.Frame(panel)
        actions.pack(side="bottom", fill="x")
        tabs = ttk.Notebook(panel)
        tabs.pack(fill="both", expand=True, pady=(0, 14))
        appearance, canvas, editing, shortcuts = (ttk.Frame(tabs, padding=14) for _ in range(4))
        for tab, title in zip((appearance, canvas, editing, shortcuts), (tr("Appearance"), tr("Canvas"), tr("Editing"), tr("Shortcuts"))):
            tabs.add(tab, text=title)

        def option(parent, label, key, choices):
            row = ttk.Frame(parent)
            row.pack(fill="x", pady=(0, 9))
            ttk.Label(row, text=label).pack(side="left")
            ttk.Combobox(row, values=tuple(choices), textvariable=values[key], state="readonly", width=18).pack(side="right")

        def checkbox(parent, label, key):
            ttk.Checkbutton(parent, text=label, variable=values[key]).pack(anchor="w", pady=5)

        def color_row(label, key, theme_key):
            row = ttk.Frame(appearance)
            row.pack(fill="x", pady=(0, 8))
            ttk.Label(row, text=label).pack(side="left")
            swatch = tk.Frame(row, width=24, height=16, highlightthickness=1, highlightbackground=LINE)
            swatch.pack(side="left", padx=10)

            def update(*_):
                swatch.configure(bg=values[key].get() or THEMES[values["canvasTheme"].get()][theme_key])

            def choose():
                _, selected = colorchooser.askcolor(swatch.cget("bg"), title=label, parent=dialog)
                if selected:
                    values[key].set(selected)

            values[key].trace_add("write", update)
            values["canvasTheme"].trace_add("write", update)
            ttk.Button(row, text=tr("Choose…"), command=choose).pack(side="right")
            ttk.Button(row, text=tr("Use theme"), command=lambda: values[key].set("")).pack(side="right", padx=6)
            update()

        option(appearance, tr("Canvas theme"), "canvasTheme", THEMES)
        color_row(tr("Channel route color"), "routeColor", "route")
        color_row(tr("Delegation color"), "delegationColor", "delegation")
        checkbox(appearance, tr("Show model names on agent cards"), "showModelNames")

        option(canvas, tr("Zoom when opening a design"), "startupZoom", ZOOM_LEVELS)
        option(canvas, tr("Mouse wheel"), "mouseWheel", WHEEL_MODES)
        option(canvas, tr("Grid spacing"), "gridSpacing", GRID_SPACING)
        checkbox(canvas, tr("Show the canvas grid"), "showGrid")
        checkbox(canvas, tr("Show all links when opening a design"), "showAllLinks")

        checkbox(editing, tr("Ask before deleting a connection"), "confirmConnectionDelete")
        checkbox(editing, tr("Copy links to agents outside the selection"), "copyExternalLinks")
        checkbox(editing, tr("Double-click to rename canvas nodes and groups"), "doubleClickRename")
        ttk.Label(editing, text=tr("Internal links follow the copied agents. Deleting nodes always asks for confirmation."),
                  foreground=MUTED, wraplength=420).pack(anchor="w", pady=(8, 0))

        key = self.shortcut_label
        for label, keys in (
            (tr("Save design"), f"{key}S"), (tr("Undo design change"), f"{key}Z"),
            (tr("Copy / Paste"), f"{key}C / {key}V"), (tr("Duplicate"), f"{key}D"),
            (tr("Delete selected nodes"), tr("Delete")), (tr("Toggle node selection"), tr("Shift+click")),
            (tr("Group selected items"), f"{key}G"),
            (tr("Zoom canvas"), f"{key}mouse wheel"), (tr("Open preferences"), f"{key},"),
        ):
            row = ttk.Frame(shortcuts)
            row.pack(fill="x", pady=(0, 5))
            ttk.Label(row, text=label).pack(side="left")
            ttk.Label(row, text=keys, foreground=MUTED).pack(side="right")

        def reset():
            for key, value in DEFAULTS.items():
                values[key].set(value)

        def read_draft():
            return {key: value.get() for key, value in values.items()}

        def restore_view():
            self.zoom, self.fit_on_resize = original_zoom, original_fit
            self.draw()
            self.canvas.xview_moveto(original_x)
            self.canvas.yview_moveto(original_y)

        preview_job = None

        def preview():
            nonlocal preview_job
            preview_job = None
            settings = read_draft()
            previous = self.settings
            self.apply_preferences(settings)
            if previous["showAllLinks"] != settings["showAllLinks"] == original["showAllLinks"]:
                self.show_all_links.set(original_show_links)
                self.draw()
            if previous["startupZoom"] != settings["startupZoom"] == original["startupZoom"]:
                restore_view()

        def queue_preview(*_):
            nonlocal preview_job
            if preview_job is None:
                preview_job = dialog.after_idle(preview)

        def close_dialog():
            if preview_job is not None:
                dialog.after_cancel(preview_job)
            dialog.destroy()

        def cancel(_event=None):
            close_dialog()
            self.settings = original
            self.show_all_links.set(original_show_links)
            restore_view()

        def apply():
            if self.save_preferences(read_draft()):
                close_dialog()
                self.status.set(tr("Preferences saved."))

        for value in values.values():
            value.trace_add("write", queue_preview)
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", cancel)
        ttk.Button(actions, text=tr("Restore defaults"), command=reset).pack(side="left")
        ttk.Button(actions, text=tr("Save preferences"), style="Accent.TButton", command=apply).pack(side="right")
        ttk.Button(actions, text=tr("Cancel"), command=cancel).pack(side="right", padx=6)

    def can_replace(self):
        self.flush()
        if not self.dirty:
            return True
        choice = messagebox.askyesnocancel(tr("Save"), tr("Save changes to the current design?"), parent=self.root)
        return choice is False or (choice is True and self.save())

    def load(self, design, status, path=None):
        self.design = validate(design)
        self.path = path
        self.project_name.set(design["name"])
        self.selection = None
        self.selected_nodes.clear()
        self.show_all_links.set(self.settings["showAllLinks"])
        self.agent_filter.set("")
        self.dirty = False
        self.saved_design = deepcopy(self.design)
        self.undo_history.clear()
        self.cancel_link()
        self.status.set(status)
        self.refresh()
        self.reset_canvas_view(self.settings["startupZoom"])

    def new(self):
        if self.can_replace():
            self.load(new_design(), tr("Created a new design."))

    def import_config(self):
        if not self.can_replace():
            return
        path = filedialog.askopenfilename(
            title=tr("Import OpenClaw configuration"), filetypes=[(tr("OpenClaw JSON"), "*.json")],
            initialdir=str(CONFIG.parent) if CONFIG.is_file() else None,
            initialfile=CONFIG.name, parent=self.root,
        )
        if path:
            try:
                self.load(import_openclaw(path), f"Imported {path}")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                messagebox.showerror(tr("Import error"), str(error), parent=self.root)

    def open(self):
        if not self.can_replace():
            return
        path = filedialog.askopenfilename(filetypes=[(tr("Agent design"), "*.json")], parent=self.root)
        if path:
            try:
                self.load(load_design_file(path), f"Opened {path}", Path(path))
            except (OSError, ValueError) as error:
                messagebox.showerror(tr("Open error"), str(error), parent=self.root)

    def save(self):
        self.flush()
        path = self.path or filedialog.asksaveasfilename(
            defaultextension=".json", initialfile="agent-design.json", filetypes=[(tr("Agent design"), "*.json")], parent=self.root,
        )
        if not path:
            return False
        try:
            save_design(Path(path), self.design)
            self.path = Path(path)
            self.dirty = False
            self.saved_design = deepcopy(self.design)
            self.status.set(f"Saved {path}")
            self.refresh()
            return True
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Save error"), str(error), parent=self.root)
            return False

    def export(self):
        self.flush()
        parent = filedialog.askdirectory(title=tr("Choose a location for the export folder"), parent=self.root)
        if not parent:
            return
        name = simpledialog.askstring(tr("Export"), tr("New folder name (lowercase letters, digits, and hyphens)."),
                                      initialvalue="research-agent-design", parent=self.root)
        if not name:
            return
        if not IDENTIFIER.fullmatch(name):
            messagebox.showerror(tr("Folder name"), tr("Use lowercase letters, digits, and hyphens."), parent=self.root)
            return
        destination = Path(parent) / name
        try:
            export_design(self.design, destination)
            self.status.set(f"Exported to {destination}. Start with README_Codex_ClaudeCode.md.")
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Export error"), str(error), parent=self.root)

    def compare_design(self):
        path = filedialog.askopenfilename(
            title=tr("Choose the earlier Studio design"),
            filetypes=[(tr("Studio designs"), "*.json"), (tr("All files"), "*.*")],
            parent=self.root,
            initialdir=str(self.path.parent) if self.path else None,
        )
        if not path:
            return
        try:
            before = load_design_file(path)
            self.flush()
            report = compare(before, validate(self.design))
        except (OSError, ValueError) as error:
            messagebox.showerror(tr("Comparison failed"), str(error), parent=self.root)
            return
        self.show_comparison(report, Path(path).name)

    def show_comparison(self, report, baseline):
        dialog, panel = self.dialog(tr("Compare designs"), "740x530")
        dialog.minsize(540, 390)
        ttk.Label(panel, text=tr("Design impact"), font=(self.ui_font, 17, "bold")).pack(anchor="w")
        ttk.Label(panel, text=f"{baseline} → current design", foreground=MUTED,
                  wraplength=500).pack(anchor="w", pady=(2, 5))
        ttk.Label(panel, text=tr("Paths and folder permissions computed from the design."),
                  foreground=MUTED).pack(anchor="w", pady=(0, 10))
        ttk.Button(panel, text=tr("Close"), command=dialog.destroy).pack(side="bottom", anchor="e", pady=(9, 0))
        tabs = ttk.Notebook(panel)
        tabs.pack(fill="both", expand=True)
        routes, folders, structure = [], [], []
        for key, label in (("connections_added", tr("Added")), ("connections_removed", tr("Removed"))):
            for edge in report[key]:
                routes.append(f"{label} {edge['type']} · {edge['source']} → {edge['target']}")
        for change in report["connection_data_changed"]:
            routes.append(f"Data contract updated · {change['source']} → {change['target']} · {', '.join(change['fields'])}")
        for key, label in (("newly_reachable", tr("Can now reach")), ("no_longer_reachable", tr("Can no longer reach"))):
            for change in report[key]:
                path = " → ".join(change.get("path", []))
                suffix = f" via {path}" if path else ""
                routes.append(f"{change['origin_type'].title()} {change['source']} · {label} {change['target']}{suffix}")
        for change in report["resource_access_changed"]:
            old, new = change["before"], change["after"]
            reason = new.get("source", tr("Agent or folder removed"))
            folders.append(f"{change['agent']} · {change['resource']}\n"
                           f"    {ACCESS_MODES[old['mode']]} → {ACCESS_MODES[new['mode']]} · {reason}")
        for kind, changes in report["structure"].items():
            for operation in ("added", "removed"):
                if changes[operation]:
                    structure.append(f"{kind.title()} {operation} · " + ", ".join(changes[operation]))
            for change in changes["modified"]:
                line = f"{kind.title()} · {change['id']} · {change['field']}"
                if "before" in change:
                    if change["field"] == "inherit_access":
                        old_label = tr("Inherited") if change["before"] else tr("Independent")
                        new_label = tr("Inherited") if change["after"] else tr("Independent")
                        line += f"\n    {old_label} → {new_label}"
                    else:
                        line += f"\n    {change['before'] or '—'} → {change['after'] or '—'}"
                else:
                    line += " updated"
                structure.append(line)
        for label, lines in ((tr("Connections"), routes), (tr("Folder access"), folders), (tr("Structure"), structure)):
            tab = ttk.Frame(tabs, padding=10)
            tabs.add(tab, text=f"{label} ({len(lines)})")
            text = tk.Text(tab, height=12, width=55, wrap="word", font=(self.ui_font, 10),
                           bg=WELL, fg=INK, selectbackground=SELECTED, selectforeground=INK, relief="flat", padx=12, pady=8)
            scrollbar = ttk.Scrollbar(tab, orient="vertical", command=text.yview)
            scrollbar.pack(side="right", fill="y")
            text.configure(yscrollcommand=scrollbar.set)
            text.pack(fill="both", expand=True)
            text.insert("1.0", "\n\n".join(lines) if lines else tr("No changes in this section."))
            text.configure(state="disabled")

    def close(self):
        if self.can_replace():
            self.root.destroy()


if __name__ == "__main__":
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise SystemExit(f"Cannot start Tk ({error}). For terminal use, run python3 studio_cli.py --help.")
    if "--smoke-test" in sys.argv:
        root.withdraw()
    studio = Studio(root, auto_import="--smoke-test" not in sys.argv)
    if "--smoke-test" in sys.argv:
        root.update_idletasks()
        sample = load_design_file(Path(__file__).parent / "examples" / "task-review.json")
        sample["channels"] = new_design()["channels"]
        sample["connections"] = []
        studio.load(sample, "Smoke test")
        studio.select(("agent", "search-planner"))
        assert "role" in studio.fields
        studio.start_link()
        studio.pick_agent("evidence-reviewer")
        assert studio.selection[0] == "link" and "input" in studio.fields
        studio.select(("channel", "telegram"))
        assert "account" in studio.fields
        studio.select(("channel", "whatsapp"))
        studio.start_link()
        studio.pick_agent("search-planner")
        assert simulate(studio.design, "whatsapp", ["evidence-reviewer"])[0]
        root.destroy()
        print("GUI smoke test passed")
    else:
        root.mainloop()
