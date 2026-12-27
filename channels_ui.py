"""Παράθυρο «Κανάλια»: κατηγορίες αριστερά, κανάλια της κατηγορίας δεξιά.

Κάθε αλλαγή αποθηκεύεται αμέσως και (μέσω on_change) στέλνεται στις TV.
"""

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import channels as store
import ui_widgets as ui
from i18n import t

ALL = object()  # «Όλα τα κανάλια» στη λίστα κατηγοριών


class ChannelsWindow:
    def __init__(self, root: tk.Tk, on_change, on_play, icon: str | None = None):
        self.on_change = on_change  # on_change(data): μετά από κάθε αλλαγή
        self.on_play = on_play      # on_play(channel): «Παίξε στην TV»
        self.data = store.load()
        self.checked: dict[str, bool] = {}  # url -> απαντά (έλεγχος link)
        self.view: list[int] = []  # δείκτες των καναλιών που φαίνονται δεξιά

        self.win = tk.Toplevel(root)
        self.win.title(t("ch_window_title"))
        self.win.configure(bg=ui.BG)
        self.win.geometry("940x580")
        self.win.minsize(760, 420)
        if icon:
            try:
                self.win.iconbitmap(icon)
            except tk.TclError:
                pass
        self._style()
        self._build()
        self._refresh_categories(select=0)

    # ---------- εμφάνιση ----------

    def _style(self):
        style = ttk.Style(self.win)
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
                        rowheight=26, borderwidth=0, font=ui.FONT,
                        bordercolor=ui.SURFACE, lightcolor=ui.SURFACE, darkcolor=ui.SURFACE)
        style.configure("Ch.Treeview.Heading", background=ui.RAISED, foreground=ui.MUTED, relief="flat",
                        font=ui.FONT_SMALL, bordercolor=ui.SURFACE, lightcolor=ui.RAISED, darkcolor=ui.RAISED,
                        padding=(4, 3))
        style.map("Ch.Treeview", background=[("selected", ui.ACCENT)], foreground=[("selected", "#ffffff")])
        style.map("Ch.Treeview.Heading", background=[("active", ui.LINE)])

    def _build(self):
        top = tk.Frame(self.win, bg=ui.BG)
        top.pack(fill="x", padx=16, pady=(14, 10))
        tk.Label(top, text=t("ch_window_title"), bg=ui.BG, fg=ui.TEXT, font=ui.FONT_TITLE).pack(side="left")
        for text, command in ((t("ch_check"), self.check_links), (t("ch_export"), self.export_m3u),
                              (t("ch_import_url"), self.import_url), (t("ch_import_file"), self.import_file)):
            ui.FlatButton(top, text, command, kind="ghost").pack(side="right", padx=(6, 0))

        body = tk.Frame(self.win, bg=ui.BG)
        body.pack(fill="both", expand=True, padx=16)

        # κατηγορίες
        left = tk.Frame(body, bg=ui.SURFACE, padx=10, pady=10, width=270)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text=t("ch_categories"), bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL,
                 anchor="w").pack(fill="x")
        self.cat_list = tk.Listbox(left, bg=ui.BG, fg=ui.TEXT, selectbackground=ui.ACCENT,
                                   selectforeground="#ffffff", relief="flat", highlightthickness=0,
                                   font=ui.FONT, activestyle="none", exportselection=False)
        self.cat_list.pack(fill="both", expand=True, pady=(6, 8))
        self.cat_list.bind("<<ListboxSelect>>", lambda e: self._refresh_channels())
        self.cat_list.bind("<Double-Button-1>", lambda e: self.rename_category())
        row = tk.Frame(left, bg=ui.SURFACE)
        row.pack(fill="x")
        ui.FlatButton(row, t("ch_add"), self.add_category, padx=8).pack(side="left")
        ui.FlatButton(row, "✎", self.rename_category, padx=9).pack(side="left", padx=(4, 0))
        ui.FlatButton(row, "✕", self.delete_category, padx=8).pack(side="left", padx=(4, 0))
        ui.FlatButton(row, "▼", lambda: self.move_category(1), padx=7).pack(side="right")
        ui.FlatButton(row, "▲", lambda: self.move_category(-1), padx=7).pack(side="right", padx=(0, 4))

        # κανάλια
        right = tk.Frame(body, bg=ui.SURFACE, padx=10, pady=10)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.ch_title = tk.Label(right, bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w")
        self.ch_title.pack(fill="x")
        tree_frame = tk.Frame(right, bg=ui.SURFACE)
        tree_frame.pack(fill="both", expand=True, pady=(6, 8))
        columns = ("n", "fav", "name", "category", "check")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", style="Ch.Treeview",
                                 selectmode="extended")
        for column, title, width, stretch in (("n", "#", 46, False), ("fav", "★", 30, False),
                                              ("name", t("ch_col_name"), 260, True),
                                              ("category", t("ch_col_category"), 150, False),
                                              ("check", t("ch_col_check"), 80, False)):
            self.tree.heading(column, text=title, anchor="w")
            self.tree.column(column, width=width, stretch=stretch, anchor="w")
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview,
                               style="Ch.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<Double-Button-1>", lambda e: self.edit_channel())
        self.tree.bind("<Return>", lambda e: self.edit_channel())
        self.tree.bind("<Delete>", lambda e: self.delete_channels())

        row = tk.Frame(right, bg=ui.SURFACE)
        row.pack(fill="x")
        ui.FlatButton(row, t("ch_add_channel"), self.add_channel, kind="primary").pack(side="left")
        ui.FlatButton(row, t("ch_edit"), self.edit_channel).pack(side="left", padx=(6, 0))
        ui.FlatButton(row, "✕", self.delete_channels, padx=8).pack(side="left", padx=(6, 0))
        ui.FlatButton(row, "★", self.toggle_fav, padx=8).pack(side="left", padx=(6, 0))
        ui.FlatButton(row, "▲", lambda: self.move_channel(-1), padx=7).pack(side="left", padx=(6, 0))
        ui.FlatButton(row, "▼", lambda: self.move_channel(1), padx=7).pack(side="left", padx=(4, 0))
        ui.FlatButton(row, t("ch_play"), self.play_selected).pack(side="right")

        self.status = tk.Label(self.win, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w")
        self.status.pack(fill="x", padx=16, pady=(8, 10))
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
        return self.data["categories"][selection[0] - 1]

    def _refresh_categories(self, select: int | None = None):
        if select is None:
            selection = self.cat_list.curselection()
            select = selection[0] if selection else 0
        self.cat_list.delete(0, "end")
        self.cat_list.insert("end", t("ch_all", n=len(self.data["channels"])))
        for name in self.data["categories"]:
            count = sum(1 for c in self.data["channels"] if c["category"] == name)
            self.cat_list.insert("end", f"{name}  ({count})")
        select = max(0, min(select, self.cat_list.size() - 1))
        self.cat_list.selection_set(select)
        self.cat_list.see(select)
        self._refresh_channels()

    def _refresh_channels(self, select_indices: list[int] | None = None):
        category = self._current_category()
        self.view = [i for i, c in enumerate(self.data["channels"]) if category is ALL or c["category"] == category]
        self.ch_title.configure(text=t("ch_all_title") if category is ALL else category)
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

    # ---------- κατηγορίες ----------

    def add_category(self):
        name = simpledialog.askstring(t("ch_add_category_title"), t("ch_category_name"), parent=self.win)
        name = (name or "").strip()
        if not name or name in self.data["categories"]:
            return
        self.data["categories"].append(name)
        self.data = store.save(self.data)
        self._refresh_categories(select=len(self.data["categories"]))
        self.on_change(self.data)

    def rename_category(self):
        old = self._current_category()
        if old is ALL:
            return
        name = simpledialog.askstring(t("ch_rename_category_title"), t("ch_category_name"), initialvalue=old,
                                      parent=self.win)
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
        if name is ALL:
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

    def add_channel(self):
        category = self._current_category()
        channel = ChannelDialog(self.win, self.data["categories"],
                                {"category": "" if category is ALL else category}).result
        if not channel:
            return
        self._ensure_category(channel["category"])
        self.data["channels"].append(channel)
        self._changed([len(self.data["channels"]) - 1], categories_changed=True)

    def edit_channel(self):
        selected = self._selected()
        if len(selected) != 1:
            return
        i = selected[0]
        channel = ChannelDialog(self.win, self.data["categories"], self.data["channels"][i]).result
        if not channel:
            return
        self._ensure_category(channel["category"])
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

    def _import(self, text: str):
        category = self._current_category()
        found = store.parse_m3u(text, "" if category is ALL else category)
        if not found:
            messagebox.showwarning(t("ch_window_title"), t("ch_import_none"), parent=self.win)
            return
        known = {c["url"] for c in self.data["channels"]}
        new = [c for c in found if c["url"] not in known]
        self.data["channels"] += new
        for c in new:
            self._ensure_category(c["category"])
        self._changed(categories_changed=True)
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
        self._import(text)

    def import_url(self):
        url = simpledialog.askstring(t("ch_import_url"), t("ch_import_url_prompt"), parent=self.win)
        url = (url or "").strip()
        if not url:
            return
        self._update_status(t("ch_downloading"))

        def work():
            try:
                text = store.fetch_text(url)
            except Exception as exc:
                self.win.after(0, lambda: messagebox.showerror(t("ch_window_title"),
                                                               t("ch_download_failed", error=exc), parent=self.win))
                return
            self.win.after(0, lambda: self._import(text))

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

        def one(c):
            ok = store.check_url(c["url"], c["user_agent"], c["referer"])
            with lock:
                results[c["url"]] = ok

        def work():
            threads = [threading.Thread(target=one, args=(c,), daemon=True) for c in targets]
            for i in range(0, len(threads), 16):
                batch = threads[i:i + 16]
                for th in batch:
                    th.start()
                for th in batch:
                    th.join(12)
            self.win.after(0, done)

        def done():
            if not self.win.winfo_exists():
                return
            self.checked.update(results)
            self._refresh_channels(self._selected())
            dead = sum(1 for ok in results.values() if not ok)
            self._update_status(t("ch_check_done", ok=len(results) - dead, dead=dead))

        threading.Thread(target=work, daemon=True).start()


class ChannelDialog:
    """Προσθήκη / επεξεργασία καναλιού. result: το κανάλι ή None."""

    def __init__(self, parent, categories: list[str], channel: dict):
        self.result = None
        win = self.win = tk.Toplevel(parent)
        win.title(t("ch_edit_title") if channel.get("url") else t("ch_add_channel"))
        win.configure(bg=ui.BG, padx=18, pady=14)
        win.transient(parent)
        win.resizable(True, False)
        self.vars = {}
        fields = (("name", t("ch_field_name")), ("url", t("ch_field_url")), ("category", t("ch_field_category")),
                  ("logo", t("ch_field_logo")), ("user_agent", t("ch_field_user_agent")),
                  ("referer", t("ch_field_referer")))
        for row, (key, label) in enumerate(fields):
            tk.Label(win, text=label, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w").grid(
                row=row * 2, column=0, sticky="w", pady=(6 if row else 0, 2))
            var = tk.StringVar(value=channel.get(key, ""))
            self.vars[key] = var
            if key == "category":
                widget = ttk.Combobox(win, textvariable=var, values=categories, font=ui.FONT)
            else:
                widget = tk.Entry(win, textvariable=var, bg=ui.SURFACE, fg=ui.TEXT, insertbackground=ui.TEXT,
                                  relief="flat", font=ui.FONT, highlightthickness=1, highlightbackground=ui.LINE,
                                  highlightcolor=ui.ACCENT)
            widget.grid(row=row * 2 + 1, column=0, sticky="ew", ipady=4)
            if key == "name":
                widget.focus_set()
        tk.Label(win, text=t("ch_optional_hint"), bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL, anchor="w").grid(
            row=len(fields) * 2, column=0, sticky="w", pady=(8, 0))
        self.fav = tk.BooleanVar(value=bool(channel.get("fav")))
        tk.Checkbutton(win, text=t("ch_field_fav"), variable=self.fav, bg=ui.BG, fg=ui.TEXT, selectcolor=ui.SURFACE,
                       activebackground=ui.BG, activeforeground=ui.TEXT, font=ui.FONT).grid(
            row=len(fields) * 2 + 1, column=0, sticky="w", pady=(6, 0))
        buttons = tk.Frame(win, bg=ui.BG)
        buttons.grid(row=len(fields) * 2 + 2, column=0, sticky="e", pady=(12, 0))
        ui.FlatButton(buttons, t("cancel"), win.destroy).pack(side="right")
        ui.FlatButton(buttons, t("save"), self._ok, kind="primary").pack(side="right", padx=(0, 8))
        win.columnconfigure(0, weight=1, minsize=460)
        win.bind("<Return>", lambda e: self._ok())
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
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
