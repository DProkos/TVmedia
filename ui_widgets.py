"""
Γραφικά στοιχεία του κύριου παραθύρου του TVmedia (σκούρο θέμα, ίδια χρώματα με
τον TVmedia Player της TV και την επέκταση).

Το κεντρικό στοιχείο είναι η «οθόνη» κάθε τηλεόρασης (TvTile): ένα μικρό σχέδιο
TV που δείχνει τι παίζει εκείνη τη στιγμή, με την πρόοδο στο κάτω άκρο της οθόνης.
"""
import tkinter as tk

BG = "#15202b"
SURFACE = "#1e2b38"
RAISED = "#263a4e"
SCREEN = "#0f1923"
SCREEN_OFF = "#121b24"
LINE = "#2c3e4f"
ACCENT = "#2196f3"
ACCENT_DARK = "#1976d2"
TEXT = "#e8eef2"
MUTED = "#9db4c0"
DIM = "#5b6d7a"
AMBER = "#f2b84b"
DANGER = "#ef6c6c"

FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI Semibold", 10)
FONT_TITLE = ("Segoe UI Semibold", 15)
FONT_BIG = ("Segoe UI Semibold", 11)
FONT_SCREEN = ("Segoe UI Semibold", 11)


def format_time(ms: int | float) -> str:
    seconds = max(0, int(ms // 1000))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


class FlatButton(tk.Label):
    """Επίπεδο κουμπί με hover και εστίαση πληκτρολογίου (Tab + Enter/Space).
    Έχει .state([...]) όπως τα ttk κουμπιά, ώστε ο υπόλοιπος κώδικας να μην αλλάζει."""

    STYLES = {
        "primary": (ACCENT, ACCENT_DARK, "white"),
        "secondary": (RAISED, "#31475d", TEXT),
        "ghost": (BG, SURFACE, MUTED),
        "tile": ("#31475d", "#3b546c", TEXT),
    }

    def __init__(self, parent, text: str, command=None, kind: str = "secondary",
                 font=FONT_BOLD, padx: int = 12, pady: int = 6, **kw):
        self._bg, self._hover, self._fg = self.STYLES[kind]
        super().__init__(parent, text=text, bg=self._bg, fg=self._fg, font=font, padx=padx, pady=pady,
                         cursor="hand2", takefocus=1, highlightthickness=1,
                         highlightbackground=self._bg, highlightcolor=ACCENT, **kw)
        self.command = command
        self.disabled = False
        self.bind("<Enter>", lambda e: self._paint(hover=True))
        self.bind("<Leave>", lambda e: self._paint())
        self.bind("<Button-1>", self._click)
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)

    def set_kind(self, kind: str):
        self._bg, self._hover, self._fg = self.STYLES[kind]
        self.configure(highlightbackground=self._bg)
        self._paint()

    def _paint(self, hover: bool = False):
        if self.disabled:
            self.configure(bg=self._bg, fg=DIM, cursor="arrow")
        else:
            self.configure(bg=self._hover if hover else self._bg, fg=self._fg, cursor="hand2")

    def _click(self, _event=None):
        if not self.disabled and self.command:
            self.command()
        return "break"

    def state(self, states):
        for flag in states:
            if flag == "disabled":
                self.disabled = True
            elif flag == "!disabled":
                self.disabled = False
        self._paint()


class ProgressLine(tk.Canvas):
    """Λεπτή μπάρα προόδου (το ttk.Progressbar δεν παίρνει χρώματα στα Windows)."""

    def __init__(self, parent, **kw):
        super().__init__(parent, height=3, bg=BG, highlightthickness=0, **kw)
        self.value = 0.0
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, percent: float):
        self.value = max(0.0, min(100.0, percent))
        self._draw()

    def _draw(self):
        self.delete("all")
        width = self.winfo_width()
        if self.value > 0:
            self.create_rectangle(0, 0, width * self.value / 100, 3, fill=ACCENT, width=0)


class TvTile(tk.Frame):
    """Μια τηλεόραση: σχέδιο οθόνης με αυτό που παίζει, όνομα, κατάσταση και κουμπιά.

    status: {"kind": "player"|"no_player"|"offline"|"checking", ...στοιχεία από /status}
    """

    SCREEN_H = 112

    def __init__(self, parent, address: str, name: str, texts: dict, on_select, on_toggle, on_stop,
                 on_install, on_adb_info=None):
        super().__init__(parent, bg=SURFACE, padx=10, pady=10, cursor="hand2")
        self.address = address
        self.name = name
        self.texts = texts
        self.status: dict = {"kind": "checking"}
        self.selected = False

        self.canvas = tk.Canvas(self, height=self.SCREEN_H + 10, bg=SURFACE, highlightthickness=0)
        self.canvas.pack(fill="x")
        footer = tk.Frame(self, bg=SURFACE)
        footer.pack(fill="x", pady=(8, 0))
        # Τα κουμπιά πρώτα: κρατάνε πάντα τον χώρο τους, το όνομα μικραίνει.
        self.buttons = tk.Frame(footer, bg=SURFACE)
        self.buttons.pack(side="right")
        info = tk.Frame(footer, bg=SURFACE)
        info.pack(side="left", fill="x", expand=True)
        self.name_label = tk.Label(info, text=name, bg=SURFACE, fg=TEXT, font=FONT_BOLD, anchor="w")
        self.name_label.pack(fill="x")
        state_row = tk.Frame(info, bg=SURFACE)
        state_row.pack(fill="x")
        self.state_label = tk.Label(state_row, text="", bg=SURFACE, fg=MUTED, font=FONT_SMALL, anchor="w")
        self.state_label.pack(side="left")
        # «Χωρίς ADB»: κάποιες λειτουργίες είναι πιο σταθερές με ADB· κλικ = εξήγηση.
        self.adb_badge = tk.Label(state_row, text=texts["no_adb"], bg=SURFACE, fg=AMBER, font=FONT_SMALL,
                                  cursor="hand2")
        self.adb_badge.bind("<Button-1>", lambda e: on_adb_info and on_adb_info(self.address))

        self.toggle_btn = FlatButton(self.buttons, "‖", lambda: on_toggle(self.address), kind="secondary",
                                     font=FONT_BIG, padx=10, pady=2, width=2)
        self.stop_btn = FlatButton(self.buttons, "■", lambda: on_stop(self.address), kind="secondary",
                                   font=FONT_BIG, padx=10, pady=2, width=2)
        self.install_btn = FlatButton(self.buttons, texts["install"], lambda: on_install(self.address),
                                      kind="secondary", font=FONT_SMALL, padx=8, pady=3)

        for widget in (self, self.canvas, footer, info, self.name_label, self.state_label):
            widget.bind("<Button-1>", lambda e: on_select(self.address))
        self.canvas.bind("<Configure>", lambda e: self._draw())
        self.update_status(self.status)

    # ---------- κατάσταση ----------
    def set_selected(self, selected: bool):
        self.selected = selected
        bg = RAISED if selected else SURFACE
        for widget in (self, self.canvas, self.name_label, self.state_label, self.buttons, self.adb_badge,
                       self.state_label.master, self.name_label.master, self.name_label.master.master):
            widget.configure(bg=bg)
        for button in (self.toggle_btn, self.stop_btn, self.install_btn):
            button.set_kind("tile" if selected else "secondary")
        self._draw()

    def update_status(self, status: dict):
        self.status = status
        kind = status.get("kind")
        state = status.get("state")
        texts = self.texts

        if kind == "player" and state in ("playing", "paused", "buffering", "ended"):
            line = texts[f"state_{state}"]
            if status.get("mirror"):
                line = texts["casting"]
            elif status.get("live"):
                line += "  " + texts["live"]
            elif status.get("duration"):
                line += f"  {format_time(status.get('position', 0))} / {format_time(status['duration'])}"
        elif kind == "player":
            line = texts["state_idle"]
        else:
            line = texts.get(f"state_{kind}", "")
        self.state_label.configure(text=line)

        if kind == "player" and status.get("adb") is False:
            self.adb_badge.pack(side="left", padx=(8, 0))
        else:
            self.adb_badge.pack_forget()

        for button in (self.toggle_btn, self.stop_btn, self.install_btn):
            button.pack_forget()
        if kind == "player" and state in ("playing", "paused", "buffering", "ended"):
            self.toggle_btn.configure(text="‖" if state in ("playing", "buffering") else "▶")
            self.toggle_btn.pack(side="left", padx=(0, 4))
            self.stop_btn.pack(side="left")
        elif kind == "no_player":
            self.install_btn.pack(side="left")
        self._draw()

    # ---------- σχέδιο οθόνης ----------
    def _draw(self):
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        if width < 40:
            return
        height = self.SCREEN_H
        status = self.status
        kind = status.get("kind")
        state = status.get("state")
        active = kind == "player" and state in ("playing", "paused", "buffering", "ended")

        screen_fill = SCREEN if kind in ("player", "no_player") else SCREEN_OFF
        outline = ACCENT if self.selected else LINE
        canvas.create_rectangle(1, 1, width - 2, height, fill=screen_fill, outline=outline,
                                width=2 if self.selected else 1)
        # βάση της TV
        mid = width // 2
        canvas.create_line(mid - 22, height + 7, mid + 22, height + 7, fill=LINE, width=3, capstyle="round")
        canvas.create_line(mid, height + 1, mid, height + 7, fill=LINE, width=3)

        if active:
            paused = state in ("paused", "ended")
            color = AMBER if paused else ACCENT
            if paused:
                canvas.create_rectangle(14, 10, 18, 22, fill=color, width=0)
                canvas.create_rectangle(22, 10, 26, 22, fill=color, width=0)
            elif state == "buffering":
                for i in range(3):
                    canvas.create_oval(14 + i * 7, 14, 18 + i * 7, 18, fill=color, width=0)
            else:
                canvas.create_polygon(14, 10, 14, 22, 25, 16, fill=color, width=0)
            title = self.texts["casting"] if status.get("mirror") else (status.get("title") or "")
            canvas.create_text(14, 34, text=title, fill=TEXT, font=FONT_SCREEN, anchor="nw",
                               width=width - 28)
            host = status.get("host") or ""
            if host and not status.get("mirror"):
                canvas.create_text(14, height - 14, text=host, fill=MUTED, font=FONT_SMALL, anchor="sw",
                                   width=width - 28)
            duration = status.get("duration") or 0
            if duration and not status.get("live"):
                fraction = max(0.0, min(1.0, (status.get("position") or 0) / duration))
                canvas.create_rectangle(2, height - 4, 2 + (width - 5) * fraction, height - 1,
                                        fill=color, width=0)
            elif status.get("live"):
                canvas.create_rectangle(2, height - 4, width - 3, height - 1, fill=color, width=0)
        else:
            message = {
                "player": self.texts["screen_idle"],
                "no_player": self.texts["screen_no_player"],
                "offline": self.texts["screen_off"],
            }.get(kind, "…")
            color = MUTED if kind in ("player", "no_player") else DIM
            canvas.create_text(mid, height // 2, text=message, fill=color, font=FONT, width=width - 28,
                               justify="center")
