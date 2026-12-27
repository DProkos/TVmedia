"""Παράθυρο «Κανάλια»: κατηγορίες αριστερά, κανάλια της κατηγορίας δεξιά.

Κάθε αλλαγή αποθηκεύεται αμέσως και (μέσω on_change) στέλνεται στις TV.
"""

import os
import threading
import urllib.parse
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import channels as store
import ui_widgets as ui
from i18n import t

ALL = object()  # «Όλα τα κανάλια» στη λίστα κατηγοριών
OFFLINE = object()  # «⚠ Εκτός λειτουργίας»: όσα δεν απάντησαν στον έλεγχο (δεν φαίνονται στις TV)


def _set_icon(win, icon: str | None):
    if icon:
        try:
            win.iconbitmap(icon)
        except tk.TclError:
            pass


def _center(win, parent):
    win.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_width()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_height()) // 3
    win.geometry(f"+{max(0, x)}+{max(0, y)}")


def _entry(parent, var, enable_clipboard=None, width=None) -> tk.Entry:
    entry = tk.Entry(parent, textvariable=var, bg=ui.SURFACE, fg=ui.TEXT, insertbackground=ui.TEXT,
                     relief="flat", font=ui.FONT, highlightthickness=1, highlightbackground=ui.LINE,
                     highlightcolor=ui.ACCENT, selectbackground=ui.ACCENT, **({"width": width} if width else {}))
    if enable_clipboard:
        enable_clipboard(entry)  # δεξί κλικ + Ctrl+C/V/X/A και με ελληνικό πληκτρολόγιο
    return entry


def ask_text(parent, title: str, prompt: str, initial: str = "", icon: str | None = None,
             enable_clipboard=None, paste_button: bool = False) -> str | None:
    """Σκούρο παράθυρο με ένα πεδίο κειμένου (αντί για το simpledialog του Tk). None = Άκυρο."""
    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg=ui.BG, padx=ui.px(18), pady=ui.px(14))
    win.transient(parent)
    win.resizable(True, False)
    _set_icon(win, icon)
    result = {"value": None}
    var = tk.StringVar(value=initial)
    tk.Label(win, text=prompt, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w").grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, ui.px(4)))
    entry = _entry(win, var, enable_clipboard, width=56)
    entry.grid(row=1, column=0, sticky="ew", ipady=ui.px(5))
    if paste_button:
        def paste():
            try:
                text = win.clipboard_get().strip()
            except tk.TclError:
                return
            var.set(text)
            entry.icursor("end")
        ui.FlatButton(win, t("paste_btn"), paste).grid(row=1, column=1, padx=(ui.px(8), 0), sticky="ns")

    def ok(_event=None):
        result["value"] = var.get().strip()
        win.destroy()

    buttons = tk.Frame(win, bg=ui.BG)
    buttons.grid(row=2, column=0, columnspan=2, sticky="e", pady=(ui.px(14), 0))
    ui.FlatButton(buttons, t("cancel"), win.destroy).pack(side="right")
    ui.FlatButton(buttons, "OK", ok, kind="primary", padx=18).pack(side="right", padx=(0, ui.px(8)))
    win.columnconfigure(0, weight=1)
    win.bind("<Return>", ok)
    win.bind("<Escape>", lambda e: win.destroy())
    _center(win, parent)
    entry.focus_set()
    entry.select_range(0, "end")
    win.grab_set()
    parent.wait_window(win)
    return result["value"]


def setup_tree_style(win):
    """Σκούρο στυλ «Ch.Treeview» (και scrollbar) για τις λίστες καναλιών και video club."""
    style = ttk.Style(win)
    # Το θέμα των Windows αγνοεί τα χρώματα του Treeview: παίρνουμε το πεδίο και τις
    # επικεφαλίδες από το «clam», μόνο για αυτή τη λίστα (οι υπόλοιπες δεν αλλάζουν).
    if "Ch.field" not in style.element_names():
        for name, source in (("Ch.field", "field"), ("Ch.heading", "Treeheading.cell"),
                             ("Ch.trough", "Vertical.Scrollbar.trough"),
                             ("Ch.thumb", "Vertical.Scrollbar.thumb")):
            try:
                style.element_create(name, "from", "clam", source)
            except tk.TclError:
                pass
    style.layout("Ch.Treeview", [("Ch.field", {"sticky": "nswe", "border": "0", "children": [
        ("Treeview.padding", {"sticky": "nswe", "children": [("Treeview.treearea", {"sticky": "nswe"})]})]})])
    style.layout("Ch.Treeview.Heading", [("Ch.heading", {"sticky": "nswe"}), ("Treeheading.padding", {
        "sticky": "nswe", "children": [("Treeheading.text", {"sticky": "we"})]})])
    style.layout("Ch.Vertical.TScrollbar", [("Ch.trough", {"sticky": "ns", "children": [
        ("Ch.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Ch.Vertical.TScrollbar", troughcolor=ui.SURFACE, background=ui.RAISED,
                    bordercolor=ui.SURFACE, lightcolor=ui.RAISED, darkcolor=ui.RAISED, gripcount=0)
    style.map("Ch.Vertical.TScrollbar", background=[("active", ui.LINE)])
    style.configure("Ch.Treeview", background=ui.SURFACE, fieldbackground=ui.SURFACE, foreground=ui.TEXT,
                    rowheight=ui.px(28), borderwidth=0, font=ui.FONT,
                    bordercolor=ui.SURFACE, lightcolor=ui.SURFACE, darkcolor=ui.SURFACE)
    style.configure("Ch.Treeview.Heading", background=ui.RAISED, foreground=ui.MUTED, relief="flat",
                    font=ui.FONT_SMALL, bordercolor=ui.SURFACE, lightcolor=ui.RAISED, darkcolor=ui.RAISED,
                    padding=(ui.px(6), ui.px(5)))
    style.map("Ch.Treeview", background=[("selected", ui.ACCENT)], foreground=[("selected", "#ffffff")])
    style.map("Ch.Treeview.Heading", background=[("active", ui.LINE)])


class ChannelsWindow:
    def __init__(self, root: tk.Tk, on_change, on_play, icon: str | None = None, enable_clipboard=None):
        self.on_change = on_change  # on_change(data): μετά από κάθε αλλαγή
        self.on_play = on_play      # on_play(channel): «Παίξε στην TV»
        self.icon = icon
        self.enable_clipboard = enable_clipboard
        self.data = store.load()
        self.checked: dict[str, bool] = {}  # url -> απαντά (έλεγχος link)
        self.view: list[int] = []  # δείκτες των καναλιών που φαίνονται δεξιά

        self.win = tk.Toplevel(root)
        self.win.title(t("ch_window_title"))
        self.win.configure(bg=ui.BG)
        self.win.geometry(f"{ui.px(1040)}x{ui.px(620)}")
        self.win.minsize(ui.px(720), ui.px(440))
        _set_icon(self.win, icon)
        self._style()
        self._build()
        self._refresh_categories(select=0)

    # ---------- εμφάνιση ----------

    def _style(self):
        setup_tree_style(self.win)

    def _build(self):
        top = tk.Frame(self.win, bg=ui.BG)
        top.pack(fill="x", padx=ui.px(16), pady=(ui.px(14), ui.px(10)))
        tk.Label(top, text=t("ch_window_title"), bg=ui.BG, fg=ui.TEXT, font=ui.FONT_TITLE).pack(side="left", anchor="n")
        tools = ui.FlowRow(top, gap=4)
        tools.pack(side="left", fill="x", expand=True, padx=(ui.px(16), 0))
        for text, command in ((t("ch_import_file"), self.import_file), (t("ch_import_url"), self.import_url),
                              (t("ch_export"), self.export_m3u), (t("ch_check"), self.check_links),
                              (t("ch_dedupe"), self.remove_duplicates), (t("ch_clear"), self.clear_all)):
            tools.add(ui.FlatButton(tools, text, command, kind="ghost"))

        body = tk.Frame(self.win, bg=ui.BG)
        body.pack(fill="both", expand=True, padx=ui.px(16))

        # κατηγορίες
        left = tk.Frame(body, bg=ui.SURFACE, padx=ui.px(10), pady=ui.px(10), width=ui.px(250))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text=t("ch_categories"), bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL,
                 anchor="w").pack(fill="x")
        self.cat_list = tk.Listbox(left, bg=ui.BG, fg=ui.TEXT, selectbackground=ui.ACCENT,
                                   selectforeground="#ffffff", relief="flat", highlightthickness=0,
                                   font=ui.FONT, activestyle="none", exportselection=False)
        self.cat_list.pack(fill="both", expand=True, pady=(ui.px(6), ui.px(8)))
        self.cat_list.bind("<<ListboxSelect>>", lambda e: self._refresh_channels())
        self.cat_list.bind("<Double-Button-1>", lambda e: self.rename_category())
        row = tk.Frame(left, bg=ui.SURFACE)
        row.pack(fill="x", side="bottom", before=self.cat_list)
        ui.FlatButton(row, t("ch_add"), self.add_category, padx=8).pack(side="left")
        ui.FlatButton(row, "✎", self.rename_category, padx=9).pack(side="left", padx=(ui.px(4), 0))
        ui.FlatButton(row, "✕", self.delete_category, padx=8).pack(side="left", padx=(ui.px(4), 0))
        ui.FlatButton(row, "▼", lambda: self.move_category(1), padx=7).pack(side="right")
        ui.FlatButton(row, "▲", lambda: self.move_category(-1), padx=7).pack(side="right", padx=(0, ui.px(4)))

        # κανάλια
        right = tk.Frame(body, bg=ui.SURFACE, padx=ui.px(10), pady=ui.px(10))
        right.pack(side="left", fill="both", expand=True, padx=(ui.px(10), 0))
        self.ch_title = tk.Label(right, bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w")
        self.ch_title.pack(fill="x")
        tree_frame = tk.Frame(right, bg=ui.SURFACE)
        tree_frame.pack(fill="both", expand=True, pady=(ui.px(6), ui.px(8)))
        columns = ("n", "fav", "name", "category", "check")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", style="Ch.Treeview",
                                 selectmode="extended")
        for column, title, width, stretch in (("n", "#", 46, False), ("fav", "★", 30, False),
                                              ("name", t("ch_col_name"), 140, True),
                                              ("category", t("ch_col_category"), 130, False),
                                              ("check", t("ch_col_check"), 80, False)):
            self.tree.heading(column, text=title, anchor="w")
            self.tree.column(column, width=ui.px(width), minwidth=ui.px(min(width, 40)), stretch=stretch, anchor="w")
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview,
                               style="Ch.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")  # πρώτη: δεν χάνεται όταν στενεύει το παράθυρο
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-Button-1>", lambda e: self.edit_channel())
        self.tree.bind("<Return>", lambda e: self.edit_channel())
        # Πληκτρολόγιο (Ctrl+C/X/V/A, Delete) και δεξί κλικ: δες _bind_keys.
        self.tree.bind("<Button-1>", lambda e: self.tree.focus_set(), add="+")
        self.cat_list.bind("<Button-1>", lambda e: self.cat_list.focus_set(), add="+")
        self.tree.bind("<Button-3>", self._tree_menu)
        self._bind_keys()

        row = tk.Frame(right, bg=ui.SURFACE)
        row.pack(fill="x", side="bottom", before=tree_frame)
        ui.FlatButton(row, t("ch_play"), self.play_selected).pack(side="right", anchor="s", padx=(ui.px(8), 0))
        actions = ui.FlowRow(row, bg=ui.SURFACE, gap=6, anchor="w")
        actions.pack(side="left", fill="x", expand=True)
        actions.add(ui.FlatButton(actions, t("ch_add_channel"), self.add_channel, kind="primary"),
                    ui.FlatButton(actions, t("ch_edit"), self.edit_channel),
                    ui.FlatButton(actions, "✕", self.delete_channels, padx=8),
                    ui.FlatButton(actions, "★", self.toggle_fav, padx=8),
                    ui.FlatButton(actions, "▲", lambda: self.move_channel(-1), padx=7),
                    ui.FlatButton(actions, "▼", lambda: self.move_channel(1), padx=7))

        self.status = ui.ElidedLabel(self.win, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL)
        self.status.pack(fill="x", side="bottom", before=body, padx=ui.px(16), pady=(ui.px(8), ui.px(10)))
        self._update_status()

    def _update_status(self, extra: str = ""):
        text = t("ch_count", n=len(self.data["channels"]), c=len(self.data["categories"]))
        self.status.configure(text=f"{text}  ·  {t('ch_auto_sent')}" + (f"  ·  {extra}" if extra else ""))

    def set_status(self, extra: str):
        """Από το app (π.χ. «Στάλθηκε σε 2 TV»). Στο UI thread."""
        if self.win.winfo_exists():
            self._update_status(extra)

    def _current_category(self):
        selection = self.cat_list.curselection()
        if not selection or selection[0] == 0:
            return ALL
        index = selection[0] - 1
        if index >= len(self.data["categories"]):
            return OFFLINE
        return self.data["categories"][index]

    def _offline_count(self) -> int:
        return sum(1 for c in self.data["channels"] if c.get("offline"))

    def _shown_in(self, c: dict, category) -> bool:
        if category is OFFLINE:
            return bool(c.get("offline"))
        if c.get("offline"):
            return False
        return category is ALL or c["category"] == category

    def _refresh_categories(self, select: int | None = None):
        if select is None:
            selection = self.cat_list.curselection()
            select = selection[0] if selection else 0
        self.cat_list.delete(0, "end")
        working = [c for c in self.data["channels"] if not c.get("offline")]
        self.cat_list.insert("end", t("ch_all", n=len(working)))
        for name in self.data["categories"]:
            count = sum(1 for c in working if c["category"] == name)
            self.cat_list.insert("end", f"{name}  ({count})")
        offline = self._offline_count()
        if offline:
            self.cat_list.insert("end", t("ch_offline_category", n=offline))
            self.cat_list.itemconfigure("end", foreground=ui.AMBER)
        select = max(0, min(select, self.cat_list.size() - 1))
        self.cat_list.selection_set(select)
        self.cat_list.see(select)
        self._refresh_channels()

    def _refresh_channels(self, select_indices: list[int] | None = None):
        category = self._current_category()
        self.view = [i for i, c in enumerate(self.data["channels"]) if self._shown_in(c, category)]
        self.ch_title.configure(text=t("ch_all_title") if category is ALL else
                                t("ch_offline_title") if category is OFFLINE else category)
        self.tree.delete(*self.tree.get_children())
        for i in self.view:
            c = self.data["channels"][i]
            check = {True: "✓", False: "✗"}.get(self.checked.get(c["url"]), "")
            self.tree.insert("", "end", iid=str(i), values=(i + 1, "★" if c["fav"] else "", c["name"],
                                                             c["category"] or "—", check))
        for i in select_indices or []:
            if self.tree.exists(str(i)):
                self.tree.selection_add(str(i))
                self.tree.see(str(i))

    def _selected(self) -> list[int]:
        return sorted(int(iid) for iid in self.tree.selection())

    def _changed(self, select_indices: list[int] | None = None, categories_changed: bool = False):
        self.data = store.save(self.data)
        if categories_changed:
            self._refresh_categories()
        else:
            # οι αριθμοί στη λίστα κατηγοριών
            selection = self.cat_list.curselection()
            self._refresh_categories(select=selection[0] if selection else 0)
        if select_indices is not None:
            self._refresh_channels(select_indices)
        self._update_status()
        self.on_change(self.data)

    # ---------- πληκτρολόγιο / πρόχειρο ----------
    # Ctrl+C αντιγραφή (και ως M3U στο πρόχειρο), Ctrl+X αποκοπή (μετακίνηση με Ctrl+V σε
    # άλλη κατηγορία), Ctrl+V επικόλληση στην κατηγορία που φαίνεται, Ctrl+A όλα, Delete σβήσιμο.
    # Τα shortcuts πιάνονται από το keycode, για να δουλεύουν και με ελληνικό πληκτρολόγιο.

    def _bind_keys(self):
        self._clip: list[dict] = []
        self._clip_text = ""
        self._clip_cut = False
        actions = {67: self.copy_channels, 88: self.cut_channels, 86: self.paste_channels, 65: self.select_all}

        def typing() -> bool:
            return isinstance(self.win.focus_get(), (tk.Entry, ttk.Entry, tk.Text))

        def on_ctrl(event):
            action = actions.get(event.keycode)
            if action is None or typing():
                return None
            action()
            return "break"

        def on_delete(_event):
            if typing():
                return None
            if self.win.focus_get() is self.cat_list:
                self.delete_category()
            else:
                self.delete_channels()
            return "break"

        self.win.bind("<Control-KeyPress>", on_ctrl)
        self.win.bind("<Delete>", on_delete)

    def _tree_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row and row not in self.tree.selection():
            self.tree.selection_set(row)
        self.tree.focus_set()
        menu = tk.Menu(self.win, tearoff=0)
        has = bool(self.tree.selection())
        menu.add_command(label=t("ch_menu_copy"), accelerator="Ctrl+C", command=self.copy_channels,
                         state="normal" if has else "disabled")
        menu.add_command(label=t("ch_menu_cut"), accelerator="Ctrl+X", command=self.cut_channels,
                         state="normal" if has else "disabled")
        menu.add_command(label=t("ch_menu_paste"), accelerator="Ctrl+V", command=self.paste_channels)
        menu.add_separator()
        menu.add_command(label=t("ch_menu_select_all"), accelerator="Ctrl+A", command=self.select_all)
        menu.add_command(label=t("ch_menu_delete"), accelerator="Delete", command=self.delete_channels,
                         state="normal" if has else "disabled")
        menu.tk_popup(event.x_root, event.y_root)

    def select_all(self):
        if self.win.focus_get() is self.cat_list:
            return
        self.tree.selection_set(self.tree.get_children())
        self.tree.focus_set()

    def _put_clipboard(self, cut: bool) -> int:
        selected = self._selected()
        if not selected:
            return 0
        self._clip = [dict(self.data["channels"][i]) for i in selected]
        self._clip_cut = cut
        self._clip_text = store.to_m3u({"categories": [], "channels": self._clip})
        self.win.clipboard_clear()
        self.win.clipboard_append(self._clip_text)
        return len(selected)

    def copy_channels(self):
        n = self._put_clipboard(cut=False)
        if n:
            self._update_status(t("ch_copied", n=n))

    def cut_channels(self):
        n = self._put_clipboard(cut=True)
        if n:
            self._update_status(t("ch_cut", n=n))

    def paste_channels(self):
        target = self._current_category()
        category = target if isinstance(target, str) else None
        try:
            text = self.win.clipboard_get()
        except tk.TclError:
            text = ""
        ours = bool(self._clip) and text == self._clip_text
        if ours and self._clip_cut:  # μετακίνηση στην κατηγορία που φαίνεται
            if category is None:
                self._update_status(t("ch_paste_pick_category"))
                return
            keys = {(c["name"], c["url"], c["category"]) for c in self._clip}
            moved = [i for i, c in enumerate(self.data["channels"])
                     if (c["name"], c["url"], c["category"]) in keys]
            for i in moved:
                self.data["channels"][i]["category"] = category
            self._clip, self._clip_text, self._clip_cut = [], "", False
            self.win.clipboard_clear()
            self._changed(moved)
            self._update_status(t("ch_moved", n=len(moved), name=category))
            return
        found = [dict(c) for c in self._clip] if ours else store.parse_m3u(text)
        if not found:
            self._update_status(t("ch_paste_none"))
            return
        if category is not None:
            for c in found:
                c["category"] = category
        if ours:  # αντίγραφα: όχι δεύτερη φορά στην ίδια κατηγορία
            there = {(c["url"], c["category"]) for c in self.data["channels"]}
            new = [c for c in found if (c["url"], c["category"]) not in there]
        else:  # από αλλού (π.χ. γραμμές M3U ή links): όχι όσα υπάρχουν ήδη
            new = store.without_duplicates(found, self.data["channels"])
        start = len(self.data["channels"])
        self.data["channels"] += [store.clean_channel(c) or c for c in new]
        for c in new:
            self._ensure_category(c["category"])
        self._changed(list(range(start, start + len(new))), categories_changed=True)
        self._update_status(t("ch_pasted", n=len(new), skipped=len(found) - len(new)))

    def _ask(self, title: str, prompt: str, initial: str = "", paste_button: bool = False) -> str | None:
        return ask_text(self.win, title, prompt, initial, icon=self.icon, enable_clipboard=self.enable_clipboard,
                        paste_button=paste_button)

    # ---------- κατηγορίες ----------

    def add_category(self):
        name = self._ask(t("ch_add_category_title"), t("ch_category_name"))
        name = (name or "").strip()
        if not name or name in self.data["categories"]:
            return
        self.data["categories"].append(name)
        self.data = store.save(self.data)
        self._refresh_categories(select=len(self.data["categories"]))
        self.on_change(self.data)

    def rename_category(self):
        old = self._current_category()
        if old is ALL or old is OFFLINE:
            return
        name = self._ask(t("ch_rename_category_title"), t("ch_category_name"), initial=old)
        name = (name or "").strip()
        if not name or name == old:
            return
        if name in self.data["categories"]:
            messagebox.showwarning(t("ch_window_title"), t("ch_category_exists"), parent=self.win)
            return
        self.data["categories"][self.data["categories"].index(old)] = name
        for c in self.data["channels"]:
            if c["category"] == old:
                c["category"] = name
        self._changed()

    def delete_category(self):
        name = self._current_category()
        if name is ALL:
            return
        if name is OFFLINE:  # σβήνει όλα τα κανάλια εκτός λειτουργίας
            count = self._offline_count()
            if count and messagebox.askyesno(t("ch_window_title"), t("ch_delete_offline_q", n=count), parent=self.win):
                self.data["channels"] = [c for c in self.data["channels"] if not c.get("offline")]
                self.data = store.save(self.data)
                self._refresh_categories(select=0)
                self._update_status()
                self.on_change(self.data)
            return
        count = sum(1 for c in self.data["channels"] if c["category"] == name)
        if count:
            answer = messagebox.askyesnocancel(t("ch_window_title"), t("ch_delete_category_q", name=name, n=count),
                                               parent=self.win)
            if answer is None:
                return
            if answer:  # και τα κανάλια
                self.data["channels"] = [c for c in self.data["channels"] if c["category"] != name]
            else:
                for c in self.data["channels"]:
                    if c["category"] == name:
                        c["category"] = ""
        self.data["categories"].remove(name)
        self.data = store.save(self.data)
        self._refresh_categories(select=0)
        self._update_status()
        self.on_change(self.data)

    def move_category(self, delta: int):
        name = self._current_category()
        if name is ALL or name is OFFLINE:
            return
        cats = self.data["categories"]
        i = cats.index(name)
        j = i + delta
        if not 0 <= j < len(cats):
            return
        cats[i], cats[j] = cats[j], cats[i]
        self.data = store.save(self.data)
        self._refresh_categories(select=j + 1)
        self.on_change(self.data)

    # ---------- κανάλια ----------

    def add_channel(self, url: str = "", name: str = ""):
        category = self._current_category()
        channel = ChannelDialog(self.win, self.data["categories"], self.icon, self.enable_clipboard,
                                {"category": "" if category is ALL or category is OFFLINE else category},
                                prefill={"url": url, "name": name}).result
        if not channel:
            return
        if self._name_taken(channel["name"]):
            messagebox.showwarning(t("ch_window_title"), t("ch_name_exists", name=channel["name"]), parent=self.win)
            return
        self._ensure_category(channel["category"])
        self.data["channels"].append(channel)
        self._changed([len(self.data["channels"]) - 1], categories_changed=True)

    def _name_taken(self, name: str, skip: int | None = None) -> bool:
        key = store.name_key(name)
        return any(store.name_key(c["name"]) == key for i, c in enumerate(self.data["channels"]) if i != skip)

    def clear_all(self):
        """Σβήνει όλα τα κανάλια και τις κατηγορίες (π.χ. για να μπει νέα λίστα)."""
        if not self.data["channels"] and not self.data["categories"]:
            return
        if not messagebox.askyesno(t("ch_window_title"), t("ch_clear_q", n=len(self.data["channels"])),
                                   icon="warning", parent=self.win):
            return
        self.data = store.save(store.empty())
        self.checked.clear()
        self._refresh_categories(select=0)
        self._update_status()
        self.on_change(self.data)

    def remove_duplicates(self):
        before = len(self.data["channels"])
        self.data["channels"] = store.without_duplicates(self.data["channels"])
        removed = before - len(self.data["channels"])
        if removed:
            self._changed([], categories_changed=True)
        messagebox.showinfo(t("ch_window_title"), t("ch_dedupe_done", n=removed) if removed else t("ch_dedupe_none"),
                            parent=self.win)

    def edit_channel(self):
        selected = self._selected()
        if len(selected) != 1:
            return
        i = selected[0]
        channel = ChannelDialog(self.win, self.data["categories"], self.icon, self.enable_clipboard, self.data["channels"][i]).result
        if not channel:
            return
        if self._name_taken(channel["name"], skip=i):
            messagebox.showwarning(t("ch_window_title"), t("ch_name_exists", name=channel["name"]), parent=self.win)
            return
        self._ensure_category(channel["category"])
        old = self.data["channels"][i]
        # Νέο link: βγαίνει από τα «εκτός λειτουργίας» (ξαναελέγχεται με τον επόμενο έλεγχο).
        channel["offline"] = old.get("offline", False) and channel["url"] == old["url"]
        self.data["channels"][i] = channel
        self._changed([i], categories_changed=True)

    def _ensure_category(self, name: str):
        if name and name not in self.data["categories"]:
            self.data["categories"].append(name)

    def delete_channels(self):
        selected = self._selected()
        if not selected:
            return
        if len(selected) > 1 and not messagebox.askyesno(t("ch_window_title"), t("ch_delete_q", n=len(selected)),
                                                         parent=self.win):
            return
        for i in reversed(selected):
            del self.data["channels"][i]
        self._changed([])

    def toggle_fav(self):
        selected = self._selected()
        if not selected:
            return
        value = not all(self.data["channels"][i]["fav"] for i in selected)
        for i in selected:
            self.data["channels"][i]["fav"] = value
        self._changed(selected)

    def move_channel(self, delta: int):
        """Ανεβοκατεβάζει το κανάλι μέσα στη λίστα που φαίνεται (αλλάζει και ο αριθμός του)."""
        selected = self._selected()
        if len(selected) != 1:
            return
        position = self.view.index(selected[0])
        other = position + delta
        if not 0 <= other < len(self.view):
            return
        a, b = self.view[position], self.view[other]
        chans = self.data["channels"]
        chans[a], chans[b] = chans[b], chans[a]
        self._changed([b])

    def play_selected(self):
        selected = self._selected()
        if selected:
            self.on_play(self.data["channels"][selected[0]])

    # ---------- M3U ----------

    def _import(self, text: str, source: str = ""):
        found = store.parse_m3u(text)
        if not found:
            messagebox.showwarning(t("ch_window_title"), t("ch_import_html") if store.looks_like_html(text)
                                   else t("ch_import_none"), parent=self.win)
            return
        current = self._current_category()
        dialog = ImportDialog(self.win, found, self.data["categories"],
                              current if isinstance(current, str) else "", source,
                              self.icon, self.enable_clipboard)
        choice = dialog.result
        if choice is None:
            return
        target = choice["category"]
        if choice["mode"] == "one":
            found = [{**c, "category": target} for c in found]
        else:  # με τις κατηγορίες της λίστας· όσα δεν έχουν, στην κατηγορία που γράφτηκε
            found = [c if c["category"] else {**c, "category": target} for c in found]
        new = store.without_duplicates(found, self.data["channels"] if choice["skip_existing"] else [])
        self.data["channels"] += new
        if choice["mode"] == "one" and target:
            self._ensure_category(target)
        for c in new:
            self._ensure_category(c["category"])
        self._changed(categories_changed=True)
        if choice["mode"] == "one" and target in self.data["categories"]:
            # δείχνει την κατηγορία όπου μπήκαν (μετά το «Όλα τα κανάλια»)
            self._refresh_categories(select=self.data["categories"].index(target) + 1)
        messagebox.showinfo(t("ch_window_title"), t("ch_imported", n=len(new), skipped=len(found) - len(new)),
                            parent=self.win)

    def import_file(self):
        path = filedialog.askopenfilename(parent=self.win, title=t("ch_import_file"),
                                          filetypes=[("M3U", "*.m3u *.m3u8"), (t("all_files"), "*.*")])
        if not path:
            return
        with open(path, "rb") as f:
            raw = f.read()
        for encoding in ("utf-8-sig", "cp1253"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", "replace")
        self._import(text, os.path.splitext(os.path.basename(path))[0])

    def import_url(self):
        url = self._ask(t("ch_import_url"), t("ch_import_url_prompt"), paste_button=True)
        url = (url or "").strip()
        if not url:
            return
        self._update_status(t("ch_downloading"))

        def failed(message: str):
            self._update_status()
            if urllib.parse.urlsplit(url).path.lower().endswith((".m3u8", ".mpd", ".ts", ".mp4")):
                # μοιάζει με κανάλι (πολλά δεν απαντούν χωρίς Referer): μπαίνει κι έτσι
                self.add_channel(url=url, name=_channel_name_from_url(url))
                return
            messagebox.showerror(t("ch_window_title"), t("ch_download_failed", error=message), parent=self.win)

        def downloaded(kind: str, text: str):
            self._update_status()
            if kind == "stream":  # link ενός καναλιού: το παράθυρο «Νέο κανάλι» συμπληρωμένο
                self.add_channel(url=url, name=_channel_name_from_url(url))
            else:
                self._import(text, _name_from_url(url))

        def work():
            try:
                kind, text = store.fetch_link(url)
            except Exception as exc:
                # (το exc δεν υπάρχει πια όταν τρέξει το after: κρατάμε το μήνυμα)
                message = str(exc) or type(exc).__name__
                self.win.after(0, lambda: failed(message))
                return
            self.win.after(0, lambda: downloaded(kind, text))

        threading.Thread(target=work, daemon=True).start()

    def export_m3u(self):
        path = filedialog.asksaveasfilename(parent=self.win, title=t("ch_export"), defaultextension=".m3u",
                                            initialfile="TVmedia.m3u", filetypes=[("M3U", "*.m3u")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(store.to_m3u(self.data))

    def check_links(self):
        """Ελέγχει (παράλληλα) ποια κανάλια της λίστας που φαίνεται απαντούν."""
        targets = [self.data["channels"][i] for i in self.view]
        if not targets:
            return
        self._update_status(t("ch_checking", n=len(targets)))
        results: dict[str, bool] = {}
        lock = threading.Lock()

        total = len(targets)
        progress = {"done": 0}

        def one(c):
            ok = store.check_url(c["url"], c["user_agent"], c["referer"])
            with lock:
                if ok is not None:  # None: δεν ελέγχεται (rtmp, udp…): μένει όπως είναι
                    results[c["url"]] = ok
                progress["done"] += 1
                count = progress["done"]
            if count % 5 == 0 or count == total:
                self.win.after(0, lambda: self.win.winfo_exists() and
                               self._update_status(t("ch_checking_progress", done=count, n=total)))

        def work():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=12) as pool:
                list(pool.map(one, targets))  # περιμένει όλα (κάθε έλεγχος έχει δικό του όριο χρόνου)
            self.win.after(0, done)

        def done():
            if not self.win.winfo_exists():
                return
            self.checked.update(results)
            # Όσα δεν απάντησαν πάνε στα «εκτός λειτουργίας» (κρατούν την κατηγορία τους)·
            # όσα απάντησαν ξανά, γυρίζουν πίσω.
            dead = back = 0
            for c in self.data["channels"]:
                ok = results.get(c["url"])
                if ok is None:
                    continue
                if not ok and not c.get("offline"):
                    c["offline"] = True
                    dead += 1
                elif ok and c.get("offline"):
                    c["offline"] = False
                    back += 1
            if dead or back:
                self._changed(categories_changed=True)
            else:
                self._refresh_channels(self._selected())
            failed = sum(1 for ok in results.values() if not ok)
            self._update_status(t("ch_check_done", ok=len(results) - failed, dead=failed))
            if dead or back:
                messagebox.showinfo(t("ch_window_title"), t("ch_check_moved", dead=dead, back=back), parent=self.win)

        threading.Thread(target=work, daemon=True).start()


def _name_from_url(url: str) -> str:
    """Προτεινόμενο όνομα κατηγορίας από το link μιας λίστας (όνομα αρχείου ή site)."""
    parts = urllib.parse.urlsplit(url)
    stem = os.path.splitext(os.path.basename(parts.path))[0]
    if stem and stem.lower() not in ("playlist", "index", "list", "get", "tv", "iptv", "channels"):
        return stem.replace("_", " ").replace("-", " ").strip()[:40]
    return (parts.hostname or "").removeprefix("www.")[:40]


class ImportDialog:
    """Πού μπαίνουν τα κανάλια μιας λίστας: στις κατηγορίες της λίστας ή όλα σε μία
    (υπάρχουσα ή καινούργια). result: {mode, category, skip_existing} ή None."""

    def __init__(self, parent, found: list[dict], categories: list[str], current: str, source: str,
                 icon, enable_clipboard):
        self.result = None
        groups = []
        for c in found:
            if c["category"] and c["category"] not in groups:
                groups.append(c["category"])
        win = self.win = tk.Toplevel(parent)
        win.title(t("ch_import_title"))
        win.configure(bg=ui.BG, padx=ui.px(20), pady=ui.px(16))
        win.transient(parent)
        win.resizable(True, False)
        _set_icon(win, icon)
        summary = t("ch_import_found", n=len(found), groups=len(groups)) if groups else \
            t("ch_import_found_nogroups", n=len(found))
        tk.Label(win, text=summary, bg=ui.BG, fg=ui.TEXT, font=ui.FONT_BOLD, anchor="w").grid(
            row=0, column=0, sticky="w")
        if groups:
            preview = ", ".join(groups[:6]) + (" …" if len(groups) > 6 else "")
            tk.Label(win, text=preview, bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL, anchor="w", justify="left",
                     wraplength=ui.px(460)).grid(row=1, column=0, sticky="w", pady=(ui.px(2), 0))
        self.mode = tk.StringVar(value="groups" if groups else "one")
        keep = ui.radio(win, t("ch_import_keep_groups"), self.mode, "groups", command=self._update)
        keep.grid(row=2, column=0, sticky="w", pady=(ui.px(12), 0))
        if not groups:
            keep.configure(state="disabled")
        ui.radio(win, t("ch_import_one_category"), self.mode, "one", command=self._update).grid(row=3, column=0, sticky="w", pady=(ui.px(4), 0))
        self.category = tk.StringVar(value=current or source)
        self.combo = ttk.Combobox(win, textvariable=self.category, values=categories, font=ui.FONT)
        if enable_clipboard:
            enable_clipboard(self.combo)
        self.combo.grid(row=4, column=0, sticky="ew", padx=(ui.px(26), 0), pady=(ui.px(4), 0), ipady=ui.px(3))
        self.hint = tk.Label(win, bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL, anchor="w", justify="left",
                             wraplength=ui.px(460))
        self.hint.grid(row=5, column=0, sticky="w", padx=(ui.px(26), 0), pady=(ui.px(3), 0))
        self.skip = tk.BooleanVar(value=True)
        ui.check(win, t("ch_import_skip_existing"), self.skip).grid(
            row=6, column=0, sticky="w", pady=(ui.px(12), 0))
        buttons = tk.Frame(win, bg=ui.BG)
        buttons.grid(row=7, column=0, sticky="e", pady=(ui.px(14), 0))
        ui.FlatButton(buttons, t("cancel"), win.destroy).pack(side="right")
        ui.FlatButton(buttons, t("ch_import_btn"), self._ok, kind="primary").pack(side="right", padx=(0, ui.px(8)))
        win.columnconfigure(0, weight=1, minsize=ui.px(480))
        self.categories = categories
        self.category.trace_add("write", lambda *_: self._update())
        self._update()
        win.bind("<Return>", lambda e: self._ok())
        win.bind("<Escape>", lambda e: win.destroy())
        _center(win, parent)
        win.grab_set()
        if self.mode.get() == "one":
            self.combo.focus_set()
            self.combo.select_range(0, "end")
        parent.wait_window(win)

    def _update(self):
        name = self.category.get().strip()
        if self.mode.get() == "groups":
            text = t("ch_import_hint_groups")
        elif not name:
            text = t("ch_import_hint_empty")
        elif name in self.categories:
            text = t("ch_import_hint_existing", name=name)
        else:
            text = t("ch_import_hint_new", name=name)
        self.hint.configure(text=text)

    def _ok(self):
        name = self.category.get().strip()[:80]
        if self.mode.get() == "one" and not name:
            messagebox.showwarning(t("ch_import_title"), t("ch_import_need_category"), parent=self.win)
            return
        self.result = {"mode": self.mode.get(), "category": name, "skip_existing": self.skip.get()}
        self.win.destroy()


def _channel_name_from_url(url: str) -> str:
    """Προτεινόμενο όνομα καναλιού από το link του (το όνομα του αρχείου ή ο φάκελος πριν)."""
    parts = urllib.parse.urlsplit(url)
    generic = {"index", "playlist", "master", "chunklist", "live", "stream", "mono", "manifest", "video",
               "hls", "tracks-v1a1", "main", "out", "u", "v1", "1", "0"}
    for piece in reversed([p for p in parts.path.split("/") if p]):
        stem = urllib.parse.unquote(os.path.splitext(piece)[0])
        if stem.lower() not in generic and not stem.isdigit() and len(stem) > 1:
            return stem.replace("_", " ").replace("-", " ").strip()[:40]
    return (parts.hostname or "").removeprefix("www.")[:40]


class ChannelDialog:
    """Προσθήκη / επεξεργασία καναλιού. result: το κανάλι ή None."""

    def __init__(self, parent, categories: list[str], icon, enable_clipboard, channel: dict,
                 prefill: dict | None = None):
        """prefill: τιμές για νέο κανάλι (π.χ. από «Εισαγωγή από link» με link ενός καναλιού)."""
        self.result = None
        editing = bool(channel.get("url"))
        channel = {**channel, **{k: v for k, v in (prefill or {}).items() if v}}
        win = self.win = tk.Toplevel(parent)
        win.title(t("ch_edit_title") if editing else t("ch_add_channel"))
        win.configure(bg=ui.BG, padx=ui.px(18), pady=ui.px(14))
        win.transient(parent)
        win.resizable(True, False)
        _set_icon(win, icon)
        self.vars = {}
        fields = (("name", t("ch_field_name")), ("url", t("ch_field_url")), ("category", t("ch_field_category")),
                  ("logo", t("ch_field_logo")), ("user_agent", t("ch_field_user_agent")),
                  ("referer", t("ch_field_referer")))
        for row, (key, label) in enumerate(fields):
            tk.Label(win, text=label, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w").grid(
                row=row * 2, column=0, sticky="w", pady=(6 if row else 0, ui.px(2)))
            var = tk.StringVar(value=channel.get(key, ""))
            self.vars[key] = var
            if key == "category":
                widget = ttk.Combobox(win, textvariable=var, values=categories, font=ui.FONT)
                if enable_clipboard:
                    enable_clipboard(widget)
            else:
                widget = _entry(win, var, enable_clipboard)
            widget.grid(row=row * 2 + 1, column=0, sticky="ew", ipady=ui.px(4))
            if key == "name":
                widget.focus_set()
        tk.Label(win, text=t("ch_optional_hint"), bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL, anchor="w").grid(
            row=len(fields) * 2, column=0, sticky="w", pady=(ui.px(8), 0))
        self.fav = tk.BooleanVar(value=bool(channel.get("fav")))
        ui.check(win, t("ch_field_fav"), self.fav).grid(
            row=len(fields) * 2 + 1, column=0, sticky="w", pady=(ui.px(6), 0))
        buttons = tk.Frame(win, bg=ui.BG)
        buttons.grid(row=len(fields) * 2 + 2, column=0, sticky="e", pady=(ui.px(12), 0))
        ui.FlatButton(buttons, t("cancel"), win.destroy).pack(side="right")
        ui.FlatButton(buttons, t("save"), self._ok, kind="primary").pack(side="right", padx=(0, ui.px(8)))
        win.columnconfigure(0, weight=1, minsize=ui.px(460))
        win.bind("<Return>", lambda e: self._ok())
        win.bind("<Escape>", lambda e: win.destroy())
        _center(win, parent)
        win.grab_set()
        parent.wait_window(win)

    def _ok(self):
        values = {key: var.get().strip() for key, var in self.vars.items()}
        values["fav"] = self.fav.get()
        if not values["name"] or not values["url"]:
            messagebox.showwarning(t("ch_window_title"), t("ch_need_name_url"), parent=self.win)
            return
        if not values["url"].lower().startswith(("http://", "https://")):
            messagebox.showwarning(t("ch_window_title"), t("ch_bad_url"), parent=self.win)
            return
        self.result = store.clean_channel(values)
        self.win.destroy()
