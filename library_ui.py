"""Παράθυρο «Video club»: φάκελοι, κλειδί TMDB, σάρωση και διόρθωση αντιστοιχίσεων."""

import os
import threading
import urllib.parse
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import channels
import library
import ui_widgets as ui
from channels_ui import _center, _entry, _set_icon, setup_tree_style
from i18n import t

TMDB_KEY_URL = "https://www.themoviedb.org/settings/api"


class LibraryWindow:
    def __init__(self, root, get_config, set_config, on_scan, language: str, icon: str | None = None,
                 enable_clipboard=None, on_change=None):
        """get_config() -> dict, set_config(**values), on_scan(force: bool): ζητά σάρωση από το app
        (το app καλεί μετά show_library/set_status). on_change(data): άλλαξαν οι ταινίες από το
        internet (σβήσιμο, έλεγχος link): το app τις στέλνει στις TV."""
        self.on_change = on_change or (lambda data: None)
        self.get_config = get_config
        self.set_config = set_config
        self.on_scan = on_scan
        self.language = language
        self.icon = icon
        self.enable_clipboard = enable_clipboard
        self.items: list[dict] = []

        self.win = tk.Toplevel(root)
        self.win.title(t("lib_window_title"))
        self.win.configure(bg=ui.BG)
        self.win.geometry(f"{ui.px(1000)}x{ui.px(660)}")
        self.win.minsize(ui.px(680), ui.px(500))
        _set_icon(self.win, icon)
        self._build()
        self.show_library(library.load())

    def _build(self):
        top = tk.Frame(self.win, bg=ui.BG)
        top.pack(fill="x", padx=ui.px(16), pady=(ui.px(14), ui.px(10)))
        tk.Label(top, text=t("lib_window_title"), bg=ui.BG, fg=ui.TEXT, font=ui.FONT_TITLE).pack(side="left", anchor="n")
        tools = ui.FlowRow(top, gap=6)
        tools.pack(side="left", fill="x", expand=True, padx=(ui.px(16), 0))
        self.scan_btn = ui.FlatButton(tools, t("lib_scan"), lambda: self.on_scan(False), kind="primary")
        tools.add(ui.FlatButton(tools, t("lib_export"), self._export, kind="ghost"),
                  ui.FlatButton(tools, t("lib_import"), self._import, kind="ghost"),
                  ui.FlatButton(tools, t("lib_rescan"), self._rescan_all, kind="ghost"),
                  self.scan_btn)

        # ρυθμίσεις: κλειδί TMDB + φάκελοι
        settings = tk.Frame(self.win, bg=ui.SURFACE, padx=ui.px(12), pady=ui.px(10))
        settings.pack(fill="x", padx=ui.px(16))
        tk.Label(settings, text=t("lib_key_label"), bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL,
                 anchor="w").grid(row=0, column=0, sticky="w")
        key_row = tk.Frame(settings, bg=ui.SURFACE)
        key_row.grid(row=1, column=0, sticky="ew", pady=(ui.px(3), ui.px(8)))
        self.key_var = tk.StringVar(value=self.get_config().get("tmdb_key", ""))
        key_entry = _entry(key_row, self.key_var, self.enable_clipboard)
        key_entry.pack(side="left", fill="x", expand=True, ipady=ui.px(4))
        ui.FlatButton(key_row, t("lib_key_save"), self._save_key).pack(side="left", padx=(ui.px(6), 0))
        ui.FlatButton(key_row, t("lib_key_get"), lambda: webbrowser.open(TMDB_KEY_URL),
                      kind="ghost").pack(side="left", padx=(ui.px(6), 0))

        tk.Label(settings, text=t("lib_folders_label"), bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL,
                 anchor="w").grid(row=2, column=0, sticky="w")
        folder_row = tk.Frame(settings, bg=ui.SURFACE)
        folder_row.grid(row=3, column=0, sticky="ew", pady=(ui.px(3), 0))
        self.folder_list = tk.Listbox(folder_row, height=3, bg=ui.BG, fg=ui.TEXT, selectbackground=ui.ACCENT,
                                      relief="flat", highlightthickness=0, font=ui.FONT, activestyle="none")
        self.folder_list.pack(side="left", fill="x", expand=True)
        buttons = tk.Frame(folder_row, bg=ui.SURFACE)
        buttons.pack(side="left", padx=(ui.px(6), 0), fill="y")
        ui.FlatButton(buttons, t("lib_add_folder"), self._add_folder).pack(fill="x")
        ui.FlatButton(buttons, t("lib_remove_folder"), self._remove_folder).pack(fill="x", pady=(ui.px(4), 0))
        settings.columnconfigure(0, weight=1)
        self._show_folders()

        # βιβλιοθήκη
        body = tk.Frame(self.win, bg=ui.SURFACE, padx=ui.px(10), pady=ui.px(10))
        body.pack(fill="both", expand=True, padx=ui.px(16), pady=(ui.px(10), 0))
        head = tk.Frame(body, bg=ui.SURFACE)
        head.pack(fill="x")
        # Αριστερά το πλήθος (κόβεται με «…» αν χρειαστεί), δεξιά τα εργαλεία (σε δεύτερη γραμμή αν δεν χωράνε).
        head_tools = ui.FlowRow(head, bg=ui.SURFACE, gap=4)
        head_tools.pack(side="right")
        self.count_label = ui.ElidedLabel(head, bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL)
        self.count_label.pack(side="left", fill="x", expand=True, anchor="n", pady=(ui.px(3), 0))
        self.only_unmatched = tk.BooleanVar(value=False)
        self.check_btn = ui.FlatButton(head_tools, t("lib_web_check"), self._check_web, kind="ghost",
                                       font=ui.FONT_SMALL, padx=8, pady=2)
        head_tools.add(ui.check(head_tools, t("lib_only_unmatched"), self.only_unmatched, bg=ui.SURFACE,
                                command=self._fill, fg=ui.MUTED, font=ui.FONT_SMALL),
                       self.check_btn,
                       ui.FlatButton(head_tools, t("lib_web_delete"), self._delete_web, kind="ghost",
                                     font=ui.FONT_SMALL, padx=8, pady=2),
                       ui.FlatButton(head_tools, t("lib_fix"), self._fix_match, kind="ghost", font=ui.FONT_SMALL,
                                     padx=8, pady=2))

        frame = tk.Frame(body, bg=ui.SURFACE)
        frame.pack(fill="both", expand=True, pady=(ui.px(6), 0))
        columns = ("ok", "title", "year", "kind", "file")
        self.tree = ttk.Treeview(frame, columns=columns, show="headings", style="Ch.Treeview", selectmode="extended")
        for column, title, width, stretch in (("ok", "", 30, False), ("title", t("lib_col_title"), 160, True),
                                              ("year", t("lib_col_year"), 60, False),
                                              ("kind", t("lib_col_kind"), 110, False),
                                              ("file", t("lib_col_file"), 140, True)):
            self.tree.heading(column, text=title, anchor="w")
            self.tree.column(column, width=ui.px(width), minwidth=ui.px(min(width, 40)), stretch=stretch, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview, style="Ch.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")  # πρώτη: δεν χάνεται όταν στενεύει το παράθυρο
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-Button-1>", lambda e: self._fix_match())
        self.tree.bind("<Delete>", lambda e: self._delete_web())
        self.tree.bind("<Button-1>", lambda e: self.tree.focus_set(), add="+")

        bottom = tk.Frame(self.win, bg=ui.BG)
        bottom.pack(fill="x", side="bottom", before=body, padx=ui.px(16), pady=(ui.px(8), ui.px(10)))
        # Η σημείωση του TMDB πάντα ολόκληρη (το ζητάει το TMDB)· η κατάσταση παίρνει ό,τι μένει.
        tk.Label(bottom, text="This product uses the TMDB API but is not endorsed or certified by TMDB.",
                 bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL).pack(side="right")
        self.status = ui.ElidedLabel(bottom, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL)
        self.status.pack(side="left", fill="x", expand=True, padx=(0, ui.px(12)))

        setup_tree_style(self.win)

    # ---------- ρυθμίσεις ----------

    def _save_key(self):
        key = self.key_var.get().strip()
        self.set_status(t("lib_key_checking"))

        def work():
            try:
                ok = library.Tmdb(key, self.language).check() if key else True
                error = None
            except library.TmdbError as exc:
                ok, error = False, str(exc)

            def done():
                if not self.win.winfo_exists():
                    return
                if ok:
                    self.set_config(tmdb_key=key)
                    self.set_status(t("lib_key_ok") if key else "")
                    self.on_scan(False)
                else:
                    self.set_status(t("lib_key_bad") if error == "invalid_key" else t("lib_tmdb_error", error=error))

            self.win.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    def _folders(self) -> list[str]:
        return list(self.get_config().get("library_folders", []))

    def _show_folders(self):
        self.folder_list.delete(0, "end")
        folders = self._folders()
        for folder in folders:
            self.folder_list.insert("end", folder)
        if not folders:
            self.folder_list.insert("end", t("lib_no_folders"))

    def _add_folder(self):
        folder = filedialog.askdirectory(parent=self.win, title=t("lib_add_folder"))
        if not folder:
            return
        folder = os.path.normpath(folder)
        folders = self._folders()
        if folder not in folders:
            folders.append(folder)
            self.set_config(library_folders=folders)
            self._show_folders()
            self.on_scan(False)

    def _remove_folder(self):
        selection = self.folder_list.curselection()
        folders = self._folders()
        if not selection or selection[0] >= len(folders):
            return
        del folders[selection[0]]
        self.set_config(library_folders=folders)
        self._show_folders()
        self.on_scan(False)

    def _rescan_all(self):
        if messagebox.askyesno(t("lib_window_title"), t("lib_rescan_q"), parent=self.win):
            self.on_scan(True)

    # ---------- εμφάνιση ----------

    def set_status(self, text: str):
        if self.win.winfo_exists():
            self.status.configure(text=text)

    def set_scanning(self, scanning: bool):
        if self.win.winfo_exists():
            self.scan_btn.state(["disabled"] if scanning else ["!disabled"])

    def show_library(self, data: dict):
        if not self.win.winfo_exists():
            return
        self.items = sorted(list(data.get("items", {}).values()) + list(data.get("web", {}).values()),
                            key=lambda i: (i.get("series") or i.get("title") or "").casefold() +
                            f"{i.get('season', 0):03d}{i.get('episode', 0):04d}")
        self._by_key = {i["path"]: i for i in self.items}
        self._fill()

    def _fill(self):
        self.tree.delete(*self.tree.get_children())
        movies = sum(1 for i in self.items if i["type"] == "movie")
        series = len({i.get("series_id") for i in self.items if i["type"] == "episode"})
        unmatched = sum(1 for i in self.items if not i.get("matched"))
        self.count_label.configure(text=t("lib_count", movies=movies, series=series,
                                          episodes=len(self.items) - movies, unmatched=unmatched))
        for item in self.items:
            if self.only_unmatched.get() and item.get("matched"):
                continue
            if item["type"] == "episode":
                kind = f"S{item['season']:02d}E{item['episode']:02d}"
                title = f"{item.get('series', item['title'])}" + (f" · {item['episode_title']}"
                                                                  if item.get("episode_title") else "")
            else:
                kind, title = t("lib_movie"), item["title"]
            if item.get("url"):  # από το internet: το site (⚠ = δεν παίζει, δεν πάει στις TV)
                where = "🌐 " + (urllib.parse.urlsplit(item["url"]).hostname or "")
                mark = "⚠" if item.get("offline") else ("✓" if item.get("matched") else "?")
            else:
                where = os.path.basename(item["path"])
                mark = "✓" if item.get("matched") else "?"
            self.tree.insert("", "end", iid=item["path"], values=(mark, title, item.get("year") or "", kind, where))

    # ---------- διόρθωση αντιστοίχισης ----------

    def _fix_match(self):
        selection = self.tree.selection()
        key = self.get_config().get("tmdb_key", "")
        if not selection:
            return
        if not key:
            messagebox.showinfo(t("lib_window_title"), t("lib_need_key"), parent=self.win)
            return
        path = selection[0]
        item = self._by_key.get(path, {})
        if item.get("url"):
            parsed = library.parse_web_title(item.get("source_title", ""), item["url"])
            label = item.get("source_title") or item["url"]
        else:
            parsed, label = library.parse_filename(path), os.path.basename(path)
        MatchDialog(self.win, path, parsed, key, self.language, self.icon, self.enable_clipboard,
                    on_done=lambda data: (self.show_library(data), self.on_change(data)), label=label)

    # ---------- ταινίες από το internet ----------

    def _selected_web(self) -> list[dict]:
        return [self._by_key[k] for k in self.tree.selection() if self._by_key.get(k, {}).get("url")]

    def _delete_web(self):
        items = self._selected_web()
        if not items:
            if self.tree.selection():
                messagebox.showinfo(t("lib_window_title"), t("lib_web_only_delete"), parent=self.win)
            return
        if not messagebox.askyesno(t("lib_window_title"), t("lib_web_delete_q", n=len(items)), parent=self.win):
            return
        data = library.remove_web([i["path"] for i in items])
        self.show_library(data)
        self.on_change(data)

    # ---------- εξαγωγή / εισαγωγή (μεταφορά σε άλλο PC) ----------

    def _export(self):
        if not library.load()["web"]:
            messagebox.showinfo(t("lib_window_title"), t("lib_web_none"), parent=self.win)
            return
        path = filedialog.asksaveasfilename(parent=self.win, title=t("lib_export"),
                                            initialfile="TVmedia-video-club.json", defaultextension=".json",
                                            filetypes=[(t("lib_export_files"), "*.json")])
        if not path:
            return
        try:
            n = library.export_web(path)
        except OSError as exc:
            messagebox.showerror(t("lib_window_title"), t("lib_export_failed", error=exc), parent=self.win)
            return
        self.set_status(t("lib_exported", n=n, file=os.path.basename(path)))

    def _import(self):
        path = filedialog.askopenfilename(parent=self.win, title=t("lib_import"),
                                          filetypes=[(t("lib_export_files"), "*.json")])
        if not path:
            return
        try:
            data, added, skipped = library.import_web(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror(t("lib_window_title"), t("lib_import_failed", error=exc), parent=self.win)
            return
        self.show_library(data)
        self.on_change(data)
        self.set_status(t("lib_imported", added=added, skipped=skipped))

    def _check_web(self):
        """Ποια link από το internet παίζουν ακόμα (όσα όχι, δεν πάνε στις TV)."""
        targets = self._selected_web() or [i for i in self.items if i.get("url")]
        if not targets:
            self.set_status(t("lib_web_none"))
            return
        self.check_btn.state(["disabled"])
        self.set_status(t("ch_checking", n=len(targets)))

        def one(item):
            ok = channels.check_url(item["url"], item.get("user_agent", ""), item.get("referer", ""))
            return item["path"], ok

        def work():
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = {k: ok for k, ok in pool.map(one, targets) if ok is not None}
            data = library.set_web_offline({k: not ok for k, ok in results.items()})
            self.win.after(0, lambda: done(data, results))

        def done(data, results):
            if not self.win.winfo_exists():
                return
            self.check_btn.state(["!disabled"])
            self.show_library(data)
            self.on_change(data)
            dead = sum(1 for ok in results.values() if not ok)
            self.set_status(t("lib_web_checked", ok=len(results) - dead, dead=dead))

        threading.Thread(target=work, daemon=True).start()


class MatchDialog:
    """Ψάχνεις στο TMDB και διαλέγεις τη σωστή ταινία ή σειρά για ένα αρχείο."""

    def __init__(self, parent, path, parsed, key, language, icon, enable_clipboard, on_done, label=None):
        self.path, self.key, self.language, self.on_done = path, key, language, on_done
        self.results: list[dict] = []
        win = self.win = tk.Toplevel(parent)
        win.title(t("lib_fix_title"))
        win.configure(bg=ui.BG, padx=ui.px(16), pady=ui.px(12))
        win.transient(parent)
        _set_icon(win, icon)
        tk.Label(win, text=(label or os.path.basename(path))[:100], bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL,
                 anchor="w").grid(row=0, column=0, columnspan=3, sticky="w")
        self.query = tk.StringVar(value=parsed["title"] + (f" {parsed['year']}" if parsed.get("year") else ""))
        entry = _entry(win, self.query, enable_clipboard, width=44)
        entry.grid(row=1, column=0, sticky="ew", ipady=ui.px(4), pady=(ui.px(6), 0))
        self.kind = tk.StringVar(value="tv" if parsed["type"] == "episode" else "movie")
        kinds = tk.Frame(win, bg=ui.BG)
        kinds.grid(row=1, column=1, padx=(ui.px(8), 0), pady=(ui.px(6), 0))
        for value, label in (("movie", t("lib_movie")), ("tv", t("lib_series"))):
            ui.radio(kinds, label, self.kind, value).pack(side="left", padx=(0, ui.px(10)))
        ui.FlatButton(win, t("lib_search"), self.search, kind="primary").grid(row=1, column=2, padx=(ui.px(8), 0),
                                                                             pady=(ui.px(6), 0), sticky="ns")
        self.listbox = tk.Listbox(win, height=10, bg=ui.SURFACE, fg=ui.TEXT, selectbackground=ui.ACCENT,
                                  relief="flat", highlightthickness=0, font=ui.FONT, activestyle="none")
        self.listbox.grid(row=2, column=0, columnspan=3, sticky="nsew", pady=(ui.px(10), 0))
        self.listbox.bind("<Double-Button-1>", lambda e: self.choose())
        self.info = tk.Label(win, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w")
        self.info.grid(row=3, column=0, columnspan=3, sticky="w", pady=(ui.px(6), 0))
        buttons = tk.Frame(win, bg=ui.BG)
        buttons.grid(row=4, column=0, columnspan=3, sticky="e", pady=(ui.px(10), 0))
        ui.FlatButton(buttons, t("cancel"), win.destroy).pack(side="right")
        ui.FlatButton(buttons, t("lib_choose"), self.choose, kind="primary").pack(side="right", padx=(0, ui.px(8)))
        win.columnconfigure(0, weight=1)
        win.bind("<Return>", lambda e: self.search())
        win.bind("<Escape>", lambda e: win.destroy())
        _center(win, parent)
        entry.focus_set()
        win.grab_set()
        self.search()

    def search(self):
        text = self.query.get().strip()
        if not text:
            return
        import re
        year_match = re.search(r"\b(19|20)\d{2}$", text)
        year = int(year_match.group(0)) if year_match else None
        title = text[:year_match.start()].strip() if year_match and year_match.start() > 0 else text
        kind = self.kind.get()
        self.info.configure(text=t("lib_searching"))

        def work():
            try:
                results = library.Tmdb(self.key, self.language).search(kind, title, year)
                error = None
            except library.TmdbError as exc:
                results, error = [], str(exc)
            self.win.after(0, lambda: self._show(results, kind, error))

        threading.Thread(target=work, daemon=True).start()

    def _show(self, results, kind, error):
        if not self.win.winfo_exists():
            return
        self.results = results[:20]
        self.result_kind = kind
        self.listbox.delete(0, "end")
        for r in self.results:
            date = r.get("release_date") or r.get("first_air_date") or ""
            name = r.get("title") or r.get("name") or "?"
            original = r.get("original_title") or r.get("original_name") or ""
            extra = f" · {original}" if original and original != name else ""
            self.listbox.insert("end", f"{name} ({date[:4] or '—'}){extra}")
        if self.results:
            self.listbox.selection_set(0)
        self.info.configure(text=t("lib_tmdb_error", error=error) if error else
                            (t("lib_no_results") if not self.results else t("lib_pick_hint")))

    def choose(self):
        selection = self.listbox.curselection()
        if not selection:
            return
        chosen = self.results[selection[0]]
        self.info.configure(text=t("lib_saving"))

        def work():
            try:
                data = library.rematch(self.path, self.result_kind, chosen["id"], self.key, self.language)
            except Exception as exc:  # TmdbError, δίκτυο, αρχείο…
                message = str(exc) or type(exc).__name__  # το exc δεν υπάρχει πια όταν τρέξει το after
                self.win.after(0, lambda: self.win.winfo_exists() and
                               self.info.configure(text=t("lib_tmdb_error", error=message)))
                return

            def done():
                self.on_done(data)
                if self.win.winfo_exists():
                    self.win.destroy()

            self.win.after(0, done)

        threading.Thread(target=work, daemon=True).start()
