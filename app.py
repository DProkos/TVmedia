"""
TVmedia - Στέλνει ένα link βίντεο για αναπαραγωγή στο VLC της Android TV, μέσω ADB.

Βρίσκει αυτόματα τις Android TV στο δίκτυο (μέσω mDNS) για να πάρει την IP τους,
μετά στέλνει εντολή ADB που ανοίγει το VLC της τηλεόρασης με το link -- ακριβώς
σαν να το έκανες χειροκίνητα με το τηλεχειριστήριο.
"""

import hashlib
import http.server
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from tkinter import ttk, messagebox

import pychromecast

from i18n import LANGUAGES, get_language, set_language, system_language, t

APP_NAME = "TVmedia"
APP_VERSION = "1.2.0"

VLC_PACKAGE_ACTIVITY = "org.videolan.vlc/org.videolan.vlc.gui.video.VideoPlayerActivity"
VLC_PACKAGE_NAME = "org.videolan.vlc"
DEFAULT_ADB_PORT = 5555

# Επίσημο, σταθερό mirror του VideoLAN που πάντα δείχνει στην τελευταία έκδοση
# του VLC για Android (αρχεία με SHA256 checksums για επαλήθευση ακεραιότητας).
VLC_ANDROID_INDEX_URL = "https://get.videolan.org/vlc-android/last/"
SUPPORTED_ABIS = ("arm64-v8a", "armeabi-v7a", "x86_64", "x86")

# Τοπικός (μόνο localhost) HTTP server ώστε η επέκταση browser να μπορεί να
# στέλνει links απευθείας στο πρόγραμμα χωρίς copy-paste.
CONTROL_SERVER_PORT = 8765
ALLOWED_ORIGIN_PREFIXES = ("chrome-extension://", "moz-extension://")

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
]

# Στο exe χωρίς κονσόλα, κάθε subprocess θα άνοιγε ένα μαύρο παράθυρο.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_browser_exe(paths: list[str]) -> str | None:
    for path in paths:
        if os.path.isfile(path):
            return path
    return None


def resource_path(filename: str) -> str:
    """Βρίσκει ένα αρχείο (π.χ. logo) δίπλα στο .py ή δίπλα στο μεταγλωττισμένο .exe."""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, filename)


def normalize_address(address: str) -> str:
    address = address.strip()
    return address if ":" in address else f"{address}:{DEFAULT_ADB_PORT}"


# ---------- Ρυθμίσεις ----------

CONFIG_PATH = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "TVmedia", "config.json")


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def update_config(**values):
    cfg = load_config()
    cfg.update(values)
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except Exception:
        pass


# ---------- Ενσωματωμένο adb (ο χρήστης δεν χρειάζεται να το εγκαταστήσει) ----------

ADB_FILES = ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll")
ADB_INSTALL_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "TVmedia", "platform-tools"
)

_adb_exe: str | None = None
_adb_lock = threading.Lock()


def _bundled_adb_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "platform-tools")
    return resource_path("platform-tools")


def _install_bundled_adb(src_dir: str) -> str:
    """Αντιγράφει το adb του exe σε μόνιμο φάκελο. Ο adb server συνεχίζει να τρέχει
    και μετά το κλείσιμο του προγράμματος, οπότε δεν πρέπει να τρέχει από τον
    προσωρινό φάκελο του onefile exe (θα τον κλείδωνε)."""
    os.makedirs(ADB_INSTALL_DIR, exist_ok=True)
    target_adb = os.path.join(ADB_INSTALL_DIR, "adb.exe")

    def needs_update(name: str) -> bool:
        dst = os.path.join(ADB_INSTALL_DIR, name)
        return not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(os.path.join(src_dir, name))

    stale = [name for name in ADB_FILES if needs_update(name)]
    if stale and os.path.isfile(target_adb):
        # Μια παλιότερη έκδοση μπορεί να τρέχει ακόμα ως server και να κλειδώνει τα αρχεία.
        subprocess.run([target_adb, "kill-server"], capture_output=True, timeout=10, creationflags=NO_WINDOW)
    for name in stale:
        shutil.copy2(os.path.join(src_dir, name), os.path.join(ADB_INSTALL_DIR, name))
    return target_adb


def find_adb() -> str | None:
    """Το ενσωματωμένο adb, αλλιώς όποιο υπάρχει ήδη στο PATH."""
    global _adb_exe
    with _adb_lock:
        if _adb_exe and os.path.isfile(_adb_exe):
            return _adb_exe
        src_dir = _bundled_adb_dir()
        if os.path.isfile(os.path.join(src_dir, "adb.exe")):
            try:
                _adb_exe = _install_bundled_adb(src_dir) if getattr(sys, "frozen", False) else os.path.join(src_dir, "adb.exe")
            except Exception:
                _adb_exe = os.path.join(src_dir, "adb.exe")
        else:
            _adb_exe = shutil.which("adb")
        return _adb_exe


# ---------- ADB ----------

def run_adb(args: list[str], timeout: float) -> tuple[int, str]:
    """Τρέχει μια εντολή adb. Επιστρέφει (exit code, output)· -1 αν δεν έτρεξε καθόλου."""
    adb = find_adb()
    if adb is None:
        return -1, t("adb_not_found")
    try:
        result = subprocess.run(
            [adb, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
    except FileNotFoundError:
        return -1, t("adb_not_found")
    except subprocess.TimeoutExpired:
        return -1, t("adb_timeout", cmd=args[0] if args else "", seconds=timeout)
    except Exception as exc:
        return -1, str(exc)
    return result.returncode, ((result.stdout or "") + (result.stderr or "")).strip()


def tv_port_reachable(address: str, timeout: float = 3.0) -> bool:
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def adb_mdns_devices() -> list[tuple[str, str]]:
    """(όνομα υπηρεσίας, διεύθυνση) για κάθε TV που ανακοινώνει ADB στο δίκτυο."""
    code, output = run_adb(["mdns", "services"], timeout=10)
    if code != 0:
        return []
    return re.findall(r"^(\S+)\s+_adb\._tcp\.?\s+(\d+\.\d+\.\d+\.\d+:\d+)", output, re.MULTILINE)


def adb_disconnect(address: str):
    # Μια παλιά "offline" σύνδεση κάνει το επόμενο "adb connect" να κολλάει.
    run_adb(["disconnect", address], timeout=5)


def adb_connect(address: str, timeout: int = 10) -> tuple[bool, str]:
    code, output = run_adb(["connect", address], timeout=timeout)
    lowered = output.lower()
    ok = code == 0 and "connected" in lowered and not any(
        bad in lowered for bad in ("unable", "failed", "cannot", "refused")
    )
    return ok, output


def adb_get_state(address: str) -> str:
    code, output = run_adb(["-s", address, "get-state"], timeout=5)
    if code == 0:
        return output.strip()
    return "unauthorized" if "unauthorized" in output.lower() else "offline"


def adb_shell(address: str, command: str, timeout: int = 15) -> tuple[bool, str]:
    code, output = run_adb(["-s", address, "shell", command], timeout=timeout)
    return code == 0, output


def adb_is_vlc_installed(address: str, attempts: int = 3) -> bool | None:
    """True = εγκατεστημένο, False = σίγουρα λείπει, None = δεν μπορέσαμε να ελέγξουμε."""
    for _ in range(attempts):
        _ok, output = adb_shell(address, f"pm path {VLC_PACKAGE_NAME}", timeout=20)
        if "package:" in output:
            return True
        # Το "pm path" βγάζει κενό output όταν το πακέτο δεν υπάρχει· οτιδήποτε
        # άλλο (timeout, "device offline" κ.λπ.) σημαίνει ότι ο έλεγχος απέτυχε.
        if output == "":
            return False
        time.sleep(1)
    return None


def adb_stop_vlc(address: str) -> tuple[bool, str]:
    return adb_shell(address, f"am force-stop {VLC_PACKAGE_NAME}", timeout=10)


def adb_device_abi(address: str) -> str | None:
    ok, output = adb_shell(address, "getprop ro.product.cpu.abi")
    abi = output.strip()
    return abi if ok and abi in SUPPORTED_ABIS else None


def find_vlc_apk_url(abi: str) -> str:
    with urllib.request.urlopen(VLC_ANDROID_INDEX_URL, timeout=15) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
    pattern = re.compile(rf'href="(VLC-Android-[\d.]+-{re.escape(abi)}\.apk)"')
    match = pattern.search(html)
    if not match:
        raise RuntimeError(t("apk_not_found", abi=abi, url=VLC_ANDROID_INDEX_URL))
    return VLC_ANDROID_INDEX_URL + match.group(1)


def download_vlc_apk(url: str, attempts: int = 3, on_progress=None) -> str:
    """Κατεβάζει το APK σε προσωρινό φάκελο και επαληθεύει το SHA256 (αν είναι διαθέσιμο).
    Το get.videolan.org διαλέγει τυχαία mirror ανά αίτημα· μερικά είναι ασταθή,
    οπότε ξαναδοκιμάζουμε λίγες φορές πριν παραιτηθούμε."""
    tmp_dir = tempfile.mkdtemp(prefix="tvmedia_vlc_")
    local_path = os.path.join(tmp_dir, os.path.basename(url))

    def reporthook(block_num, block_size, total_size):
        if on_progress and total_size > 0:
            on_progress(min(100.0, block_num * block_size * 100.0 / total_size))

    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            urllib.request.urlretrieve(url, local_path, reporthook=reporthook)
            last_error = None
            break
        except Exception as exc:
            last_error = exc
    if last_error is not None:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError(t("apk_download_failed", attempts=attempts, error=last_error))

    try:
        with urllib.request.urlopen(url + ".sha256", timeout=15) as resp:
            expected = resp.read().decode("utf-8", errors="ignore").split()[0].strip().lower()
        digest = hashlib.sha256()
        with open(local_path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != expected:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise RuntimeError(t("apk_checksum"))
    except urllib.error.URLError:
        pass  # δεν βρέθηκε αρχείο checksum· συνεχίζουμε χωρίς επαλήθευση

    return local_path


def adb_install_apk(address: str, apk_path: str, timeout: int = 120) -> tuple[bool, str]:
    code, output = run_adb(["-s", address, "install", "-r", apk_path], timeout=timeout)
    return code == 0 and "success" in output.lower(), output


def adb_play_vlc(address: str, url: str, timeout: int = 30) -> tuple[bool, str]:
    # Το URL περνάει σε single quotes (POSIX shell quoting) γιατί το "adb shell"
    # εκτελεί την εντολή μέσω του shell της συσκευής.
    escaped_url = "'" + url.replace("'", "'\\''") + "'"
    shell_cmd = (
        f"am start -n {VLC_PACKAGE_ACTIVITY} "
        f"-a android.intent.action.VIEW -d {escaped_url} -t 'video/*'"
    )
    ok, output = adb_shell(address, shell_cmd, timeout=timeout)
    # Η απάντηση του "am start" περιέχει το ίδιο το URL, οπότε κοιτάμε μόνο για
    # γραμμές σφάλματος και όχι για τη λέξη "error" οπουδήποτε.
    failed = re.search(r"^(Error|Exception)", output, re.MULTILINE) is not None
    return ok and not failed, output or "OK"


# ---------- Τοπικός server για την επέκταση browser ----------

def _make_control_handler(app: "CastApp"):
    """HTTP handler (μόνο σε 127.0.0.1) που δέχεται POST /play {"url": ...} μόνο από
    την επέκταση browser — όχι από οποιαδήποτε ιστοσελίδα."""

    class ControlHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _origin_allowed(self) -> bool:
            return self.headers.get("Origin", "").startswith(ALLOWED_ORIGIN_PREFIXES)

        def _reply(self, status: int, body: dict | None = None):
            self.send_response(status)
            if self._origin_allowed():
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
            if body is not None:
                payload = json.dumps(body).encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            else:
                self.end_headers()

        def do_OPTIONS(self):
            self._reply(204 if self._origin_allowed() else 403)

        def do_POST(self):
            if self.path != "/play":
                self._reply(404, {"ok": False, "error": "not found"})
                return
            if not self._origin_allowed():
                self._reply(403, {"ok": False, "error": "forbidden"})
                return

            try:
                length = min(int(self.headers.get("Content-Length", 0) or 0), 64 * 1024)
                data = json.loads(self.rfile.read(length) or b"{}")
                url = str(data.get("url", "")).strip()
            except Exception:
                url = ""

            if not url.lower().startswith(("http://", "https://")):
                self._reply(400, {"ok": False, "error": "invalid url"})
                return
            if app.busy.is_set():
                self._reply(409, {"ok": False, "error": "busy"})
                return

            app.ui_queue.put(lambda: app.receive_external_url(url))
            self._reply(200, {"ok": True})

    return ControlHandler


# ---------- Παράθυρο ----------

class CastApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.geometry("580x660")
        self.root.minsize(480, 560)

        try:
            self.root.iconbitmap(resource_path("logo.ico"))
        except tk.TclError:
            pass

        self.devices: dict[str, str] = {}  # εμφανιζόμενο όνομα -> διεύθυνση ADB
        self.cast_browser = None
        self.ui_queue: queue.Queue = queue.Queue()
        self.control_server: http.server.ThreadingHTTPServer | None = None
        self.busy = threading.Event()
        self.discovering = False
        self.language_var = tk.StringVar(value=get_language())

        self._build_menu()
        self._build_ui()

        last_address = load_config().get("last_address")
        if last_address:
            self._set_address(last_address)

        self.root.after(100, self._drain_ui_queue)
        self._start_control_server()
        self.refresh_devices()
        self.url_entry.focus_set()

    # ---------- Βοηθητικά για ασφαλή ενημέρωση UI από threads ----------
    def ui(self, func, *args):
        self.ui_queue.put(lambda: func(*args))

    def log(self, message: str):
        self.ui(self._log_detail, message)

    def status(self, message: str):
        # Μέσω lambda ώστε να πιάνει το τρέχον status_var ακόμα κι αν άλλαξε γλώσσα.
        self.ui(lambda: self.status_var.set(message))

    def progress(self, percent: float):
        self.ui(self._set_progress, percent)

    def _drain_ui_queue(self):
        try:
            while True:
                func = self.ui_queue.get_nowait()
                try:
                    func()
                except Exception as exc:
                    self._log_detail(t("internal_error", error=exc))
        except queue.Empty:
            pass
        self.root.after(100, self._drain_ui_queue)

    # ---------- UI ----------
    def _build_menu(self):
        menubar = tk.Menu(self.root)
        language_menu = tk.Menu(menubar, tearoff=0)
        for code, name in LANGUAGES.items():
            language_menu.add_radiobutton(
                label=name, value=code, variable=self.language_var, command=self._change_language
            )
        menubar.add_cascade(label="Language / Γλώσσα", menu=language_menu)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label=t("menu_about"), command=self.show_about)
        menubar.add_cascade(label=t("menu_help"), menu=help_menu)
        self.root.config(menu=menubar)

    def _change_language(self):
        language = self.language_var.get()
        if language == get_language():
            return
        set_language(language)
        update_config(language=language)

        url = self.url_entry.get()
        address = self.adb_address_entry.get()
        log = self.details_text.get("1.0", "end-1c")
        selection = self.device_list.curselection()

        for widget in self.root.winfo_children():
            widget.destroy()
        self._build_menu()
        self._build_ui()

        self.url_entry.insert(0, url)
        self._set_address(address)
        self.details_text.configure(state="normal")
        self.details_text.insert("1.0", log + "\n" if log else "")
        self.details_text.see("end")
        self.details_text.configure(state="disabled")
        for label in self.devices:
            self.device_list.insert(tk.END, label)
        if selection:
            self.device_list.selection_set(selection[0])
        self._set_busy(self.busy.is_set())
        if self.discovering:
            self.refresh_btn.state(["disabled"])
            self.status_var.set(t("searching_tvs"))
        else:
            self.status_var.set(t("ready"))

    def show_about(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(t("about_title", app=APP_NAME))
        dialog.resizable(False, False)
        dialog.transient(self.root)
        try:
            dialog.iconbitmap(resource_path("logo.ico"))
        except tk.TclError:
            pass

        try:
            logo_img = tk.PhotoImage(file=resource_path("logo.png"))
            logo_label = ttk.Label(dialog, image=logo_img)
            logo_label.image = logo_img  # κρατάμε reference, αλλιώς το GC το σβήνει
            logo_label.pack(pady=(18, 8))
        except tk.TclError:
            pass

        ttk.Label(dialog, text=APP_NAME, font=("Segoe UI", 14, "bold")).pack()
        ttk.Label(dialog, text=t("about_version", version=APP_VERSION)).pack(pady=(0, 10))
        ttk.Label(dialog, text=t("about_author")).pack()
        ttk.Label(dialog, text=t("about_desc"), wraplength=280, justify="center").pack(pady=(8, 16), padx=20)
        ttk.Button(dialog, text=t("close"), command=dialog.destroy).pack(pady=(0, 18))

        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        dialog.grab_set()

    def _build_ui(self):
        self.root.title(t("window_title", app=APP_NAME))
        pad = {"padx": 10, "pady": 6}

        url_frame = ttk.Frame(self.root)
        url_frame.pack(fill="x", **pad)
        ttk.Label(url_frame, text=t("url_label")).pack(anchor="w")
        url_row = ttk.Frame(url_frame)
        url_row.pack(fill="x", pady=(2, 0))
        self.url_entry = ttk.Entry(url_row)
        self.url_entry.pack(side="left", fill="x", expand=True)
        self.url_entry.bind("<Return>", lambda e: self.play_via_vlc())
        ttk.Button(url_row, text=t("paste_btn"), command=self.paste_url).pack(side="left", padx=(6, 0))

        devices_frame = ttk.Frame(self.root)
        devices_frame.pack(fill="both", expand=True, **pad)
        header_row = ttk.Frame(devices_frame)
        header_row.pack(fill="x")
        ttk.Label(header_row, text=t("tvs_label")).pack(side="left")
        self.refresh_btn = ttk.Button(header_row, text=t("refresh_btn"), command=self.refresh_devices)
        self.refresh_btn.pack(side="right")

        self.device_list = tk.Listbox(devices_frame, height=5, exportselection=False)
        self.device_list.pack(fill="both", expand=True, pady=(4, 0))
        self.device_list.bind("<<ListboxSelect>>", self._on_device_selected)
        self.device_list.bind("<Double-Button-1>", lambda e: self.play_via_vlc())

        address_frame = ttk.Frame(self.root)
        address_frame.pack(fill="x", **pad)
        ttk.Label(address_frame, text=t("address_label")).pack(anchor="w")
        self.adb_address_entry = ttk.Entry(address_frame)
        self.adb_address_entry.pack(fill="x", pady=(2, 0))
        self.adb_address_entry.bind("<Return>", lambda e: self.play_via_vlc())

        controls_frame = ttk.Frame(self.root)
        controls_frame.pack(fill="x", **pad)
        self.play_btn = ttk.Button(controls_frame, text=t("play_btn"), command=self.play_via_vlc)
        self.play_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.stop_btn = ttk.Button(controls_frame, text=t("stop_btn"), command=self.stop_vlc)
        self.stop_btn.pack(side="left", padx=(4, 0))

        progress_frame = ttk.Frame(self.root)
        progress_frame.pack(fill="x", padx=10, pady=(0, 4))
        self.progress_bar = ttk.Progressbar(progress_frame, mode="determinate", maximum=100)
        self.progress_bar.pack(fill="x")

        extension_frame = ttk.Frame(self.root)
        extension_frame.pack(fill="x", **pad)
        ttk.Label(extension_frame, text=t("ext_label")).pack(anchor="w")
        extension_row = ttk.Frame(extension_frame)
        extension_row.pack(fill="x", pady=(2, 0))
        ttk.Button(
            extension_row, text=t("install_chrome"), command=lambda: self.install_extension("chrome")
        ).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ttk.Button(
            extension_row, text=t("install_edge"), command=lambda: self.install_extension("edge")
        ).pack(side="left", expand=True, fill="x", padx=(4, 0))

        details_frame = ttk.Frame(self.root)
        details_frame.pack(fill="both", expand=True, **pad)
        details_header = ttk.Frame(details_frame)
        details_header.pack(fill="x")
        ttk.Label(details_header, text=t("details_label")).pack(side="left")
        ttk.Button(details_header, text=t("clear_btn"), command=self._clear_details).pack(side="right")
        self.details_text = tk.Text(details_frame, height=8, state="disabled", wrap="word")
        self.details_text.pack(fill="both", expand=True, pady=(2, 0))

        self._enable_clipboard(self.url_entry)
        self._enable_clipboard(self.adb_address_entry)
        self._enable_clipboard(self.details_text, readonly=True)

        self.status_var = tk.StringVar(value=t("searching_tvs"))
        status_bar = ttk.Label(self.root, textvariable=self.status_var, anchor="w", relief="sunken", padding=(6, 2))
        status_bar.pack(fill="x", side="bottom")

    def _enable_clipboard(self, widget, readonly: bool = False):
        """Δεξί κλικ μενού + Ctrl+C/V/X/A. Τα shortcuts πιάνονται από το keycode,
        γιατί τα default του Tk δεν δουλεύουν με ελληνικό πληκτρολόγιο."""
        is_text = isinstance(widget, tk.Text)

        def select_all():
            if is_text:
                widget.tag_add("sel", "1.0", "end-1c")
            else:
                widget.select_range(0, "end")
                widget.icursor("end")
            return "break"

        menu = tk.Menu(widget, tearoff=0)
        if not readonly:
            menu.add_command(label=t("cm_cut"), command=lambda: widget.event_generate("<<Cut>>"))
        menu.add_command(label=t("cm_copy"), command=lambda: widget.event_generate("<<Copy>>"))
        if not readonly:
            menu.add_command(label=t("cm_paste"), command=lambda: widget.event_generate("<<Paste>>"))
        menu.add_separator()
        menu.add_command(label=t("cm_select_all"), command=select_all)

        def show_menu(event):
            widget.focus_set()
            menu.tk_popup(event.x_root, event.y_root)

        actions = {67: "<<Copy>>", 65: None}
        if not readonly:
            actions.update({86: "<<Paste>>", 88: "<<Cut>>"})

        def on_ctrl_key(event):
            if event.keycode not in actions:
                return None
            if actions[event.keycode] is None:
                return select_all()
            widget.event_generate(actions[event.keycode])
            return "break"

        widget.bind("<Button-3>", show_menu)
        widget.bind("<Control-KeyPress>", on_ctrl_key)
        if readonly:
            # Το disabled Text δεν παίρνει focus μόνο του, οπότε το Ctrl+C δεν θα έφτανε.
            widget.bind("<Button-1>", lambda e: widget.focus_set(), add="+")

    def paste_url(self):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            self.status_var.set(t("clipboard_empty"))
            return
        self.url_entry.delete(0, tk.END)
        self.url_entry.insert(0, text)

    def _log_detail(self, message: str):
        self.details_text.configure(state="normal")
        self.details_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {message}\n")
        self.details_text.see("end")
        self.details_text.configure(state="disabled")

    def _clear_details(self):
        self.details_text.configure(state="normal")
        self.details_text.delete("1.0", "end")
        self.details_text.configure(state="disabled")

    def _set_progress(self, percent: float):
        self.progress_bar["value"] = max(0.0, min(100.0, percent))

    def _set_address(self, address: str):
        self.adb_address_entry.delete(0, tk.END)
        self.adb_address_entry.insert(0, address)

    def _set_busy(self, busy: bool):
        state = ["disabled"] if busy else ["!disabled"]
        self.play_btn.state(state)
        self.stop_btn.state(state)

    # ---------- Επέκταση browser ----------
    def _start_control_server(self):
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", CONTROL_SERVER_PORT), _make_control_handler(self))
        except OSError as exc:
            self._log_detail(t("server_port_busy", port=CONTROL_SERVER_PORT, app=APP_NAME, error=exc))
            return
        self.control_server = server
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self._log_detail(t("server_ready", port=CONTROL_SERVER_PORT))

    def receive_external_url(self, url: str):
        self.url_entry.delete(0, tk.END)
        self.url_entry.insert(0, url)
        self._log_detail(t("received_link", url=url))
        if self.adb_address_entry.get().strip():
            self.play_via_vlc()
        else:
            self.status_var.set(t("received_link_pick_tv"))

    def install_extension(self, browser_name: str):
        ext_dir = resource_path("extension")
        if not os.path.isdir(ext_dir):
            messagebox.showerror(APP_NAME, t("ext_folder_missing", path=ext_dir))
            return

        exe = find_browser_exe(CHROME_PATHS if browser_name == "chrome" else EDGE_PATHS)
        if exe is None:
            browser = "Google Chrome" if browser_name == "chrome" else "Microsoft Edge"
            messagebox.showwarning(APP_NAME, t("browser_missing", browser=browser))
            return

        try:
            subprocess.Popen(["explorer", ext_dir])
        except Exception as exc:
            self._log_detail(t("explorer_failed", error=exc))

        extensions_url = "chrome://extensions/" if browser_name == "chrome" else "edge://extensions/"
        try:
            subprocess.Popen([exe, extensions_url])
        except Exception as exc:
            messagebox.showerror(APP_NAME, t("browser_failed", error=exc))
            return

        messagebox.showinfo(t("ext_install_title"), t("ext_install_body"))

    # ---------- Εύρεση τηλεοράσεων ----------
    def refresh_devices(self):
        self.status_var.set(t("searching_tvs"))
        self.refresh_btn.state(["disabled"])
        self.discovering = True
        threading.Thread(target=self._discover_devices_worker, daemon=True).start()

    def _discover_devices_worker(self):
        found: dict[str, str] = {}
        error = None

        mdns = adb_mdns_devices()

        cast_names: dict[str, str] = {}  # IP -> φιλικό όνομα
        try:
            if self.cast_browser is not None:
                pychromecast.discovery.stop_discovery(self.cast_browser)
            chromecasts, self.cast_browser = pychromecast.get_chromecasts(timeout=5)
            cast_names = {cc.cast_info.host: cc.name for cc in chromecasts}
        except Exception as exc:
            error = exc

        # Η διεύθυνση από το ADB mDNS είναι πιο αξιόπιστη (έχει και τη σωστή θύρα)·
        # το όνομα από το Chromecast είναι πιο φιλικό.
        for service_name, address in mdns:
            ip = address.rpartition(":")[0]
            found[f"{cast_names.pop(ip, service_name)}  ({address})"] = address
        for ip, name in cast_names.items():
            address = f"{ip}:{DEFAULT_ADB_PORT}"
            found[f"{name}  ({address})"] = address

        self.ui(self._on_discovery_done, found, error)

    def _on_discovery_done(self, found: dict[str, str], error: Exception | None):
        self.discovering = False
        self.devices = found
        self.device_list.delete(0, tk.END)
        for label in found:
            self.device_list.insert(tk.END, label)
        self.refresh_btn.state(["!disabled"])

        if not found:
            msg = t("no_tv_found")
            if error:
                msg += f" ({error})"
            self.status_var.set(msg)
            return

        current = normalize_address(self.adb_address_entry.get()) if self.adb_address_entry.get().strip() else ""
        addresses = list(found.values())
        index = addresses.index(current) if current in addresses else 0
        self.device_list.selection_clear(0, tk.END)
        self.device_list.selection_set(index)
        self._set_address(addresses[index])
        self.status_var.set(t("found_tvs", n=len(found)))

    def _on_device_selected(self, _event):
        selection = self.device_list.curselection()
        if selection:
            address = self.devices.get(self.device_list.get(selection[0]))
            if address:
                self._set_address(address)

    # ---------- Ενέργειες ----------
    def play_via_vlc(self):
        if self.busy.is_set():
            return
        url = self.url_entry.get().strip()
        if not url:
            messagebox.showwarning(APP_NAME, t("need_url"))
            return
        if not url.lower().startswith(("http://", "https://", "rtsp://", "rtmp://")):
            messagebox.showwarning(APP_NAME, t("bad_url"))
            return
        address = self.adb_address_entry.get().strip()
        if not address:
            messagebox.showwarning(APP_NAME, t("need_tv"))
            return
        self._start_task(self._play_worker, normalize_address(address), url)

    def stop_vlc(self):
        if self.busy.is_set():
            return
        address = self.adb_address_entry.get().strip()
        if not address:
            messagebox.showwarning(APP_NAME, t("need_tv"))
            return
        self._start_task(self._stop_worker, normalize_address(address))

    def _start_task(self, worker, *args):
        self.busy.set()
        self._set_busy(True)
        self._set_progress(0)

        def run():
            try:
                worker(*args)
            except Exception as exc:
                self.log(t("unexpected_error", error=exc))
                self.status(t("something_wrong"))
            finally:
                self.busy.clear()
                self.ui(lambda: self._set_busy(False))

        threading.Thread(target=run, daemon=True).start()

    def _connect(self, address: str) -> str | None:
        """Συνδέεται στην TV και επιστρέφει τη διεύθυνση που δούλεψε (μπορεί να
        διαφέρει αν η TV άλλαξε IP), ή None αν απέτυχε."""
        if find_adb() is None:
            self.log(t("adb_missing_log"))
            self.status(t("adb_missing_status"))
            return None

        self.status(t("connecting", address=address))
        if not tv_port_reachable(address):
            self.log(t("not_responding_searching", address=address))
            found = next((a for _name, a in adb_mdns_devices() if tv_port_reachable(a)), None)
            if not found:
                self.log(t("tv_unreachable_log", hint=t("unreachable_hint")))
                self.status(t("tv_unreachable_status"))
                return None
            address = found
            self.log(t("found_new_address", address=address))
            self.ui(lambda: self._set_address(found))

        adb_disconnect(address)
        ok, output = adb_connect(address)
        self.log(f"adb connect: {output}")

        if not ok and "authenticate" in output.lower():
            self.status(t("auth_status"))
            self.log(t("auth_hint"))
            for _ in range(15):
                time.sleep(2)
                ok, output = adb_connect(address)
                if ok:
                    break
            self.log(f"adb connect: {output}")

        if not ok:
            self.status(t("connect_failed_status"))
            return None

        state = ""
        deadline = time.time() + 15
        auth_hint_shown = False
        while time.time() < deadline:
            state = adb_get_state(address)
            if state == "device":
                break
            if state == "unauthorized" and not auth_hint_shown:
                auth_hint_shown = True
                deadline = time.time() + 30
                self.status(t("auth_status"))
                self.log(t("auth_hint"))
            time.sleep(1)

        if state != "device":
            self.log(t("tv_not_ready_log", state=state, hint=t("unreachable_hint")))
            self.status(t("tv_not_ready_status"))
            return None

        update_config(last_address=address)
        return address

    def _play_worker(self, address: str, url: str):
        self.log(t("play_to", address=address))
        address = self._connect(address)
        if address is None:
            return
        self.progress(20)

        installed = adb_is_vlc_installed(address)
        if installed is False:
            self.log(t("vlc_missing"))
            if not self._install_vlc(address):
                return
        elif installed is None:
            self.log(t("vlc_check_failed"))
        self.progress(85)

        # Κλείνουμε τυχόν 'κολλημένο' VLC ώστε να ξεκινάει φρέσκο.
        adb_stop_vlc(address)
        self.progress(90)

        self.status(t("starting_vlc"))
        ok, output = adb_play_vlc(address, url)
        self.log(f"am start: {output}")
        if ok:
            self.status(t("playing"))
            self.progress(100)
        else:
            self.status(t("play_failed"))

    def _stop_worker(self, address: str):
        address = self._connect(address)
        if address is None:
            return
        ok, output = adb_stop_vlc(address)
        if ok:
            self.status(t("stopped"))
            self.progress(100)
        else:
            self.log(f"force-stop: {output}")
            self.status(t("stop_failed"))

    def _install_vlc(self, address: str) -> bool:
        """Κατεβάζει (από το επίσημο get.videolan.org) και εγκαθιστά σιωπηλά το VLC
        στην τηλεόραση, με βάση την αρχιτεκτονική της. Επιστρέφει True αν πέτυχε."""
        self.status(t("checking_abi"))
        abi = adb_device_abi(address)
        if abi is None:
            self.status(t("abi_unknown"))
            return False
        self.log(t("abi", abi=abi))
        self.progress(25)

        try:
            self.status(t("finding_vlc"))
            apk_url = find_vlc_apk_url(abi)
            self.log(f"APK: {apk_url}")

            last_reported = [-1]

            def on_dl_progress(pct: float):
                bucket = int(pct)
                if bucket != last_reported[0]:
                    last_reported[0] = bucket
                    self.progress(25 + bucket * 0.45)
                    self.status(t("downloading_vlc", percent=bucket))

            apk_path = download_vlc_apk(apk_url, on_progress=on_dl_progress)
            self.progress(70)

            self.status(t("installing_vlc"))
            ok, output = adb_install_apk(address, apk_path)
            self.log(f"adb install: {output}")
            shutil.rmtree(os.path.dirname(apk_path), ignore_errors=True)

            if not ok:
                self.status(t("install_failed"))
                return False
            self.log(t("vlc_installed"))
            return True
        except Exception as exc:
            self.log(t("install_error", error=exc))
            self.status(t("install_failed"))
            return False

    def shutdown(self):
        if self.cast_browser is not None:
            try:
                pychromecast.discovery.stop_discovery(self.cast_browser)
            except Exception:
                pass
        if self.control_server is not None:
            try:
                self.control_server.shutdown()
            except Exception:
                pass


def main():
    set_language(load_config().get("language") or system_language())
    root = tk.Tk()
    app = CastApp(root)

    def on_close():
        app.shutdown()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
