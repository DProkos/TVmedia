"""
Γραφικά στοιχεία του κύριου παραθύρου του TVmedia (σκούρο θέμα, ίδια χρώματα με
τον TVmedia Player της TV και την επέκταση).

Το κεντρικό στοιχείο είναι η «οθόνη» κάθε τηλεόρασης (TvTile): ένα μικρό σχέδιο
TV που δείχνει τι παίζει εκείνη τη στιγμή, με την πρόοδο στο κάτω άκρο της οθόνης.
"""
import ctypes
import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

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


# ---------- κλίμακα οθόνης (125%, 150%...) ----------
# Η εφαρμογή δηλώνει ότι ξέρει από DPI (κοφτά γράμματα αντί για θολή μεγέθυνση από τα Windows).
# Οι γραμματοσειρές (σε points) μεγαλώνουν μόνες τους· όσα μεγέθη είναι σε pixels περνούν από px().
S = 1.0


def init_dpi():
    """Πριν δημιουργηθεί το Tk."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def init_scale(root):
    """Μετά το Tk: η κλίμακα της οθόνης (TVMEDIA_UI_SCALE για δοκιμές)."""
    global S
    forced = os.environ.get("TVMEDIA_UI_SCALE")
    if forced:
        S = max(1.0, float(forced))
        root.tk.call("tk", "scaling", 96 * S / 72)
    else:
        S = max(1.0, round(root.winfo_fpixels("1i") / 96, 2))


def px(value: float) -> int:
    return int(round(value * S))


def apply_theme(root):
    """Σκούρο θέμα για τα ttk (λίστες επιλογής, scrollbars), ίδιο σε όλα τα παράθυρα."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TCombobox", fieldbackground=BG, background=RAISED, foreground=TEXT, arrowcolor=MUTED,
                    bordercolor=LINE, lightcolor=BG, darkcolor=BG, insertcolor=TEXT,
                    selectbackground=ACCENT, selectforeground="#ffffff", padding=(px(6), px(4)), arrowsize=px(13))
    style.map("TCombobox", fieldbackground=[("readonly", BG), ("disabled", SURFACE)],
              foreground=[("disabled", DIM)], background=[("active", "#31475d"), ("pressed", "#31475d")],
              bordercolor=[("focus", ACCENT)], lightcolor=[("focus", BG)], darkcolor=[("focus", BG)],
              selectbackground=[("readonly", BG)], selectforeground=[("readonly", TEXT)])
    # λεπτή μπάρα κύλισης χωρίς βελάκια
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Vertical.TScrollbar", troughcolor=BG, background=RAISED, bordercolor=BG,
                    lightcolor=RAISED, darkcolor=RAISED, gripcount=0, arrowsize=px(10))
    style.map("Vertical.TScrollbar", background=[("active", "#31475d")])
    # η λίστα που ανοίγει από το combobox
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    root.option_add("*TCombobox*Listbox.font", FONT)
    root.option_add("*TCombobox*Listbox.borderWidth", 0)


_marks: dict[tuple, object] = {}


def _mark(kind: str, on: bool, bg: str):
    """Εικόνα για κουτάκι/κουκκίδα επιλογής στο μέγεθος της οθόνης (τα κανονικά του Tk δεν
    μεγαλώνουν στο 150%). Ζωγραφίζεται 4 φορές μεγαλύτερη και μικραίνει, για λείες άκρες."""
    key = (kind, on, bg, S)
    if key in _marks:
        return _marks[key]
    from PIL import Image, ImageDraw, ImageTk
    size = px(16)
    big = size * 4
    image = Image.new("RGBA", (big, big), bg)
    draw = ImageDraw.Draw(image)
    edge = max(4, big // 12)
    box = (edge // 2 + 2, edge // 2 + 2, big - edge // 2 - 3, big - edge // 2 - 3)
    if kind == "check":
        if on:
            draw.rounded_rectangle(box, radius=big // 6, fill=ACCENT)
            draw.line([(big * 0.27, big * 0.52), (big * 0.44, big * 0.68), (big * 0.74, big * 0.34)],
                      fill="white", width=max(4, big // 9), joint="curve")
        else:
            draw.rounded_rectangle(box, radius=big // 6, outline=MUTED, width=edge)
    else:
        if on:
            draw.ellipse(box, outline=ACCENT, width=edge)
            inset = big * 0.3
            draw.ellipse((inset, inset, big - inset - 1, big - inset - 1), fill=ACCENT)
        else:
            draw.ellipse(box, outline=MUTED, width=edge)
    photo = ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))
    _marks[key] = photo
    return photo


def _choice(widget_class, kind, parent, text, bg, **kw):
    bg = bg or BG
    font = kw.pop("font", FONT)
    fg = kw.pop("fg", TEXT)
    return widget_class(parent, text=" " + text, bg=bg, fg=fg, font=font, anchor="w", justify="left",
                        image=_mark(kind, False, bg), selectimage=_mark(kind, True, bg), compound="left",
                        indicatoron=False, selectcolor=bg, activebackground=bg, activeforeground=TEXT,
                        relief="flat", offrelief="flat", overrelief="flat", highlightthickness=0, bd=0,
                        padx=0, pady=px(1), cursor="hand2", **kw)


def radio(parent, text: str, variable, value, bg=None, **kw) -> tk.Radiobutton:
    return _choice(tk.Radiobutton, "radio", parent, text, bg, variable=variable, value=value, **kw)


def check(parent, text: str, variable, bg=None, **kw) -> tk.Checkbutton:
    return _choice(tk.Checkbutton, "check", parent, text, bg, variable=variable, **kw)


def separator(parent) -> tk.Frame:
    return tk.Frame(parent, height=1, bg=LINE)


def dark_dialog(parent, title: str, icon: str | None = None) -> tk.Toplevel:
    win = tk.Toplevel(parent)
    win.title(title)
    win.configure(bg=BG, padx=px(20), pady=px(16))
    if icon:
        try:
            win.iconbitmap(icon)
        except tk.TclError:
            pass
    return win


class ElidedLabel(tk.Label):
    """Ετικέτα μίας γραμμής που, αν δεν χωράει, κόβεται με «…» (αντί να σπρώχνει ή να
    πέφτει πάνω σε κουμπιά). Δέχεται text ή textvariable όπως το tk.Label."""

    def __init__(self, parent, text: str = "", textvariable=None, **kw):
        kw.setdefault("anchor", "w")
        self._full = textvariable.get() if textvariable is not None else text
        super().__init__(parent, width=1, **kw)
        if textvariable is not None:
            textvariable.trace_add("write", lambda *_: self.configure(text=textvariable.get()))
        self.bind("<Configure>", lambda e: self._fit(), add="+")
        self._fit()

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self._full = kw.pop("text")
        result = super().configure(cnf, **kw) if (cnf or kw) else None
        self._fit()
        return result

    config = configure

    def cget(self, key):
        return self._full if key == "text" else super().cget(key)

    def _fit(self):
        text = self._full or ""
        available = self.winfo_width() - 2 * int(self.winfo_fpixels(super().cget("padx"))) - 4
        if available > 8:
            font = tkfont.Font(font=super().cget("font"))
            if font.measure(text) > available:
                low, high = 0, len(text)
                while low < high:  # το μεγαλύτερο κομμάτι που χωράει μαζί με το «…»
                    mid = (low + high + 1) // 2
                    if font.measure(text[:mid] + "…") <= available:
                        low = mid
                    else:
                        high = mid - 1
                text = text[:low].rstrip() + "…"
        super().configure(text=text)


class FlowRow(tk.Frame):
    """Σειρά κουμπιών που, όταν δεν χωράει, συνεχίζει σε δεύτερη γραμμή (αντί να κόβεται).
    Τα κουμπιά δημιουργούνται με parent αυτό το frame και μπαίνουν με add()."""

    def __init__(self, parent, bg=None, gap: int = 6, anchor: str = "e", **kw):
        super().__init__(parent, bg=bg or BG, **kw)
        self._bg = bg or BG
        self.gap = px(gap)
        self.anchor = anchor
        self.items: list[tk.Widget] = []
        self.rows: list[tk.Frame] = []
        self._plan: list[int] | None = None
        self.bind("<Configure>", lambda e: self._layout())

    def add(self, *widgets):
        self.items.extend(widgets)
        self._plan = None
        self._layout()
        return widgets[0]

    def set_bg(self, bg):
        self._bg = bg
        for frame in (self, *self.rows):
            frame.configure(bg=bg)

    def _layout(self):
        if not self.winfo_exists():
            return
        width = self.winfo_width()
        if width <= 1:  # δεν έχει μπει ακόμα στο παράθυρο: όλα σε μία γραμμή
            width = 10 ** 6
        plan, row, used = [], 0, 0
        for widget in self.items:
            need = widget.winfo_reqwidth() + (self.gap if used else 0)
            if used and used + need > width:
                row, used, need = row + 1, 0, widget.winfo_reqwidth()
            plan.append(row)
            used += need
        if plan == self._plan:
            return
        self._plan = plan
        count = (max(plan) + 1) if plan else 0
        while len(self.rows) < count:
            self.rows.append(tk.Frame(self, bg=self._bg))
        for index, frame in enumerate(self.rows):
            frame.pack_forget()
            if index < count:
                frame.pack(anchor=self.anchor, pady=(0 if index == 0 else self.gap, 0))
        started = set()
        for widget, row in zip(self.items, plan):
            widget.pack_forget()
            widget.pack(in_=self.rows[row], side="left", padx=(self.gap if row in started else 0, 0))
            widget.lift(self.rows[row])
            started.add(row)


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
        super().__init__(parent, text=text, bg=self._bg, fg=self._fg, font=font, padx=px(padx), pady=px(pady),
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
        super().__init__(parent, height=px(3), bg=BG, highlightthickness=0, **kw)
        self.value = 0.0
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, percent: float):
        self.value = max(0.0, min(100.0, percent))
        self._draw()

    def _draw(self):
        self.delete("all")
        width = self.winfo_width()
        if self.value > 0:
            self.create_rectangle(0, 0, width * self.value / 100, px(3), fill=ACCENT, width=0)


def _fit_lines(text: str, font, width: float, lines: int) -> str:
    """Το κείμενο σε το πολύ `lines` γραμμές πλάτους `width` (με «…» στο τέλος αν κόπηκε)."""
    words, out, current = text.split(), [], ""
    for index, word in enumerate(words):
        candidate = f"{current} {word}".strip()
        if font.measure(candidate) <= width or not current:
            current = candidate
            continue
        out.append(current)
        current = word
        if len(out) == lines:
            current = ""
            rest = " ".join(words[index:])
            last = out.pop()
            while last and font.measure(last + "…") > width:
                last = last[:-1]
            out.append(last.rstrip() + "…" if rest else last)
            break
    if current:
        out.append(current)
    result = out[:lines]
    if result and font.measure(result[-1]) > width:  # μία πολύ μεγάλη λέξη
        last = result[-1]
        while last and font.measure(last + "…") > width:
            last = last[:-1]
        result[-1] = last + "…"
    return "\n".join(result)


class TvTile(tk.Frame):
    """Μια τηλεόραση: σχέδιο οθόνης με αυτό που παίζει, όνομα, κατάσταση και κουμπιά.

    status: {"kind": "player"|"no_player"|"offline"|"checking", ...στοιχεία από /status}
    """

    SCREEN_H = 112

    def __init__(self, parent, address: str, name: str, texts: dict, on_select, on_toggle, on_stop,
                 on_install, on_adb_info=None, on_menu=None):
        super().__init__(parent, bg=SURFACE, padx=px(10), pady=px(10), cursor="hand2")
        self.SCREEN_H = px(self.SCREEN_H)
        self.address = address
        self.name = name
        self.texts = texts
        self.status: dict = {"kind": "checking"}
        self.selected = False

        self.canvas = tk.Canvas(self, height=self.SCREEN_H + px(10), bg=SURFACE, highlightthickness=0)
        self.canvas.pack(fill="x")
        footer = tk.Frame(self, bg=SURFACE)
        footer.pack(fill="x", pady=(px(8), 0))
        # Τα κουμπιά πρώτα: κρατάνε πάντα τον χώρο τους, το όνομα μικραίνει.
        self.buttons = tk.Frame(footer, bg=SURFACE)
        self.buttons.pack(side="right")
        info = tk.Frame(footer, bg=SURFACE)
        info.pack(side="left", fill="x", expand=True)
        self.name_label = ElidedLabel(info, text=name, bg=SURFACE, fg=TEXT, font=FONT_BOLD)
        self.name_label.pack(fill="x")
        state_row = tk.Frame(info, bg=SURFACE)
        state_row.pack(fill="x")
        self.state_label = ElidedLabel(state_row, text="", bg=SURFACE, fg=MUTED, font=FONT_SMALL)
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
            if on_menu is not None:  # δεξί κλικ: μετονομασία / διαγραφή
                widget.bind("<Button-3>", lambda e: on_menu(self.address, e))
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

        self.state_label.pack_forget()
        if kind == "player" and status.get("adb") is False:
            self.adb_badge.pack(side="right", padx=(px(8), 0))
        else:
            self.adb_badge.pack_forget()
        self.state_label.pack(side="left", fill="x", expand=True)

        for button in (self.toggle_btn, self.stop_btn, self.install_btn):
            button.pack_forget()
        if kind == "player" and state in ("playing", "paused", "buffering", "ended"):
            self.toggle_btn.configure(text="‖" if state in ("playing", "buffering") else "▶")
            self.toggle_btn.pack(side="left", padx=(0, px(4)))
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
        u = S  # σχέδιο σε «pixels του 100%»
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
        canvas.create_line(mid - 22 * u, height + 7 * u, mid + 22 * u, height + 7 * u, fill=LINE, width=px(3),
                           capstyle="round")
        canvas.create_line(mid, height + 1, mid, height + 7 * u, fill=LINE, width=px(3))

        if active:
            paused = state in ("paused", "ended")
            color = AMBER if paused else ACCENT
            if paused:
                canvas.create_rectangle(14 * u, 10 * u, 18 * u, 22 * u, fill=color, width=0)
                canvas.create_rectangle(22 * u, 10 * u, 26 * u, 22 * u, fill=color, width=0)
            elif state == "buffering":
                for i in range(3):
                    canvas.create_oval((14 + i * 7) * u, 14 * u, (18 + i * 7) * u, 18 * u, fill=color, width=0)
            else:
                canvas.create_polygon(14 * u, 10 * u, 14 * u, 22 * u, 25 * u, 16 * u, fill=color, width=0)
            title = self.texts["casting"] if status.get("mirror") else (status.get("title") or "")
            # Ο τίτλος σε δύο γραμμές το πολύ, για να μην πέφτει πάνω στο site.
            font = tkfont.Font(font=FONT_SCREEN)
            title = _fit_lines(title, font, width - 28 * u, 2)
            canvas.create_text(14 * u, 32 * u, text=title, fill=TEXT, font=FONT_SCREEN, anchor="nw",
                               width=width - 28 * u)
            host = status.get("host") or ""
            if host and not status.get("mirror"):
                small = tkfont.Font(font=FONT_SMALL)
                canvas.create_text(14 * u, height - 12 * u, text=_fit_lines(host, small, width - 28 * u, 1),
                                   fill=MUTED, font=FONT_SMALL, anchor="sw")
            duration = status.get("duration") or 0
            bar = max(3, px(4))
            if duration and not status.get("live"):
                fraction = max(0.0, min(1.0, (status.get("position") or 0) / duration))
                canvas.create_rectangle(2, height - bar, 2 + (width - 5) * fraction, height - 1,
                                        fill=color, width=0)
            elif status.get("live"):
                canvas.create_rectangle(2, height - bar, width - 3, height - 1, fill=color, width=0)
        else:
            message = {
                "player": self.texts["screen_idle"],
                "no_player": self.texts["screen_no_player"],
                "offline": self.texts["screen_off"],
            }.get(kind, "…")
            color = MUTED if kind in ("player", "no_player") else DIM
            canvas.create_text(mid, height // 2, text=message, fill=color, font=FONT, width=width - 28 * u,
                               justify="center")
