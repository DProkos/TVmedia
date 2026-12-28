"""
TVmedia - Στέλνει ένα link βίντεο για αναπαραγωγή στο VLC της Android TV, μέσω ADB.

Βρίσκει αυτόματα τις Android TV στο δίκτυο (μέσω mDNS) για να πάρει την IP τους,
μετά στέλνει εντολή ADB που ανοίγει το VLC της τηλεόρασης με το link -- ακριβώς
σαν να το έκανες χειροκίνητα με το τηλεχειριστήριο.
"""

import hashlib
import hmac
import http.server
import ipaddress
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.error
import urllib.parse
import urllib.request
from tkinter import filedialog, messagebox, ttk

import pychromecast
import pystray
from PIL import Image

import channels
import library
import subsync
import winintegration
from i18n import LANGUAGES, get_language, set_language, system_language, t
from media_server import MediaServer, decode_subtitle as media_server_decode_subtitle
import ui_widgets as ui

try:
    from tkinterdnd2 import DND_FILES, DND_TEXT, TkinterDnD
except Exception:  # χωρίς drag & drop αν λείπει η βιβλιοθήκη
    TkinterDnD = None

APP_NAME = "TVmedia"
APP_VERSION = "1.8.5"

VLC_PACKAGE_ACTIVITY = "org.videolan.vlc/org.videolan.vlc.gui.video.VideoPlayerActivity"
VLC_PACKAGE_NAME = "org.videolan.vlc"

# Ο δικός μας player για Android TV (φάκελος android/). Το APK μπαίνει μέσα στο
# TVmedia και εγκαθίσταται/ενημερώνεται αυτόματα όταν το versionCode της TV
# είναι μικρότερο από αυτό.
PLAYER_PACKAGE = "com.dprokos.tvmedia"
PLAYER_ACTIVITY = f"{PLAYER_PACKAGE}/.PlayerActivity"
PLAYER_VERSION_CODE = 19
CHANNELS_MIN_PLAYER = 9  # από αυτή την έκδοση ο player δέχεται λίστα καναλιών
LIBRARY_MIN_PLAYER = 10  # ... και τη βιβλιοθήκη του video club
PLAYER_UPDATE_INTERVAL = 600  # δευτερόλεπτα ανάμεσα σε αυτόματες ενημερώσεις του player σε μία TV
LIBRARY_RESCAN_MS = 30 * 60 * 1000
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
LOG_PATH = os.path.join(os.path.dirname(CONFIG_PATH), "tvmedia.log")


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


def shell_quote(value: str) -> str:
    """Single quotes (POSIX shell quoting): το "adb shell" εκτελεί την εντολή μέσω
    του shell της συσκευής."""
    return "'" + value.replace("'", "'\\''") + "'"


def _am_start(address: str, shell_cmd: str, timeout: int) -> tuple[bool, str]:
    ok, output = adb_shell(address, shell_cmd, timeout=timeout)
    # Η απάντηση του "am start" περιέχει το ίδιο το URL, οπότε κοιτάμε μόνο για
    # γραμμές σφάλματος και όχι για τη λέξη "error" οπουδήποτε.
    failed = re.search(r"^(Error|Exception)", output, re.MULTILINE) is not None
    return ok and not failed, output or "OK"


def adb_play_vlc(address: str, url: str, timeout: int = 30, subtitle: str | None = None) -> tuple[bool, str]:
    shell_cmd = (
        f"am start -n {VLC_PACKAGE_ACTIVITY} "
        f"-a android.intent.action.VIEW -d {shell_quote(url)} -t 'video/*'"
    )
    if subtitle:  # το VLC δέχεται έναν υπότιτλο
        shell_cmd += f" --es subtitles_location {shell_quote(subtitle)}"
    return _am_start(address, shell_cmd, timeout)


def host_alive(host: str) -> bool:
    """Απαντά η συσκευή σε ping; (για να ξεχωρίσουμε «TV κλειστή» από «ADB κλειστό»)"""
    try:
        result = subprocess.run(["ping", "-n", "1", "-w", "1000", host], capture_output=True, text=True,
                                timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return "TTL=" in result.stdout.upper()


def arp_mac_address(host: str) -> str | None:
    """MAC μιας συσκευής του τοπικού δικτύου, από τον πίνακα ARP των Windows."""
    try:
        arp = subprocess.run(["arp", "-a", host], capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in arp.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == host:
            mac = parts[1].lower().replace("-", ":")
            if re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac) and mac not in ("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00"):
                return mac
    return None


def adb_mac_address(address: str) -> str | None:
    """MAC του WiFi ή του Ethernet της TV (για Wake-on-LAN)."""
    ok, output = adb_shell(address, "cat /sys/class/net/wlan0/address /sys/class/net/eth0/address 2>/dev/null")
    if ok:
        for mac in re.findall(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", output.lower()):
            if mac != "00:00:00:00:00:00":
                return mac
    # Το Android 11+ κρύβει τη MAC από το ADB.
    return arp_mac_address(address.rsplit(":", 1)[0])


# ---------- TVmedia Player χωρίς ADB (δέκτης της εφαρμογής στο τοπικό δίκτυο) ----------

DIRECT_PORT = 8770


def host_of(address: str) -> str:
    return address.rpartition(":")[0] or address


def _direct_request(host: str, path: str, payload: dict | None = None,
                    timeout: float = 5.0) -> dict | None:
    """GET (χωρίς payload) ή POST JSON στον δέκτη του TVmedia Player. None = δεν απάντησε."""
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(f"http://{host}:{DIRECT_PORT}{path}", data=data,
                                     headers={"Content-Type": "application/json"})
    try:
        with _DIRECT_OPENER.open(request, timeout=timeout) as response:
            body = json.loads(response.read(64 * 1024) or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read(64 * 1024) or b"{}")
        except ValueError:
            body = {}
        body.setdefault("ok", False)
        body.setdefault("error", f"HTTP {exc.code}")
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


# Χωρίς proxy: ο δέκτης είναι πάντα στο τοπικό δίκτυο.
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def direct_player_info(host: str, timeout: float = 1.5) -> dict | None:
    info = _direct_request(host, "/info", timeout=timeout)
    return info if info and info.get("app") == "tvmedia" else None


def direct_play(host: str, url: str, title: str = "", headers: dict | None = None,
                live_mirror: bool = False, subtitles: list | None = None) -> tuple[bool, str]:
    payload = {"url": url, "title": title, "live_mirror": live_mirror}
    if subtitles is not None:  # και κενή λίστα: σβήνει παλιούς υπότιτλους του ιστορικού
        payload["subtitles"] = subtitles
    for name, key in (("Referer", "referer"), ("Origin", "origin"), ("User-Agent", "user_agent")):
        if headers and headers.get(name):
            payload[key] = headers[name]
    reply = _direct_request(host, "/play", payload, timeout=10)
    if reply is None:
        return False, "no response"
    return bool(reply.get("ok")), str(reply.get("error", "ok"))


def direct_add_subtitle(host: str, url: str, lang: str | None, label: str | None,
                        replace: str | None = None) -> tuple[bool, str]:
    """Προσθέτει υπότιτλο στο βίντεο που παίζει ήδη ο TVmedia Player (από το ίδιο σημείο).
    replace: URL υποτίτλου που αντικαθίσταται (π.χ. από τη συγχρονισμένη του εκδοχή)."""
    payload = {"url": url}
    if replace:
        payload["replace"] = replace
    if lang:
        payload["lang"] = lang
    if label:
        payload["label"] = label
    reply = _direct_request(host, "/subtitle", payload, timeout=8)
    if reply is None:
        return False, "no response"
    return bool(reply.get("ok")), str(reply.get("error", "ok"))


def direct_resync_error(host: str, code: str) -> bool:
    """Λέει στην TV γιατί δεν έγινε ο αυτόματος συγχρονισμός που ζήτησε (το δείχνει στην οθόνη)."""
    reply = _direct_request(host, "/resync", {"error": code}, timeout=5)
    return bool(reply and reply.get("ok"))


def direct_send_channels(host: str, payload: dict) -> bool:
    """Στέλνει όλη τη λίστα καναλιών στον TVmedia Player (την κρατάει η TV)."""
    reply = _direct_request(host, "/channels", payload, timeout=15)
    return bool(reply and reply.get("ok"))


def direct_send_library(host: str, payload: dict) -> bool:
    """Στέλνει τη βιβλιοθήκη του video club στον TVmedia Player."""
    reply = _direct_request(host, "/library", payload, timeout=20)
    return bool(reply and reply.get("ok"))


def direct_status(host: str, timeout: float = 1.5) -> dict | None:
    """Τι παίζει τώρα ο TVmedia Player της TV. None = δεν απάντησε."""
    status = _direct_request(host, "/status", timeout=timeout)
    return status if status and "state" in status else None


def direct_control(host: str, action: str) -> bool:
    reply = _direct_request(host, "/control", {"action": action}, timeout=4)
    return bool(reply and reply.get("ok"))


def tv_alive_quick(address: str) -> bool:
    """Γρήγορος έλεγχος αν η TV είναι ανοιχτή (ADB ή Google Cast), χωρίς ping."""
    host = host_of(address)
    for port in (int(address.rpartition(":")[2] or DEFAULT_ADB_PORT), 8008, 8009):
        try:
            with socket.create_connection((host, port), timeout=0.6):
                return True
        except OSError:
            continue
    return False


def direct_stop(host: str) -> bool:
    reply = _direct_request(host, "/stop", {}, timeout=5)
    return bool(reply and reply.get("ok"))


def _local_ipv4_addresses() -> list[str]:
    addresses = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    try:  # η διεύθυνση της κύριας σύνδεσης (χωρίς να στέλνεται τίποτα)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.168.1.1", 9))
            addresses.add(sock.getsockname()[0])
    except OSError:
        pass
    return [a for a in addresses if a.startswith(("192.168.", "10.", "172.")) and not a.endswith(".1.1")]


def scan_direct_players(timeout: float = 1.0) -> list[tuple[str, str]]:
    """Ψάχνει TVmedia Player στο τοπικό δίκτυο (/24 κάθε κάρτας δικτύου). [(ip, όνομα)]"""
    hosts = []
    for local in _local_ipv4_addresses():
        prefix = local.rpartition(".")[0]
        hosts += [f"{prefix}.{i}" for i in range(1, 255) if f"{prefix}.{i}" != local]
    found: list[tuple[str, str]] = []
    lock = threading.Lock()

    def probe(host: str):
        try:
            with socket.create_connection((host, DIRECT_PORT), timeout=timeout):
                pass
        except OSError:
            return
        info = direct_player_info(host, timeout=2)
        if info:
            with lock:
                found.append((host, str(info.get("name") or host)))

    threads = [threading.Thread(target=probe, args=(h,), daemon=True) for h in hosts]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout + 3)
    return sorted(found)


def send_wake_on_lan(mac: str, host: str):
    """Στέλνει το "μαγικό πακέτο" (6×FF + 16×MAC) σε broadcast του δικτύου της TV."""
    packet = b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16
    subnet_broadcast = ".".join(host.split(".")[:3] + ["255"])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in ("255.255.255.255", subnet_broadcast, host):
            for port in (9, 7):
                try:
                    sock.sendto(packet, (target, port))
                except OSError:
                    pass


def adb_wake(address: str):
    """Ξυπνάει την TV αν είναι σε αδράνεια (αν είναι ήδη ανοιχτή, δεν κάνει τίποτα)."""
    adb_shell(address, "input keyevent KEYCODE_WAKEUP", timeout=10)


def adb_play_player(address: str, url: str, title: str = "", headers: dict | None = None,
                    live_mirror: bool = False, timeout: int = 30,
                    subtitles: list | None = None) -> tuple[bool, str]:
    """Ανοίγει το βίντεο στον TVmedia Player. Ο player στέλνει ο ίδιος τα headers
    (Referer κλπ.), οπότε δεν χρειάζεται το proxy του υπολογιστή."""
    parts = [f"am start -n {PLAYER_ACTIVITY} -a android.intent.action.VIEW -d {shell_quote(url)}"]
    if live_mirror:
        parts.append("--ez live_mirror true")
    extras = {"title": title}
    for name, extra in (("Referer", "referer"), ("Origin", "origin"), ("User-Agent", "user_agent")):
        extras[extra] = (headers or {}).get(name, "")
    if subtitles is not None:
        extras["subtitles"] = json.dumps(subtitles, ensure_ascii=True)
    for key, value in extras.items():
        if value:
            parts.append(f"--es {key} {shell_quote(value)}")
    return _am_start(address, " ".join(parts), timeout)


def adb_player_version(address: str) -> int | None:
    """versionCode του TVmedia Player στην TV: 0 αν δεν είναι εγκατεστημένος,
    None αν ο έλεγχος απέτυχε."""
    ok, output = adb_shell(address, f"dumpsys package {PLAYER_PACKAGE}", timeout=20)
    if not ok:
        return None
    match = re.search(r"versionCode=(\d+)", output)
    return int(match.group(1)) if match else 0


def adb_stop_players(address: str) -> tuple[bool, str]:
    adb_shell(address, f"am force-stop {PLAYER_PACKAGE}", timeout=10)
    return adb_stop_vlc(address)


def bundled_player_apk() -> str | None:
    """Το APK του TVmedia Player: μέσα στο exe, ή το build του φακέλου android/."""
    if getattr(sys, "frozen", False):
        candidates = [os.path.join(sys._MEIPASS, "apk", "TVmediaPlayer.apk")]
    else:
        candidates = [
            resource_path(os.path.join("apk", "TVmediaPlayer.apk")),
            resource_path(os.path.join("android", "app", "build", "outputs", "apk", "release", "app-release.apk")),
        ]
    return next((path for path in candidates if os.path.isfile(path)), None)


# ---------- Τοπικός server για την επέκταση browser ----------

def _make_control_handler(app: "CastApp"):
    """HTTP handler (μόνο σε 127.0.0.1) που δέχεται POST /play {"url": ...} μόνο από
    την επέκταση browser — όχι από οποιαδήποτε ιστοσελίδα."""

    class ControlHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _origin_allowed(self) -> bool:
            # Οι ιστοσελίδες στέλνουν πάντα Origin: απορρίπτουμε όσες δεν είναι η επέκταση.
            # Χωρίς Origin = επέκταση (ο Chrome δεν το στέλνει σε GET με host permissions)
            # ή πρόγραμμα του ίδιου υπολογιστή.
            origin = self.headers.get("Origin")
            if origin is None or origin.startswith(ALLOWED_ORIGIN_PREFIXES):
                return True
            app.log(t("request_rejected", origin=origin[:100], path=self.path[:60]))
            return False

        def _reply(self, status: int, body: dict | None = None):
            if status >= 400 and status != 403 and self.path != "/ipc":  # τα 403 καταγράφονται ήδη
                app.log(t("request_failed", status=status, path=self.path.split("?")[0][:60],
                          error=(body or {}).get("error", "")))
            self.send_response(status)
            if self.headers.get("Origin", "").startswith(ALLOWED_ORIGIN_PREFIXES):
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
            if body is not None:
                payload = json.dumps(body).encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            else:
                self.end_headers()

        def _target(self, data: dict) -> str | None:
            """Η TV που διάλεξε ο χρήστης στην επέκταση (IP ή IP:θύρα)."""
            target = str(data.get("target", "")).strip()
            if not target:
                return None
            target = normalize_address(target)
            return target if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}:[0-9]{1,5}", target) else None

        def do_GET(self):
            split = urllib.parse.urlsplit(self.path)
            if split.path != "/tvs":
                self._reply(404, {"ok": False, "error": "not found"})
                return
            if not self._origin_allowed():
                self._reply(403, {"ok": False, "error": "forbidden"})
                return
            refresh = urllib.parse.parse_qs(split.query).get("refresh", ["0"])[0] == "1"
            self._reply(200, app.tv_choices(refresh))

        def do_OPTIONS(self):
            self._reply(204 if self._origin_allowed() else 403)

        def _read_json(self, limit: int = 64 * 1024) -> dict:
            try:
                length = min(int(self.headers.get("Content-Length", 0) or 0), limit)
                data = json.loads(self.rfile.read(length) or b"{}")
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

        def _handle_ipc(self):
            # Από δεύτερη εκκίνηση του TVmedia (π.χ. δεξί κλικ σε αρχείο). Το token
            # βρίσκεται μόνο στις ρυθμίσεις του χρήστη, οπότε καμία σελίδα δεν το ξέρει.
            if not hmac.compare_digest(self.headers.get("X-TVmedia-Token", ""), app.ipc_token):
                self._reply(403, {"ok": False, "error": "forbidden"})
                return
            data = self._read_json()
            source = str(data.get("source", "")).strip()
            if data.get("action") == "play" and source:
                app.ui_queue.put(lambda: app.receive_external_source(source))
            else:
                app.ui_queue.put(app.show_window)
            self._reply(200, {"ok": True})

        def _handle_mirror(self):
            """Μετάδοση καρτέλας από την επέκταση: start → πολλά chunk (WebM) → stop."""
            split = urllib.parse.urlsplit(self.path)
            session = urllib.parse.parse_qs(split.query).get("session", [""])[0]
            media = app._media()

            if split.path == "/mirror/start":
                data = self._read_json()
                title = str(data.get("title", "")).strip()[:200]
                target = self._target(data)
                if app.busy.is_set():
                    self._reply(409, {"ok": False, "error": "busy"})
                    return
                token = media.create_live()
                app.ui_queue.put(lambda: app.start_mirror(token, title, target))
                self._reply(200, {"ok": True, "session": token})
                return

            stream = media.live(session)
            if split.path == "/mirror/stop":
                media.close_live(session)
                self._reply(200, {"ok": True})
            elif split.path == "/mirror/chunk":
                length = int(self.headers.get("Content-Length", 0) or 0)
                if stream is None or stream.closed or not 0 < length <= 32 * 1024 * 1024:
                    self.rfile.read(min(length, 32 * 1024 * 1024))
                    self._reply(410, {"ok": False, "error": "stopped"})  # η επέκταση σταματά
                    return
                stream.append(self.rfile.read(length))
                self._reply(200, {"ok": True})
            else:
                self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path == "/ipc":
                self._handle_ipc()
                return
            if self.path.startswith("/mirror/"):
                if not self._origin_allowed():
                    self._reply(403, {"ok": False, "error": "forbidden"})
                    return
                self._handle_mirror()
                return
            if self.path == "/ext-log":  # διάγνωση: βήματα της επέκτασης στις λεπτομέρειες
                if self._origin_allowed():
                    text = str(self._read_json().get("msg", ""))[:300].replace("\n", " ")
                    app.log(f"[ext] {text}")
                self._reply(204)
                return
            if self.path == "/library/add":  # «Στο Video club» από την επέκταση
                if not self._origin_allowed():
                    self._reply(403, {"ok": False, "error": "forbidden"})
                    return
                data = self._read_json()
                url = str(data.get("url", "")).strip()
                if not url.lower().startswith(("http://", "https://")) or len(url) > 2000 or "\n" in url:
                    self._reply(400, {"ok": False, "error": "invalid url"})
                    return
                clean = lambda key, n: re.sub(r"[\r\n]", " ", str(data.get(key) or "")).strip()[:n]
                source = {"url": url, "source_title": clean("title", 300), "page": clean("page", 2000),
                          "referer": clean("referer", 1000), "origin": clean("origin", 1000),
                          "user_agent": clean("userAgent", 500), "subtitles": clean_subtitles(data.get("subtitles"))}
                self._reply(*app.add_web_to_library(source))
                return
            if self.path == "/subtitle":  # υπότιτλοι από την επέκταση στο βίντεο που παίζει
                if not self._origin_allowed():
                    self._reply(403, {"ok": False, "error": "forbidden"})
                    return
                data = self._read_json(limit=6 * 1024 * 1024)
                text = data.get("text")
                if not isinstance(text, str) or not text.strip():
                    self._reply(400, {"ok": False, "error": "no text"})
                    return
                clean = lambda key, n: re.sub(r"[\r\n]", " ", str(data.get(key) or "")).strip()[:n] or None
                ok, info = app.send_subtitle(text, clean("name", 120) or "subtitles", clean("lang", 8),
                                             clean("label", 60), self._target(data))
                self._reply(200 if ok else 409, {"ok": ok, "tv": info} if ok else {"ok": False, "error": info})
                return
            if self.path != "/play":
                self._reply(404, {"ok": False, "error": "not found"})
                return
            if not self._origin_allowed():
                self._reply(403, {"ok": False, "error": "forbidden"})
                return

            data = self._read_json()
            url = str(data.get("url", "")).strip()

            if not url.lower().startswith(("http://", "https://")):
                self._reply(400, {"ok": False, "error": "invalid url"})
                return
            if app.busy.is_set():
                self._reply(409, {"ok": False, "error": "busy"})
                return

            # Η σελίδα/iframe από την οποία φορτώθηκε το βίντεο. Πολλοί servers
            # δίνουν το βίντεο μόνο με αυτά τα headers (βλ. _play_worker).
            headers = {}
            for field, name in (("referer", "Referer"), ("origin", "Origin"), ("userAgent", "User-Agent")):
                value = str(data.get(field, "")).strip()
                if value and "\r" not in value and "\n" not in value and len(value) < 1000:
                    headers[name] = value

            title = str(data.get("title", "")).strip()[:200]
            target = self._target(data)
            subtitles = clean_subtitles(data.get("subtitles"))
            app.ui_queue.put(lambda: app.receive_external_source(url, headers, title, target, subtitles))
            self._reply(200, {"ok": True})

    return ControlHandler


# ---------- Παράθυρο ----------

def is_url(text: str) -> bool:
    return text.lower().startswith(("http://", "https://", "rtsp://", "rtmp://"))


# ---------- Υπότιτλοι ----------

SUBTITLE_EXTENSIONS = winintegration.SUBTITLE_EXTENSIONS
_SUBTITLE_LANGUAGES = (
    ("el", "Ελληνικά", r"el|gr|gre|ell|greek|ellinika|ελληνικα|ελληνικά"),
    ("en", "English", r"en|eng|english"),
    ("es", "Español", r"es|spa|spanish"),
    ("fr", "Français", r"fr|fre|fra|french"),
    ("de", "Deutsch", r"de|ger|deu|german"),
    ("it", "Italiano", r"it|ita|italian"),
    ("tr", "Türkçe", r"tr|tur|turkish"),
)


def subtitle_language(text: str) -> tuple[str | None, str | None]:
    """(κωδικός, όνομα) γλώσσας από όνομα αρχείου ή ετικέτα, π.χ. "Movie.el.srt" → ("el", "Ελληνικά")."""
    for code, label, words in _SUBTITLE_LANGUAGES:
        if re.search(rf"(^|[^a-zα-ω])({words})([^a-zα-ω]|$)", text, re.IGNORECASE):
            return code, label
    return None, None


def is_subtitle_file(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in SUBTITLE_EXTENSIONS and os.path.isfile(path)


def find_local_subtitles(video_path: str) -> list[str]:
    """Αρχεία υποτίτλων για ένα τοπικό βίντεο: με το ίδιο όνομα (Ταινία.srt, Ταινία.el.srt,
    Ταινία_greek.srt) ή, αν είναι το μόνο βίντεο του φακέλου, όλοι οι υπότιτλοι του φακέλου."""
    folder = os.path.dirname(os.path.abspath(video_path))
    stem = os.path.splitext(os.path.basename(video_path))[0].lower()
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    videos = [n for n in names if os.path.splitext(n)[1].lower() in winintegration.VIDEO_EXTENSIONS]
    found = []
    for name in sorted(names):
        base, ext = os.path.splitext(name)
        if ext.lower() not in SUBTITLE_EXTENSIONS:
            continue
        base = base.lower()
        same_name = base == stem or (base.startswith(stem) and base[len(stem):len(stem) + 1] in (".", "_"))
        if same_name or len(videos) == 1:
            found.append(os.path.join(folder, name))
    return found[:10]


def library_title(item: dict) -> str:
    """«Τίτλος (2015)» ή «Σειρά S01E02» για μηνύματα."""
    if item.get("type") == "episode":
        return f"{item.get('series') or item.get('title')} S{item.get('season', 0):02d}E{item.get('episode', 0):02d}"
    return f"{item.get('title')}" + (f" ({item['year']})" if item.get("year") else "")


def clean_subtitles(items) -> list[dict]:
    """Υπότιτλοι από την επέκταση: [{url, lang, label}] — μόνο http(s), με όρια μεγέθους."""
    result = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url", "")).strip()
        if not url.lower().startswith(("http://", "https://")) or len(url) > 2000 or any(c in url for c in "\r\n"):
            continue
        sub = {"url": url}
        for key, limit in (("lang", 8), ("label", 60)):
            value = str(item.get(key) or "").strip()
            if value and "\r" not in value and "\n" not in value:
                sub[key] = value[:limit]
        result.append(sub)
        if len(result) >= 20:
            break
    return result


def url_works_without_headers(url: str) -> bool:
    """Ελέγχει αν ο server δίνει το βίντεο σε σκέτο client όπως το VLC (χωρίς
    Referer/cookies της σελίδας). Αν όχι, χρειάζεται το proxy του MediaServer."""
    request = urllib.request.Request(url, headers={"User-Agent": "VLC/3.0.20 LibVLC/3.0.20", "Range": "bytes=0-1023"})
    try:
        with urllib.request.urlopen(request, timeout=8) as resp:
            resp.read(1024)
            return resp.status in (200, 206)
    except Exception:
        return False


def looks_like_web_page(url: str, headers: dict | None = None) -> bool:
    """True αν το link είναι ιστοσελίδα (HTML), π.χ. σελίδα embed ενός player, και
    όχι το ίδιο το βίντεο. Σε αποτυχία ελέγχου επιστρέφει False (δοκιμάζουμε κανονικά)."""
    if not url.lower().startswith(("http://", "https://")):
        return False
    request_headers = {"User-Agent": "Mozilla/5.0", "Range": "bytes=0-1023"}
    request_headers.update(headers or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=request_headers), timeout=6) as resp:
            content_type = resp.headers.get("Content-Type", "").lower()
            head = resp.read(512).lstrip().lower()
    except Exception:
        return False
    return "text/html" in content_type or head.startswith((b"<!doctype html", b"<html"))


def source_name(source: str) -> str:
    return os.path.basename(source) if os.path.isfile(source) else source


class CastApp:
    def __init__(self, root: tk.Tk, ipc_token: str, start_hidden: bool = False):
        self.root = root
        self.ipc_token = ipc_token
        self._wol_tried = False
        ui.init_scale(root)
        ui.apply_theme(root)
        self.root.geometry(f"{ui.px(660)}x{ui.px(760)}")
        self.root.minsize(ui.px(520), ui.px(600))

        try:
            self.root.iconbitmap(resource_path("logo.ico"))
        except tk.TclError:
            pass

        self.devices: dict[str, str] = {}  # εμφανιζόμενο όνομα -> διεύθυνση ADB
        self.tv_status: dict[str, dict] = {}  # διεύθυνση -> τι παίζει (από τον TVmedia Player)
        self.channels_window = None
        self._channels_payload = channels.payload(channels.load())
        self._channels_tried: dict[str, tuple[str, float]] = {}  # διεύθυνση -> (έκδοση λίστας, πότε)
        self._channels_lock = threading.Lock()
        self.library_window = None
        self._library_data = library.load()
        self._library_scanning = False
        self._library_tried: dict[str, tuple[str, float]] = {}
        self._library_urls: dict[str, tuple[str, list]] = {}  # URL στην TV -> (αρχείο, υπότιτλοι)
        self._library_lock = threading.Lock()
        self._last_tv_url: dict[str, str] = {}
        # Ο αρχικός υπότιτλος πίσω από κάθε link υποτίτλου που πήρε μια TV (για τον
        # συγχρονισμό από την TV: γίνεται πάντα από τον αρχικό, όχι από διορθωμένο).
        self._sub_sources: dict[str, dict] = {}
        self._sub_lock = threading.Lock()
        self._resync_seen: dict[str, object] = {}
        self._autosync_started: dict[tuple, float] = {}
        self._stopping = threading.Event()
        self.cast_browser = None
        self.ui_queue: queue.Queue = queue.Queue()
        self.control_server: http.server.ThreadingHTTPServer | None = None
        self.media_server: MediaServer | None = None
        self._media_lock = threading.Lock()
        self._player_update_lock = threading.Lock()
        self._player_update_checked: dict[str, float] = {}
        self.busy = threading.Event()
        self.discovering = False
        self.hidden = False
        self.tray: pystray.Icon | None = None
        self.language_var = tk.StringVar(value=get_language())

        self._build_menu()
        self._build_ui()

        last_address = load_config().get("last_address")
        if last_address:
            self._set_address(last_address)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self._drain_ui_queue)
        self._start_control_server()
        # Ο server των αρχείων ακούει από την αρχή: έτσι τα κινητά βρίσκουν μόνα τους τον υπολογιστή.
        threading.Thread(target=self._media, daemon=True).start()
        self._start_tray()
        self._sync_context_menu()
        self.refresh_devices()
        threading.Thread(target=self._poll_tvs, daemon=True).start()
        self._schedule_library_scan(10_000)  # νέα αρχεία στους φακέλους του video club

        if start_hidden:
            self.hide_window()
        else:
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

    def notify(self, message: str):
        """Ειδοποίηση των Windows — μόνο όταν το παράθυρο είναι κρυμμένο στο tray."""
        if self.hidden and self.tray is not None:
            try:
                self.tray.notify(message, APP_NAME)
            except Exception:
                pass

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

    # ---------- Tray ----------
    def _tray_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(t("tray_open"), lambda: self.ui(self.show_window), default=True),
            pystray.MenuItem(t("tray_stop"), lambda: self.ui(self.stop_vlc)),
            pystray.MenuItem(t("tray_settings"), lambda: self.ui(self.show_settings)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(t("tray_exit"), lambda: self.ui(self.quit_app)),
        )

    def _start_tray(self):
        try:
            image = Image.open(resource_path("logo.png"))
            self.tray = pystray.Icon(APP_NAME, image, APP_NAME, self._tray_menu())
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception as exc:
            self.tray = None
            self._log_detail(t("internal_error", error=exc))

    def show_window(self):
        self.hidden = False
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def hide_window(self):
        self.hidden = True
        self.root.withdraw()

    def on_close(self):
        if self.tray is not None and load_config().get("close_to_tray", True):
            self.hide_window()
            if not load_config().get("tray_notice_shown"):
                update_config(tray_notice_shown=True)
                self.tray.notify(t("tray_notice"), APP_NAME)
        else:
            self.quit_app()

    def quit_app(self):
        self.shutdown()
        self.root.destroy()

    # ---------- UI ----------
    def _build_menu(self):
        menubar = tk.Menu(self.root)
        language_menu = tk.Menu(menubar, tearoff=0)
        for code, name in LANGUAGES.items():
            language_menu.add_radiobutton(
                label=name, value=code, variable=self.language_var, command=self._change_language
            )
        menubar.add_cascade(label="Language / Γλώσσα", menu=language_menu)
        menubar.add_command(label=t("menu_settings"), command=self.show_settings)
        tv_menu = tk.Menu(menubar, tearoff=0)
        tv_menu.add_command(label=t("menu_channels"), command=self.open_channels)
        tv_menu.add_command(label=t("menu_library"), command=self.open_library)
        tv_menu.add_command(label=t("menu_install_player"), command=self.install_player)
        menubar.add_cascade(label=t("menu_tv"), menu=tv_menu)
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
        details_visible = self.details_visible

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
        if details_visible:
            self._toggle_details()
        # Οι περιγραφές του video club (TMDB) έρχονται στη γλώσσα της εφαρμογής: ξανά τώρα,
        # όχι στην επόμενη σάρωση (30 λεπτά).
        if load_config().get("library_folders"):
            self.scan_library(False, quiet=True)
        self._set_busy(self.busy.is_set())
        if self.discovering:
            self.refresh_btn.state(["disabled"])
            self.status_var.set(t("searching_tvs"))
        else:
            self.status_var.set(t("ready"))

        if self.tray is not None:
            self.tray.menu = self._tray_menu()
            self.tray.update_menu()
        self._sync_context_menu()

    def show_about(self):
        current = getattr(self, "about_window", None)
        if current is not None and current.winfo_exists():
            current.deiconify()
            current.lift()
            current.focus_force()
            return
        dialog = ui.dark_dialog(self.root, t("about_title", app=APP_NAME), resource_path("logo.ico"))
        self.about_window = dialog
        dialog.configure(padx=ui.px(32), pady=ui.px(24))
        dialog.resizable(False, False)
        dialog.transient(self.root)

        try:
            logo_img = tk.PhotoImage(file=resource_path("logo.png"))
            factor = max(1, round(logo_img.width() / ui.px(72)))
            logo_img = logo_img.subsample(factor, factor)
            logo_label = tk.Label(dialog, image=logo_img, bg=ui.BG)
            logo_label.image = logo_img  # κρατάμε reference, αλλιώς το GC το σβήνει
            logo_label.pack(pady=(0, ui.px(10)))
        except tk.TclError:
            pass

        tk.Label(dialog, text=APP_NAME, bg=ui.BG, fg=ui.TEXT, font=ui.FONT_TITLE).pack()
        tk.Label(dialog, text=t("about_version", version=APP_VERSION), bg=ui.BG, fg=ui.MUTED,
                 font=ui.FONT).pack(pady=(ui.px(2), ui.px(12)))
        tk.Label(dialog, text=t("about_author"), bg=ui.BG, fg=ui.TEXT, font=ui.FONT).pack()
        tk.Label(dialog, text=t("about_desc"), bg=ui.BG, fg=ui.MUTED, font=ui.FONT, wraplength=ui.px(300),
                 justify="center").pack(pady=(ui.px(8), ui.px(20)))
        ui.FlatButton(dialog, t("close"), dialog.destroy, kind="primary", padx=24).pack()
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        self._center(dialog)
        dialog.grab_set()

    def _center(self, dialog: tk.Toplevel):
        dialog.update_idletasks()
        if self.hidden:
            x = (dialog.winfo_screenwidth() - dialog.winfo_width()) // 2
            y = (dialog.winfo_screenheight() - dialog.winfo_height()) // 2
        else:
            x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
            y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _build_ui(self):
        """Κύριο παράθυρο: τι θα παίξει (πάνω), οι τηλεοράσεις του σπιτιού με αυτό που παίζει
        η καθεμία (κέντρο), κατάσταση και λεπτομέρειες (κάτω)."""
        self.root.title(t("window_title", app=APP_NAME))
        self.root.configure(bg=ui.BG)
        self.tiles: dict[str, ui.TvTile] = {}

        header = tk.Frame(self.root, bg=ui.BG)
        header.pack(fill="x", padx=ui.px(18), pady=(ui.px(14), ui.px(10)))
        try:
            logo = tk.PhotoImage(file=resource_path("logo.png"))
            factor = max(1, round(logo.width() / ui.px(28)))
            logo = logo.subsample(factor, factor)
            logo_label = tk.Label(header, image=logo, bg=ui.BG)
            logo_label.image = logo
            logo_label.pack(side="left", padx=(0, ui.px(10)))
        except tk.TclError:
            pass
        tk.Label(header, text=APP_NAME, bg=ui.BG, fg=ui.TEXT, font=ui.FONT_TITLE).pack(side="left")
        nav = ui.FlowRow(header, gap=4)
        nav.pack(side="left", fill="x", expand=True, padx=(ui.px(16), 0))
        self.refresh_btn = ui.FlatButton(nav, t("tv_search_btn"), self.refresh_devices, kind="ghost", font=ui.FONT)
        nav.add(ui.FlatButton(nav, t("library_btn"), self.open_library, kind="ghost", font=ui.FONT),
                ui.FlatButton(nav, t("channels_btn"), self.open_channels, kind="ghost", font=ui.FONT),
                self.refresh_btn)

        # ---------- τι θα παίξει ----------
        source = tk.Frame(self.root, bg=ui.SURFACE, padx=ui.px(16), pady=ui.px(14))
        source.pack(fill="x", padx=ui.px(18))
        tk.Label(source, text=t("source_title"), bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL,
                 anchor="w").pack(fill="x")
        row = tk.Frame(source, bg=ui.SURFACE)
        row.pack(fill="x", pady=(ui.px(6), ui.px(10)))
        self.url_entry = tk.Entry(row, bg=ui.BG, fg=ui.TEXT, insertbackground=ui.TEXT, relief="flat",
                                  font=ui.FONT, highlightthickness=1, highlightbackground=ui.LINE,
                                  highlightcolor=ui.ACCENT, selectbackground=ui.ACCENT)
        self.url_entry.pack(side="left", fill="x", expand=True, ipady=ui.px(6))
        self.url_entry.bind("<Return>", lambda e: self.play_via_vlc())
        ui.FlatButton(row, t("paste_btn"), self.paste_url).pack(side="left", padx=(ui.px(8), 0))
        ui.FlatButton(row, t("browse_btn"), self.browse_file).pack(side="left", padx=(ui.px(6), 0))

        actions = tk.Frame(source, bg=ui.SURFACE)
        actions.pack(fill="x")
        self.stop_btn = ui.FlatButton(actions, t("stop_btn"), self.stop_vlc, font=ui.FONT_BIG, pady=8)
        self.stop_btn.pack(side="right", padx=(ui.px(8), 0))
        # Το όνομα της TV στο κουμπί μπορεί να είναι μεγάλο: κόβεται με «…» αντί να σπρώχνει το Stop.
        self.play_btn = ui.FlatButton(actions, t("play_btn"), self.play_via_vlc, kind="primary",
                                      font=ui.FONT_BIG, pady=8, width=1)
        self.play_btn.pack(side="left", fill="x", expand=True)
        self.play_btn.bind("<Configure>", lambda e: self._fit_play_text(), add="+")
        self.drop_hint_label = ui.ElidedLabel(source, text=t("drop_hint"), bg=ui.SURFACE, fg=ui.DIM,
                                           font=ui.FONT_SMALL)
        self.drop_hint_label.pack(fill="x", pady=(ui.px(10), 0))

        # ---------- κάτω μέρος (πριν από τις TV, για να κρατάει πάντα τον χώρο του) ----------
        bottom = tk.Frame(self.root, bg=ui.BG)
        bottom.pack(fill="x", side="bottom")
        self.progress_bar = ui.ProgressLine(bottom)
        self.progress_bar.pack(fill="x")
        status_row = tk.Frame(bottom, bg=ui.BG)
        status_row.pack(fill="x", padx=ui.px(18), pady=(ui.px(6), ui.px(10)))
        self.status_var = tk.StringVar(value=t("searching_tvs"))
        self.details_btn = ui.FlatButton(status_row, t("details_show"), self._toggle_details, kind="ghost",
                                         font=ui.FONT_SMALL, padx=6, pady=2)
        self.details_btn.pack(side="right")
        ui.FlatButton(status_row, t("ext_short_edge"), lambda: self.install_extension("edge"), kind="ghost",
                      font=ui.FONT_SMALL, padx=6, pady=2).pack(side="right")
        ui.FlatButton(status_row, t("ext_short_chrome"), lambda: self.install_extension("chrome"), kind="ghost",
                      font=ui.FONT_SMALL, padx=6, pady=2).pack(side="right")
        # Τελευταίο: παίρνει ό,τι χώρο μένει και κόβεται με «…» (δεν πέφτει πάνω στα κουμπιά).
        ui.ElidedLabel(status_row, textvariable=self.status_var, bg=ui.BG, fg=ui.MUTED,
                       font=ui.FONT_SMALL).pack(side="left", fill="x", expand=True, padx=(0, ui.px(8)))

        self.details_frame = tk.Frame(self.root, bg=ui.BG)
        details_header = tk.Frame(self.details_frame, bg=ui.BG)
        details_header.pack(fill="x")
        tk.Label(details_header, text=t("details_label"), bg=ui.BG, fg=ui.MUTED,
                 font=ui.FONT_SMALL).pack(side="left")
        ui.FlatButton(details_header, t("clear_btn"), self._clear_details, kind="ghost", font=ui.FONT_SMALL,
                      padx=6, pady=1).pack(side="right")
        self.details_text = tk.Text(self.details_frame, height=8, state="disabled", wrap="word", bg=ui.SURFACE,
                                    fg=ui.MUTED, insertbackground=ui.TEXT, relief="flat", font=ui.FONT_SMALL,
                                    padx=ui.px(8), pady=ui.px(6), highlightthickness=0, selectbackground=ui.ACCENT)
        self.details_text.pack(fill="both", expand=True, pady=(ui.px(4), 0))
        self.details_visible = False

        # ---------- τηλεοράσεις ----------
        tvs_header = tk.Frame(self.root, bg=ui.BG)
        tvs_header.pack(fill="x", padx=ui.px(18), pady=(ui.px(18), ui.px(8)))
        tk.Label(tvs_header, text=t("tvs_title"), bg=ui.BG, fg=ui.TEXT, font=ui.FONT_BIG).pack(side="left")
        manual = tk.Frame(tvs_header, bg=ui.BG)
        manual.pack(side="right")
        tk.Label(manual, text=t("manual_address"), bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL).pack(side="left")
        self.adb_address_entry = tk.Entry(manual, width=18, bg=ui.SURFACE, fg=ui.TEXT, insertbackground=ui.TEXT,
                                          relief="flat", font=ui.FONT_SMALL, highlightthickness=1,
                                          highlightbackground=ui.LINE, highlightcolor=ui.ACCENT)
        self.adb_address_entry.pack(side="left", padx=(ui.px(6), 0), ipady=ui.px(3))
        self.adb_address_entry.bind("<Return>", lambda e: self.play_via_vlc())
        self.adb_address_entry.bind("<KeyRelease>", lambda e: self._sync_selection())

        # Οι TV σε περιοχή με κύλιση: σε μικρό παράθυρο δεν κόβεται καμία.
        tv_area = tk.Frame(self.root, bg=ui.BG)
        tv_area.pack(fill="both", expand=True, padx=ui.px(18))
        self.tv_canvas = tk.Canvas(tv_area, bg=ui.BG, highlightthickness=0, bd=0)
        self.tv_scroll = ttk.Scrollbar(tv_area, orient="vertical", command=self.tv_canvas.yview)
        self.tv_canvas.configure(yscrollcommand=self.tv_scroll.set)
        self.tv_canvas.pack(side="left", fill="both", expand=True)
        self.tv_grid = tk.Frame(self.tv_canvas, bg=ui.BG)
        self._tv_window = self.tv_canvas.create_window(0, 0, window=self.tv_grid, anchor="nw")
        self.tv_canvas.bind("<Configure>", self._tv_canvas_resized)
        self.tv_grid.bind("<Configure>", lambda e: self._tv_scroll_update())
        self.root.bind_all("<MouseWheel>", self._tv_wheel, add="+")
        self.tvs_empty = tk.Label(self.tv_grid, text=t("tvs_empty"), bg=ui.BG, fg=ui.MUTED, font=ui.FONT,
                                  justify="left", anchor="nw", wraplength=ui.px(520))

        self._enable_clipboard(self.url_entry)
        self._enable_clipboard(self.adb_address_entry)
        self._enable_clipboard(self.details_text, readonly=True)
        self._enable_drop(self.root)
        self._rebuild_tiles()

    # ---------- Τηλεοράσεις: «οθόνες» με αυτό που παίζει η καθεμία ----------

    def _tile_texts(self) -> dict:
        keys = ("state_playing", "state_paused", "state_buffering", "state_ended", "state_idle",
                "state_no_player", "state_offline", "state_checking", "casting", "live", "install",
                "screen_idle", "screen_no_player", "screen_off", "no_adb")
        return {key: t(f"tv_{key}") for key in keys}

    def _tv_entries(self) -> dict[str, str]:
        """διεύθυνση -> όνομα: όσες βρέθηκαν τώρα + όσες ξέρουμε από πριν."""
        entries = dict(load_config().get("known_tvs", {}))
        for label, address in self.devices.items():
            entries[address] = label.rsplit("  (", 1)[0]
        # Όνομα που έδωσε ο χρήστης (δεξί κλικ → Μετονομασία): δεν το σβήνει η αναζήτηση.
        for address, name in load_config().get("tv_names", {}).items():
            if address in entries and name:
                entries[address] = name
        return dict(sorted(entries.items(), key=lambda item: item[1].casefold()))

    def _rebuild_tiles(self):
        entries = self._tv_entries()
        for address in list(self.tiles):
            if address not in entries:
                self.tiles.pop(address).destroy()
        texts = self._tile_texts()
        for address, name in entries.items():
            tile = self.tiles.get(address)
            if tile is None:
                tile = ui.TvTile(self.tv_grid, address, name, texts, on_select=self._set_address,
                                 on_toggle=self._tv_toggle, on_stop=self._tv_stop, on_install=self._tv_install,
                                 on_adb_info=self.show_adb_info, on_menu=self._tv_menu)
                tile.update_status(self.tv_status.get(address, {"kind": "checking"}))
                self.tiles[address] = tile
            elif tile.name != name:
                tile.name = name
                tile.name_label.configure(text=name)
        self._layout_tiles()
        self._sync_selection()

    def _tv_menu(self, address: str, event):
        self._set_address(address)
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label=t("tv_rename"), command=lambda: self._rename_tv(address))
        menu.add_command(label=t("tv_delete"), command=lambda: self._forget_tv(address))
        menu.tk_popup(event.x_root, event.y_root)

    def _rename_tv(self, address: str):
        import channels_ui
        tile = self.tiles.get(address)
        current = tile.name if tile else host_of(address)
        name = channels_ui.ask_text(self.root, t("tv_rename_title"), t("tv_rename_prompt"), current,
                                    icon=resource_path("logo.ico"), enable_clipboard=self._enable_clipboard)
        if name is None:
            return
        names = dict(load_config().get("tv_names", {}))
        if name.strip():
            names[address] = name.strip()
        else:
            names.pop(address, None)  # κενό: ξανά το αρχικό όνομα της συσκευής
        update_config(tv_names=names)
        self._rebuild_tiles()

    def _forget_tv(self, address: str):
        """Βγάζει μια συσκευή από τη λίστα (π.χ. κινητό που συνδέθηκε μία φορά)."""
        tile = self.tiles.get(address)
        name = tile.name if tile else host_of(address)
        if not messagebox.askyesno(t("tv_delete_title"), t("tv_delete_q", name=name), parent=self.root):
            return
        cfg = load_config()
        known = dict(cfg.get("known_tvs", {}))
        known.pop(address, None)
        names = dict(cfg.get("tv_names", {}))
        names.pop(address, None)
        macs = dict(cfg.get("tv_macs", {}))
        macs.pop(host_of(address), None)
        changes = {key: "" for key in ("default_tv_address", "last_address") if cfg.get(key) == address}
        update_config(known_tvs=known, tv_names=names, tv_macs=macs, **changes)
        self.devices = {label: a for label, a in self.devices.items() if a != address}
        self.tv_status.pop(address, None)
        typed = self.adb_address_entry.get().strip()
        if typed and normalize_address(typed) == address:
            self._set_address("")
        self._rebuild_tiles()
        self._log_detail(t("tv_deleted", name=name))

    def _tv_canvas_resized(self, event):
        self.tv_canvas.itemconfigure(self._tv_window, width=event.width)
        self._layout_tiles()
        self._tv_scroll_update()

    def _tv_scroll_update(self):
        """Η μπάρα κύλισης φαίνεται μόνο όταν οι TV δεν χωράνε."""
        canvas = self.tv_canvas
        canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), self.tv_grid.winfo_reqheight()))
        overflow = self.tv_grid.winfo_reqheight() > canvas.winfo_height() + 1
        if overflow and not self.tv_scroll.winfo_ismapped():
            self.tv_scroll.pack(side="right", fill="y", padx=(ui.px(6), 0), before=canvas)
        elif not overflow and self.tv_scroll.winfo_ismapped():
            self.tv_scroll.pack_forget()
            canvas.yview_moveto(0)

    def _tv_wheel(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget is None or not str(widget).startswith(str(self.tv_canvas)):
            return
        if self.tv_scroll.winfo_ismapped():
            self.tv_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _fit_play_text(self):
        """Το «Play στην «…»» να χωράει στο κουμπί (μεγάλα ονόματα TV)."""
        full = getattr(self, "_play_full", None)
        if full is None:
            return
        button = self.play_btn
        available = button.winfo_width() - 2 * ui.px(12) - 4
        font = tkfont.Font(font=button.cget("font"))
        text = full
        if available > 20 and font.measure(text) > available:
            while len(text) > 4 and font.measure(text + "…»") > available:
                text = text[:-1]
            text = text.rstrip() + ("…»" if full.endswith("»") else "…")
        if button.cget("text") != text:
            button.configure(text=text)

    def _layout_tiles(self):
        width = self.tv_canvas.winfo_width()
        columns = max(1, min(3, width // ui.px(250))) if width > 1 else 2
        if not self.tiles:
            self.tvs_empty.grid(row=0, column=0, sticky="nw")
            return
        self.tvs_empty.grid_forget()
        for column in range(3):
            self.tv_grid.columnconfigure(column, weight=1 if column < columns else 0,
                                         uniform="tv" if column < columns else "")
        for index, tile in enumerate(self.tiles.values()):
            row, column = divmod(index, columns)
            tile.grid(row=row, column=column, sticky="new", padx=(0 if column == 0 else ui.px(8), 0),
                      pady=(0, ui.px(8)))

    def _sync_selection(self):
        typed = self.adb_address_entry.get().strip()
        current = normalize_address(typed) if typed else ""
        for address, tile in self.tiles.items():
            if tile.selected != (address == current):
                tile.set_selected(address == current)
        tile = self.tiles.get(current)
        self._play_full = t("play_to_named", name=tile.name) if tile else t("play_btn")
        self.play_btn.configure(text=self._play_full)
        self._fit_play_text()

    def _poll_tvs(self):
        """Thread: κάθε λίγα δευτερόλεπτα ρωτάει κάθε TV τι παίζει."""
        while not self._stopping.is_set():
            results = {}
            lock = threading.Lock()

            def check(address: str):
                status = direct_status(host_of(address), timeout=1.5)
                if status is not None:
                    result = {"kind": "player", **status,
                              "adb": tv_port_reachable(address, timeout=0.6)}
                    self._sync_channels_to(address)
                    self._sync_library_to(address)
                    self._library_autosync(address, status)
                    self._resync_request(address, status)
                    if result["adb"]:
                        self._auto_update_player(address, status)
                elif tv_alive_quick(address):
                    result = {"kind": "no_player"}
                else:
                    result = {"kind": "offline"}
                with lock:
                    results[address] = result

            threads = [threading.Thread(target=check, args=(a,), daemon=True) for a in list(self.tiles)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(4)
            if results:
                self.ui(self._apply_tv_status, dict(results))
            self._stopping.wait(3)

    def _auto_update_player(self, address: str, status: dict):
        """(από το _poll_tvs) Παλιός TVmedia Player στην TV: ενημερώνεται μόνος του μέσω ADB, αλλά
        μόνο όταν δεν παίζει τίποτα και ο player δεν είναι στην οθόνη (η εγκατάσταση τον κλείνει).
        Το πολύ μία προσπάθεια ανά TV κάθε 10 λεπτά."""
        now = time.monotonic()
        with self._player_update_lock:
            if now - self._player_update_checked.get(address, -1e9) < PLAYER_UPDATE_INTERVAL:
                return
            self._player_update_checked[address] = now
        if self.busy.is_set() or status.get("state") != "idle" or bundled_player_apk() is None:
            return
        info = direct_player_info(host_of(address))
        if not info or info.get("device") == "mobile" or not 0 < int(info.get("version") or 0) < PLAYER_VERSION_CODE:
            return
        ok, output = adb_shell(address, "dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity'",
                               timeout=15)
        if not ok or PLAYER_PACKAGE in output:
            return  # ο player είναι ανοιχτός (π.χ. κάποιος διαλέγει ταινία): άλλη φορά
        if self.busy.is_set():
            return
        self.log(t("player_auto_update", name=self.tiles[address].name if address in self.tiles else address,
                   old=info.get("version"), new=PLAYER_VERSION_CODE))
        ok, output = adb_install_apk(address, bundled_player_apk())
        self.log(f"adb install: {output}")
        if ok:
            adb_shell(address, f"appops set {PLAYER_PACKAGE} SYSTEM_ALERT_WINDOW allow")

    def _apply_tv_status(self, results: dict):
        self.tv_status.update(results)
        for address, status in results.items():
            tile = self.tiles.get(address)
            if tile is not None:
                tile.update_status(status)

    def _tv_toggle(self, address: str):
        def run():
            direct_control(host_of(address), "toggle")
            status = direct_status(host_of(address))
            if status is not None:
                self.ui(self._apply_tv_status, {address: {"kind": "player", **status}})

        threading.Thread(target=run, daemon=True).start()

    def _tv_stop(self, address: str):
        if not self.busy.is_set():
            self._start_task(self._stop_worker, address)

    def _tv_install(self, address: str):
        self._set_address(address)
        self.install_player(address)

    def _toggle_details(self):
        self.details_visible = not self.details_visible
        # Το παράθυρο μεγαλώνει/μικραίνει, ώστε οι λεπτομέρειες να μην κρύβουν τις TV.
        extra = ui.px(170)
        width, height = self.root.winfo_width(), self.root.winfo_height()
        if self.details_visible:
            self.details_frame.pack(fill="x", padx=ui.px(18), pady=(0, ui.px(4)), side="bottom",
                                    before=self.tv_canvas.master)
            self.details_btn.configure(text=t("details_hide"))
            room = self.root.winfo_screenheight() - self.root.winfo_rooty() - 60
            self.root.geometry(f"{width}x{min(height + extra, max(height, room))}")
        else:
            self.details_frame.pack_forget()
            self.details_btn.configure(text=t("details_show"))
            self.root.geometry(f"{width}x{max(ui.px(600), height - extra)}")

    def _enable_drop(self, widget):
        """Drag & drop αρχείου ή link οπουδήποτε στο παράθυρο."""
        if TkinterDnD is None:
            return
        try:
            widget.drop_target_register(DND_FILES, DND_TEXT)
            widget.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:
            return
        for child in widget.winfo_children():
            if not isinstance(child, tk.Menu):
                self._enable_drop(child)

    def _on_drop(self, event):
        items = self.root.tk.splitlist(event.data)
        if items and is_subtitle_file(items[0]):
            self.send_subtitle_file(items[0])
            return event.action
        if items and os.path.isfile(items[0]):
            source = items[0]
        else:
            source = event.data.strip()
        self.url_entry.delete(0, tk.END)
        self.url_entry.insert(0, source)
        self.play_via_vlc()
        return event.action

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

    def browse_file(self):
        patterns = " ".join(f"*{ext}" for ext in winintegration.VIDEO_EXTENSIONS)
        path = filedialog.askopenfilename(
            parent=self.root,
            title=t("browse_title"),
            filetypes=[(t("video_files"), patterns), (t("all_files"), "*.*")],
        )
        if path:
            self.url_entry.delete(0, tk.END)
            self.url_entry.insert(0, os.path.normpath(path))

    def _log_detail(self, message: str):
        line = f"[{time.strftime('%H:%M:%S')}] {message}\n"
        try:  # και σε αρχείο, για διάγνωση προβλημάτων
            if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1024 * 1024:
                os.replace(LOG_PATH, LOG_PATH + ".old")
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d ") + line)
        except OSError:
            pass
        self.details_text.configure(state="normal")
        self.details_text.insert("end", line)
        self.details_text.see("end")
        self.details_text.configure(state="disabled")

    def _clear_details(self):
        self.details_text.configure(state="normal")
        self.details_text.delete("1.0", "end")
        self.details_text.configure(state="disabled")

    def _set_progress(self, percent: float):
        self.progress_bar.set(percent)

    def _set_address(self, address: str):
        self.adb_address_entry.delete(0, tk.END)
        self.adb_address_entry.insert(0, address)
        self._sync_selection()

    def _set_busy(self, busy: bool):
        state = ["disabled"] if busy else ["!disabled"]
        self.play_btn.state(state)
        self.stop_btn.state(state)

    # ---------- Ρυθμίσεις ----------
    def _sync_context_menu(self):
        try:
            if load_config().get("context_menu", True):
                winintegration.register_context_menu(t("context_menu_label"), t("context_menu_subtitle_label"))
            else:
                winintegration.unregister_context_menu()
        except OSError as exc:
            self._log_detail(t("settings_error", error=exc))

    def show_settings(self):
        # Ένα παράθυρο ρυθμίσεων τη φορά: αν είναι ήδη ανοιχτό, έρχεται μπροστά.
        current = getattr(self, "settings_window", None)
        if current is not None and current.winfo_exists():
            current.deiconify()
            current.lift()
            current.focus_force()
            return
        cfg = load_config()
        dialog = ui.dark_dialog(self.root, t("settings_title"), resource_path("logo.ico"))
        self.settings_window = dialog
        dialog.resizable(False, False)
        if not self.hidden:
            dialog.transient(self.root)
        dialog.attributes("-topmost", True)

        body = tk.Frame(dialog, bg=ui.BG)
        body.pack(fill="both", expand=True)
        wrap = ui.px(440)
        gap = ui.px(6)

        def heading(text: str, first: bool = False):
            if not first:
                ui.separator(body).pack(fill="x", pady=ui.px(14))
            tk.Label(body, text=text, bg=ui.BG, fg=ui.MUTED, font=ui.FONT_SMALL, anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x", pady=(0, ui.px(4)))

        heading(t("settings_target"), first=True)
        mode_var = tk.StringVar(value="ask" if cfg.get("target_mode") == "ask" else "default")
        ui.radio(body, t("settings_ask"), mode_var, "ask", wraplength=wrap).pack(fill="x", pady=(gap, 0))
        ui.radio(body, t("settings_default"), mode_var, "default", wraplength=wrap).pack(fill="x", pady=(gap, 0))

        choices = dict(self.devices)
        default_address = cfg.get("default_tv_address") or cfg.get("last_address") or ""
        if default_address and default_address not in choices.values():
            choices[cfg.get("default_tv_label") or default_address] = default_address
        labels = list(choices)
        tv_var = tk.StringVar()
        for label, address in choices.items():
            if address == default_address:
                tv_var.set(label)
        if not tv_var.get() and labels:
            tv_var.set(labels[0])
        combo = ttk.Combobox(body, textvariable=tv_var, values=labels, state="readonly", font=ui.FONT)
        combo.pack(fill="x", padx=(ui.px(24), 0), pady=(gap, 0))
        if not labels:
            tk.Label(body, text=t("settings_no_tvs"), bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL,
                     anchor="w").pack(fill="x", padx=(ui.px(24), 0), pady=(ui.px(2), 0))

        heading(t("settings_player"))
        player_var = tk.StringVar(value="vlc" if cfg.get("player") == "vlc" else "tvmedia")
        ui.radio(body, t("settings_player_tvmedia"), player_var, "tvmedia", wraplength=wrap).pack(fill="x", pady=(gap, 0))
        ui.radio(body, t("settings_player_vlc"), player_var, "vlc", wraplength=wrap).pack(fill="x", pady=(gap, 0))

        heading(t("settings_general"))
        start_var = tk.BooleanVar(value=winintegration.is_start_with_windows())
        tray_var = tk.BooleanVar(value=cfg.get("close_to_tray", True))
        menu_var = tk.BooleanVar(value=cfg.get("context_menu", True))
        subsync_var = tk.BooleanVar(value=cfg.get("subtitle_autosync", True))
        for text, var in ((t("settings_start_windows"), start_var), (t("settings_close_tray"), tray_var),
                          (t("settings_context_menu"), menu_var), (t("settings_subsync"), subsync_var)):
            ui.check(body, text, var, wraplength=wrap).pack(fill="x", pady=(gap, 0))

        def save():
            values = {
                "target_mode": mode_var.get(),
                "player": player_var.get(),
                "close_to_tray": tray_var.get(),
                "context_menu": menu_var.get(),
                "subtitle_autosync": subsync_var.get(),
            }
            if tv_var.get() in choices:
                values["default_tv_address"] = choices[tv_var.get()]
                values["default_tv_label"] = tv_var.get()
            update_config(**values)
            try:
                winintegration.set_start_with_windows(start_var.get())
            except OSError as exc:
                self._log_detail(t("settings_error", error=exc))
            self._sync_context_menu()
            self.status_var.set(t("settings_saved"))
            dialog.destroy()

        buttons = tk.Frame(body, bg=ui.BG)
        buttons.pack(fill="x", pady=(ui.px(20), 0))
        ui.FlatButton(buttons, t("cancel"), dialog.destroy).pack(side="right")
        ui.FlatButton(buttons, t("save"), save, kind="primary").pack(side="right", padx=(0, ui.px(8)))
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        self._center(dialog)
        dialog.focus_force()

    def ask_target(self, source: str, callback, on_cancel=None):
        """Παράθυρο επιλογής τηλεόρασης ('Ρώτα κάθε φορά')."""
        choices = dict(self.devices)
        current = self.adb_address_entry.get().strip()
        if current and normalize_address(current) not in choices.values():
            choices[normalize_address(current)] = normalize_address(current)

        dialog = ui.dark_dialog(self.root, t("picker_title"), resource_path("logo.ico"))
        dialog.resizable(False, False)
        dialog.attributes("-topmost", True)

        body = tk.Frame(dialog, bg=ui.BG)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=t("picker_label", name=source_name(source)), bg=ui.BG, fg=ui.TEXT, font=ui.FONT,
                 wraplength=ui.px(400), justify="left", anchor="w").pack(fill="x")
        listbox = tk.Listbox(body, height=max(3, min(8, len(choices))), width=48, exportselection=False,
                             bg=ui.SURFACE, fg=ui.TEXT, selectbackground=ui.ACCENT, selectforeground="#ffffff",
                             relief="flat", highlightthickness=0, font=ui.FONT, activestyle="none", bd=ui.px(6))
        listbox.pack(fill="x", pady=(ui.px(10), 0))
        for label in choices:
            listbox.insert(tk.END, label)
        if choices:
            listbox.selection_set(0)
        remember_var = tk.BooleanVar(value=False)
        ui.check(body, t("picker_remember"), remember_var).pack(fill="x", pady=(ui.px(10), 0))

        def play():
            selection = listbox.curselection()
            if not selection:
                return
            label = listbox.get(selection[0])
            address = choices[label]
            if remember_var.get():
                update_config(target_mode="default", default_tv_address=address, default_tv_label=label)
            dialog.destroy()
            callback(address)

        def cancel():
            dialog.destroy()
            if on_cancel:
                on_cancel()

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        buttons = tk.Frame(body, bg=ui.BG)
        buttons.pack(fill="x", pady=(ui.px(16), 0))
        ui.FlatButton(buttons, t("cancel"), cancel).pack(side="right")
        ui.FlatButton(buttons, t("picker_play"), play, kind="primary").pack(side="right", padx=(0, ui.px(8)))
        ui.FlatButton(buttons, t("refresh_btn"), self.refresh_devices, kind="ghost").pack(side="left")
        listbox.bind("<Double-Button-1>", lambda e: play())
        dialog.bind("<Return>", lambda e: play())
        dialog.bind("<Escape>", lambda e: cancel())
        self._center(dialog)
        dialog.focus_force()

    def resolve_target(self, source: str, callback, on_cancel=None):
        """Σε ποια TV πάει ένα link/αρχείο που ήρθε απ' έξω (δεξί κλικ, επέκταση, συντόμευση)."""
        cfg = load_config()
        if cfg.get("target_mode") == "ask":
            self.ask_target(source, callback, on_cancel)
            return
        address = cfg.get("default_tv_address") or self.adb_address_entry.get().strip() or cfg.get("last_address")
        if address:
            callback(normalize_address(address))
        else:
            self.ask_target(source, callback, on_cancel)

    # ---------- Εξωτερικές πηγές (επέκταση, δεξί κλικ, συντόμευση) ----------
    def _start_control_server(self):
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", CONTROL_SERVER_PORT), _make_control_handler(self))
        except OSError as exc:
            self._log_detail(t("server_port_busy", port=CONTROL_SERVER_PORT, app=APP_NAME, error=exc))
            return
        self.control_server = server
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self._log_detail(t("server_ready", port=CONTROL_SERVER_PORT))

    def tv_choices(self, refresh: bool = False) -> dict:
        """Οι γνωστές TV για την επέκταση (καλείται από thread του control server)."""
        if refresh:
            self.ui(lambda: None if self.discovering else self.refresh_devices())
            time.sleep(0.5)
            deadline = time.time() + 15
            while self.discovering and time.time() < deadline:
                time.sleep(0.3)
        cfg = load_config()
        tvs = self._tv_entries()
        default = ""
        if cfg.get("target_mode") != "ask":
            default = cfg.get("default_tv_address") or cfg.get("last_address") or ""
        for address in (default, cfg.get("last_address")):
            if address and address not in tvs:
                tvs[address] = address.rpartition(":")[0]
        return {
            "ok": True,
            "tvs": [{"address": a, "name": n, "ip": host_of(a)} for a, n in tvs.items()],
            "default": default,
        }

    def receive_external_source(self, source: str, headers: dict | None = None, title: str = "",
                                target: str | None = None, subtitles: list | None = None):
        if is_subtitle_file(source):  # δεξί κλικ σε υπότιτλο: πάει στο βίντεο που παίζει
            self.send_subtitle_file(source)
            return
        if os.path.isfile(source):
            self._log_detail(t("received_file", path=source))
        elif is_url(source):
            self._log_detail(t("received_link", url=source))
        else:
            self._log_detail(t("file_not_found", path=source))
            self.notify(t("file_not_found", path=source))
            return
        if self.busy.is_set():
            self.status_var.set(t("busy_skip"))
            self.notify(t("busy_skip"))
            return
        self.url_entry.delete(0, tk.END)
        self.url_entry.insert(0, source)
        if target:  # η TV που διάλεξε ο χρήστης στην επέκταση
            update_config(last_address=target)
            self._start_play(target, source, headers, title, subtitles)
            return
        self.resolve_target(source, lambda address: self._start_play(address, source, headers, title, subtitles))

    def install_player(self, target: str | None = None):
        """Εγκατάσταση/ενημέρωση του TVmedia Player σε μια TV (μενού ή επέκταση)."""
        if self.busy.is_set():
            self.status_var.set(t("busy_skip"))
            return
        if target is None:
            typed = self.adb_address_entry.get().strip()
            target = normalize_address(typed) if typed else None
        if target:
            self._start_task(self._install_player_worker, target)
        else:
            self.resolve_target(t("player_name_tvmedia"),
                                lambda address: self._start_task(self._install_player_worker, address))

    def _install_player_worker(self, address: str):
        self.log(t("install_player_to", address=address))
        target = address
        address = self._connect(address)
        if address is None:
            self._explain_no_connection(target)
            return
        self.progress(20)
        adb_wake(address)
        if not self._install_tvmedia_player(address, update=bool(adb_player_version(address))):
            self.notify(t("notify_failed"))
            return
        # Ανοίγει μία φορά, ώστε να ξεκινήσει ο δέκτης (για αποστολή χωρίς ADB).
        adb_shell(address, f"am start -n {PLAYER_PACKAGE}/.MainActivity")
        self.progress(100)
        self.status(t("player_install_done"))
        self.notify(t("player_install_done"))

    def start_mirror(self, token: str, title: str, target: str | None = None):
        """Η επέκταση ξεκίνησε μετάδοση καρτέλας: άνοιξέ την στην TV."""
        label = title or t("mirror_default_title")
        self._log_detail(t("mirror_received", title=label))
        if self.busy.is_set():
            self._media().close_live(token)
            self.status_var.set(t("busy_skip"))
            return

        def go(address: str):
            self._set_address(address)
            self._start_task(self._mirror_worker, address, token, label)

        if target:
            update_config(last_address=target)
            go(target)
            return
        self.resolve_target(label, go, on_cancel=lambda: self._media().close_live(token))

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
        direct = scan_direct_players()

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
        known = set(found.values())
        for ip, name in direct:
            address = f"{ip}:{DEFAULT_ADB_PORT}"
            if address not in known:
                found[f"{name} · {t('direct_tv_label')}  ({ip})"] = address

        moved = self._moved_tvs(found)
        self.ui(self._on_discovery_done, found, error, moved)

    @staticmethod
    def _moved_tvs(found: dict[str, str]) -> dict[str, str]:
        """Thread: παλιά διεύθυνση -> νέα, για TV που άλλαξαν IP (π.χ. από WiFi 2.4 σε 5 GHz).
        Το Android δίνει άλλη (τυχαία) MAC σε κάθε δίκτυο, οπότε ταιριάζουμε με το όνομα:
        μόνο αν μία μόνο από όσες βρέθηκαν έχει αυτό το όνομα και η παλιά δεν απαντά πια."""
        def base(name: str) -> str:  # χωρίς το « · χωρίς ADB»
            return name.split(" · ")[0].strip()

        by_name: dict[str, list[str]] = {}
        for label, address in found.items():
            by_name.setdefault(base(label.rsplit("  (", 1)[0]), []).append(address)
        moved = {}
        for address, name in load_config().get("known_tvs", {}).items():
            matches = by_name.get(base(name), [])
            if address in found.values() or len(matches) != 1:
                continue
            info = direct_player_info(host_of(address), timeout=1.5)
            if (info and base(str(info.get("name", ""))) == base(name)) or (not info and tv_port_reachable(address, timeout=0.8)):
                continue  # απαντά ακόμα εκεί: ίσως δεύτερη TV με το ίδιο όνομα
            moved[address] = matches[0]
        return moved

    def _on_discovery_done(self, found: dict[str, str], error: Exception | None,
                           moved: dict[str, str] | None = None):
        self.discovering = False
        self.devices = found
        if found:  # για τη λίστα της επέκτασης, ακόμα κι αν η TV είναι κλειστή
            cfg = load_config()
            known = cfg.get("known_tvs", {})
            changes = {}
            names = dict(cfg.get("tv_names", {}))
            for old, new in (moved or {}).items():
                known.pop(old, None)
                if old in names:  # το όνομα που έδωσε ο χρήστης ακολουθεί τη νέα IP
                    names[new] = names.pop(old)
                    changes["tv_names"] = names
                self._log_detail(t("tv_moved", old=host_of(old), new=host_of(new)))
                for key in ("default_tv_address", "last_address"):
                    if cfg.get(key) == old:
                        changes[key] = new
                typed = self.adb_address_entry.get().strip()
                if typed and normalize_address(typed) == old:
                    self._set_address(new)
            known.update({address: label.rsplit("  (", 1)[0] for label, address in found.items()})
            update_config(known_tvs=known, **changes)
        self.refresh_btn.state(["!disabled"])
        self._rebuild_tiles()

        if not found:
            msg = t("no_tv_found")
            if error:
                msg += f" ({error})"
            self.status_var.set(msg)
            return

        if not self.adb_address_entry.get().strip():  # δεν αλλάζουμε την TV που διάλεξε ο χρήστης
            self._set_address(next(iter(found.values())))
        self.status_var.set(t("found_tvs", n=len(found)))

    # ---------- Ενέργειες ----------
    def play_via_vlc(self):
        if self.busy.is_set():
            return
        source = self.url_entry.get().strip().strip('"')
        if not source:
            messagebox.showwarning(APP_NAME, t("need_url"))
            return
        if not (is_url(source) or os.path.isfile(source)):
            messagebox.showwarning(APP_NAME, t("bad_source"))
            return
        address = self.adb_address_entry.get().strip()
        if address:
            self._start_play(normalize_address(address), source)
        else:
            self.resolve_target(source, lambda addr: self._start_play(addr, source))

    def _start_play(self, address: str, source: str, headers: dict | None = None, title: str = "",
                    subtitles: list | None = None):
        if self.busy.is_set():
            self.status_var.set(t("busy_skip"))
            return
        self._set_address(address)
        self._start_task(self._play_worker, address, source, headers, title, subtitles)

    def stop_vlc(self):
        if self.busy.is_set():
            return
        address = self.adb_address_entry.get().strip() or load_config().get("last_address")
        if not address:
            messagebox.showwarning(APP_NAME, t("need_tv"))
            return
        self._start_task(self._stop_worker, normalize_address(address))

    def _start_task(self, worker, *args):
        self._wol_tried = False  # Wake-on-LAN μία φορά ανά ενέργεια
        self.busy.set()
        self._set_busy(True)
        self._set_progress(0)

        def run():
            try:
                worker(*args)
            except Exception as exc:
                self.log(t("unexpected_error", error=exc))
                self.status(t("something_wrong"))
                self.notify(t("notify_failed"))
            finally:
                self.busy.clear()
                self.ui(lambda: self._set_busy(False))

        threading.Thread(target=run, daemon=True).start()

    def _media(self) -> MediaServer:
        with self._media_lock:
            if self.media_server is None:
                self.media_server = MediaServer(secret=self.ipc_token)
                self.media_server.on_hello = self._device_hello
                self.media_server.player_apk = bundled_player_apk()
                self.media_server.player_version = PLAYER_VERSION_CODE
            return self.media_server

    def _device_hello(self, ip: str):
        """Thread: κινητό/tablet με TVmedia Player βρήκε μόνο του τον υπολογιστή. Το κρατάμε
        (όπως μια TV που βρέθηκε με την ανανέωση) και του στέλνουμε αμέσως video club και κανάλια."""
        try:
            if not ipaddress.ip_address(ip).is_private:
                return
        except ValueError:
            return
        info = direct_player_info(ip)
        if not info or info.get("app") != "tvmedia":
            return
        address = f"{ip}:{DEFAULT_ADB_PORT}"
        name = f"{info.get('name') or ip} · {t('direct_tv_label')}"
        cfg = load_config()
        known = dict(cfg.get("known_tvs", {}))
        # Ίδια συσκευή με άλλη IP (νέα διεύθυνση από το router): φεύγει η παλιά.
        stale = [a for a, n in known.items() if n == name and a != address]
        if known.get(address) != name or stale:
            for old in stale:
                known.pop(old, None)
            known[address] = name
            update_config(known_tvs=known)
            self.ui(self._rebuild_tiles)
        self._sync_channels_to(address, force=True)
        self._sync_library_to(address, force=True)

    # ---------- Wake-on-LAN (TV σε βαθιά αδράνεια, με κλειστό WiFi/δίκτυο) ----------

    def _remember_mac(self, address: str, use_adb: bool = True):
        """Κρατάει τη MAC της TV, για να μπορεί να την ξυπνήσει όταν δεν απαντά."""
        host = host_of(address)
        macs = load_config().get("tv_macs", {})
        if host in macs:
            return
        mac = arp_mac_address(host) or (adb_mac_address(address) if use_adb else None)
        if mac:
            macs[host] = mac
            update_config(tv_macs=macs)

    def _wake_on_lan(self, address: str, check=None) -> bool:
        """check(): True όταν η TV απαντά (προεπιλογή: η θύρα ADB)."""
        check = check or (lambda: tv_port_reachable(address))
        host = host_of(address)
        mac = load_config().get("tv_macs", {}).get(host)
        if not mac:
            return False
        self.log(t("wol_sending", mac=mac))
        self.status(t("wol_status"))
        send_wake_on_lan(mac, host)
        deadline = time.time() + 20
        while time.time() < deadline:
            time.sleep(2)
            if check():
                self.log(t("wol_woke"))
                time.sleep(2)  # λίγος χρόνος να ξεκινήσει το ADB της TV
                return True
        self.log(t("wol_no_response"))
        return False

    def _find_direct(self, address: str) -> str | None:
        """Ο δέκτης του TVmedia Player στην TV (χωρίς ADB): επιστρέφει το IP του ή None.
        Ξυπνάει την TV με Wake-on-LAN και την ψάχνει στο δίκτυο αν άλλαξε IP."""
        if load_config().get("player") == "vlc":
            return None
        host = host_of(address)
        if direct_player_info(host):
            return host
        if host_alive(host):
            return None  # η TV απαντά αλλά δεν έχει (ενεργό) τον player: θα πάει με ADB
        self._wol_tried = True
        if self._wake_on_lan(address, check=lambda: direct_player_info(host) is not None):
            return host
        # Ίσως η TV πήρε άλλο IP από τον router. Τη δεχόμαστε μόνο αν είναι η ίδια
        # συσκευή (ίδια MAC), για να μην παίξει ποτέ σε άλλη τηλεόραση.
        mac = load_config().get("tv_macs", {}).get(host)
        if not mac:
            return None
        for found, _name in scan_direct_players():
            if arp_mac_address(found) == mac:
                self.log(t("direct_found_new", host=found))
                new_address = f"{found}:{DEFAULT_ADB_PORT}"
                self.ui(lambda: self._set_address(new_address))
                macs = load_config().get("tv_macs", {})
                macs[found] = mac
                update_config(tv_macs=macs)
                return found
        return None

    def _ensure_can_open(self, host: str):
        """Ο player χρειάζεται την άδεια «Εμφάνιση πάνω από άλλες εφαρμογές» για να ανοίγει
        μόνος του. Με ADB τη δίνουμε αυτόματα· χωρίς ADB εξηγούμε τι να κάνει ο χρήστης."""
        info = direct_player_info(host) or {}
        if info.get("overlay") is not False:
            return
        address = f"{host}:{DEFAULT_ADB_PORT}"
        if tv_port_reachable(address, timeout=1) and adb_connect(address)[0] \
                and adb_get_state(address) == "device":
            adb_shell(address, f"appops set {PLAYER_PACKAGE} SYSTEM_ALERT_WINDOW allow")
            self.log(t("overlay_granted"))
            return
        self.log(t("overlay_missing_log"))
        self.ui(lambda: messagebox.showinfo(t("adb_needed_title"), t("overlay_missing_body"), parent=self.root))

    def show_adb_info(self, address: str | None = None):
        """Τι κερδίζεις με ενεργό ADB στην TV και πώς ενεργοποιείται."""
        messagebox.showinfo(t("adb_needed_title"), t("adb_why_body"), parent=self.root)

    # ---------- Υπότιτλοι στο βίντεο που παίζει ήδη ----------

    # ---------- Κανάλια ----------

    def open_channels(self):
        window = self.channels_window
        if window is not None and window.win.winfo_exists():
            window.win.deiconify()
            window.win.lift()
            window.win.focus_force()
            return
        import channels_ui
        self.channels_window = channels_ui.ChannelsWindow(self.root, on_change=self._channels_changed,
                                                          on_play=self._play_channel,
                                                          icon=resource_path("logo.ico"),
                                                          enable_clipboard=self._enable_clipboard)

    def _channels_changed(self, data: dict):
        """Η λίστα άλλαξε: στέλνεται (λίγο μετά, για να μαζευτούν οι αλλαγές) σε όλες τις TV."""
        self._channels_payload = channels.payload(data)
        if getattr(self, "_channels_after", None):
            self.root.after_cancel(self._channels_after)
        self._channels_after = self.root.after(1200, self._push_channels_all)

    def _push_channels_all(self):
        self._channels_after = None
        addresses = list(self.tiles)

        def work():
            sent = sum(1 for address in addresses if self._sync_channels_to(address, force=True))
            self.ui(self._channels_status, t("ch_sent", n=sent) if sent else t("ch_not_sent"))

        threading.Thread(target=work, daemon=True).start()

    def _channels_status(self, text: str):
        window = self.channels_window
        if window is not None:
            window.set_status(text)

    def _sync_channels_to(self, address: str, force: bool = False) -> bool:
        """Thread: στέλνει τη λίστα στην TV αν δεν την έχει ήδη (ελέγχει την έκδοσή της).
        Μία προσπάθεια ανά 5 λεπτά για κάθε TV, εκτός αν άλλαξε η λίστα."""
        payload = self._channels_payload
        version = payload["version"]
        with self._channels_lock:
            tried = self._channels_tried.get(address)
            if not force and tried and tried[0] == version and time.time() - tried[1] < 300:
                return False
            self._channels_tried[address] = (version, time.time())
        host = host_of(address)
        info = direct_player_info(host)
        if not info or int(info.get("version") or 0) < CHANNELS_MIN_PLAYER:
            return False
        if info.get("channels") == version:
            return True
        if not payload["channels"] and not info.get("channels"):
            return True  # δεν υπάρχουν κανάλια ούτε εδώ ούτε εκεί
        ok = direct_send_channels(host, payload)
        if ok:
            self.log(t("ch_sent_to", name=self._tv_name(address), n=len(payload["channels"])))
        return ok

    def _tv_name(self, address: str) -> str:
        tile = self.tiles.get(address)
        return tile.name if tile else host_of(address)

    def _play_channel(self, channel: dict):
        """«Παίξε στην TV» από το παράθυρο καναλιών: στην TV που είναι επιλεγμένη."""
        typed = self.adb_address_entry.get().strip()
        address = normalize_address(typed) if typed else load_config().get("last_address")
        if not address:
            messagebox.showwarning(APP_NAME, t("ch_choose_tv"), parent=self.channels_window.win)
            return
        number = next((c["n"] for c in self._channels_payload["channels"] if c["url"] == channel["url"]), 0)

        def work():
            host = host_of(address)
            self._sync_channels_to(address, force=True)
            payload = {"url": channel["url"], "title": channel["name"], "channel": number}
            if channel.get("user_agent"):
                payload["user_agent"] = channel["user_agent"]
            if channel.get("referer"):
                payload["referer"] = channel["referer"]
            reply = _direct_request(host, "/play", payload, timeout=10)
            ok = bool(reply and reply.get("ok"))
            self.ui(self._channels_status, t("ch_playing", name=channel["name"], tv=self._tv_name(address))
                    if ok else t("ch_play_failed", tv=self._tv_name(address)))

        threading.Thread(target=work, daemon=True).start()

    # ---------- Video club ----------

    def open_library(self):
        window = self.library_window
        if window is not None and window.win.winfo_exists():
            window.win.deiconify()
            window.win.lift()
            window.win.focus_force()
            return
        import library_ui
        self.library_window = library_ui.LibraryWindow(
            self.root, get_config=load_config, set_config=update_config, on_scan=self.scan_library,
            language=self._tmdb_language(), icon=resource_path("logo.ico"),
            enable_clipboard=self._enable_clipboard, on_change=self._library_changed)
        if self._library_scanning:
            self.library_window.set_scanning(True)

    @staticmethod
    def _tmdb_language() -> str:
        return {"el": "el-GR", "en": "en-US"}.get(get_language(), "en-US")

    def _schedule_library_scan(self, delay_ms: int):
        def tick():
            if load_config().get("library_folders"):
                self.scan_library(False, quiet=True)
            self._schedule_library_scan(LIBRARY_RESCAN_MS)
        self.root.after(delay_ms, tick)

    def scan_library(self, force: bool = False, quiet: bool = False):
        """Σαρώνει τους φακέλους (στο παρασκήνιο) και στέλνει τη βιβλιοθήκη στις TV."""
        if self._library_scanning:
            return
        cfg = load_config()
        folders = [f for f in cfg.get("library_folders", []) if os.path.isdir(f)]
        key = cfg.get("tmdb_key", "")
        language = self._tmdb_language()
        self._library_scanning = True
        window = self.library_window
        if window is not None:
            window.set_scanning(True)
            window.set_status(t("lib_scanning"))

        def progress(done, total):
            if not quiet or self.library_window is not None:
                self.ui(self._library_status, t("lib_scan_progress", done=done, total=total))

        def work():
            error = None
            try:
                data = library.scan(folders, key, language, progress=progress, rebuild=force)
            except library.TmdbError as exc:
                data, error = library.load(), str(exc)
            except Exception as exc:  # ο φάκελος χάθηκε κ.λπ.: κρατάμε την παλιά
                data, error = library.load(), str(exc)
            self.ui(self._library_scanned, data, error)

        threading.Thread(target=work, daemon=True).start()

    def _library_status(self, text: str):
        window = self.library_window
        if window is not None:
            window.set_status(text)

    def _library_scanned(self, data: dict, error: str | None):
        self._library_scanning = False
        self._library_data = data
        items = data.get("items", {})
        window = self.library_window
        if window is not None:
            window.set_scanning(False)
            window.show_library(data)
            if error == "invalid_key":
                window.set_status(t("lib_key_bad"))
            elif error:
                window.set_status(t("lib_tmdb_error", error=error))
            else:
                window.set_status(t("lib_scan_done", n=len(items)))
        if error:
            self._log_detail(t("lib_tmdb_error", error=error))
        addresses = list(self.tiles)

        def push():
            sent = sum(1 for address in addresses if self._sync_library_to(address, force=True))
            if sent:
                self.ui(self._library_status, t("lib_scan_done", n=len(items)) + "  ·  " + t("ch_sent", n=sent))

        threading.Thread(target=push, daemon=True).start()

    def _library_payload(self, host: str) -> dict:
        """Η βιβλιοθήκη όπως την παίρνει μια TV: τα αρχεία με σταθερά links από αυτόν τον υπολογιστή."""
        media = self._media()
        items = []
        urls = {}
        for item in self._library_data.get("items", {}).values():
            path = item["path"]
            if not os.path.isfile(path):
                continue
            url = media.publish(path, host)
            subs = []
            for sub_path in find_local_subtitles(path):
                sub_url = media.publish_subtitle_file(sub_path, host)
                if not sub_url:
                    continue
                stem = os.path.splitext(os.path.basename(sub_path))[0]
                lang, label = subtitle_language(stem)
                sub = {"url": sub_url, "label": label or stem}
                if lang:
                    sub["lang"] = lang
                subs.append({**sub, "path": sub_path})
                self._remember_sub(sub_url, subs[-1])
            urls[url] = (path, subs)
            entry = {k: item.get(k) for k in ("id", "type", "title", "year", "overview", "poster", "backdrop",
                                               "rating", "genres", "added", "series", "series_id",
                                               "series_overview", "season", "episode", "episode_title", "still")
                     if item.get(k) not in (None, "", [])}
            entry["url"] = url
            if subs:
                entry["subtitles"] = self._for_tv(subs)
            items.append(entry)
        for item in self._library_data.get("web", {}).values():  # από το internet (όχι τα νεκρά link)
            if item.get("offline"):
                continue
            entry = {k: item.get(k) for k in ("id", "type", "title", "year", "overview", "poster", "backdrop",
                                               "rating", "genres", "added", "series", "series_id",
                                               "series_overview", "season", "episode", "episode_title", "still",
                                               "url", "referer", "origin", "user_agent", "subtitles")
                     if item.get(k) not in (None, "", [])}
            items.append(entry)
        with self._library_lock:
            self._library_urls.update(urls)
        body = {"items": items}
        version = hashlib.sha1(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
        return {"version": version, **body}

    def add_web_to_library(self, source: dict) -> tuple[int, dict]:
        """Thread (server): link από την επέκταση στο video club. (HTTP status, απάντηση)."""
        cfg = load_config()
        try:
            data, item, result = library.add_web(source, cfg.get("tmdb_key", ""), self._tmdb_language())
        except library.TmdbError as exc:  # χωρίς TMDB μπαίνει με τον τίτλο της σελίδας
            self.log(t("lib_tmdb_error", error=exc))
            data, item, result = library.add_web(source, "", self._tmdb_language())
        except Exception as exc:
            self.log(t("lib_web_failed", error=exc))
            return 500, {"ok": False, "error": str(exc)[:200]}
        name = library_title(item)
        self.log(t("lib_web_" + result, title=name))
        self.ui(self._library_changed, data)
        return 200, {"ok": True, "result": result, "title": name, "matched": bool(item.get("matched")),
                     "poster": item.get("poster", ""), "has_key": bool(cfg.get("tmdb_key"))}

    def _library_changed(self, data: dict):
        """Η βιβλιοθήκη άλλαξε (όχι από σάρωση): παράθυρο + αποστολή στις TV."""
        self._library_data = data
        window = self.library_window
        if window is not None:
            window.show_library(data)
        addresses = list(self.tiles)
        threading.Thread(target=lambda: [self._sync_library_to(a, force=True) for a in addresses],
                         daemon=True).start()

    def _sync_library_to(self, address: str, force: bool = False) -> bool:
        """Thread: στέλνει τη βιβλιοθήκη στην TV αν δεν την έχει ήδη."""
        if not self._library_data.get("items") and not self._library_data.get("web") and not force:
            return False
        host = host_of(address)
        with self._library_lock:
            tried = self._library_tried.get(address)
            if not force and tried and time.time() - tried[1] < 300:
                return False
        payload = self._library_payload(host)
        version = payload["version"]
        with self._library_lock:
            tried = self._library_tried.get(address)
            if not force and tried and tried[0] == version and time.time() - tried[1] < 300:
                return False
            self._library_tried[address] = (version, time.time())
        info = direct_player_info(host)
        if not info or int(info.get("version") or 0) < LIBRARY_MIN_PLAYER:
            return False
        if info.get("library") == version:
            return True
        if not payload["items"] and not info.get("library"):
            return True
        ok = direct_send_library(host, payload)
        if ok:
            self.log(t("lib_sent_to", name=self._tv_name(address), n=len(payload["items"])))
        return ok

    def _library_autosync(self, address: str, status: dict):
        """Thread: η TV ξεκίνησε μόνη της ταινία της βιβλιοθήκης: συγχρονίζει τους υπότιτλους
        με τον ήχο (όπως όταν παίζει από τον υπολογιστή)."""
        url = str(status.get("url") or "")
        if status.get("state") not in ("playing", "buffering", "paused") or not url:
            return
        if self._last_tv_url.get(address) == url:
            return
        self._last_tv_url[address] = url
        with self._library_lock:
            entry = self._library_urls.get(url)
        if not entry or not entry[1]:
            return
        host = host_of(address)
        path, subs = entry
        started = self._autosync_started.get((host, os.path.normcase(path)), 0)
        if time.time() - started < 120:  # το Play έγινε από τον υπολογιστή: συγχρονίζεται ήδη
            return
        self._sync_sidecar_later(host, path, subs)

    def _playing_tv(self, target: str | None = None) -> str | None:
        """Η TV που παίζει τώρα βίντεο στον TVmedia Player: πρώτα αυτή που διάλεξε ο χρήστης,
        μετά η τελευταία που χρησιμοποιήθηκε, μετά οι υπόλοιπες."""
        cfg = load_config()
        order = [target, cfg.get("last_address"), cfg.get("default_tv_address"), *self._tv_entries()]
        seen = set()
        for address in order:
            if not address or address in seen:
                continue
            seen.add(address)
            status = direct_status(host_of(address), timeout=1.5)
            if status and status.get("state") in ("playing", "paused", "buffering") and not status.get("mirror"):
                return address
        return None

    def send_subtitle(self, text: str, name: str, lang: str | None = None, label: str | None = None,
                      target: str | None = None) -> tuple[bool, str]:
        """Στέλνει υπότιτλους στην TV που παίζει βίντεο. (ok, όνομα TV ή σφάλμα). Μπλοκάρει: από thread."""
        stem = os.path.splitext(name)[0]
        if not lang:
            lang, guessed = subtitle_language(stem)
            label = label or guessed
        label = label or stem
        address = self._playing_tv(target)
        if address is None:
            self.log(t("subtitle_no_video"))
            self.notify(t("subtitle_no_video"))
            return False, "not_playing"
        host = host_of(address)
        video = self._local_video_on(host)
        original = text
        if video:
            text = self._auto_sync(video, text)
        url = self._media().publish_subtitle_text(text, name, host)
        self._remember_sub(url, {"text": original, "name": name, "lang": lang, "label": label})
        ok, error = direct_add_subtitle(host, url, lang, label)
        tv_name = self._tv_entries().get(address, host)
        if ok:
            self.log(t("subtitle_sent", label=label, tv=tv_name))
            self.notify(t("subtitle_sent", label=label, tv=tv_name))
            return True, tv_name
        if "404" in error:  # παλιός player χωρίς αυτή τη λειτουργία
            self.log(t("subtitle_old_player"))
            self.notify(t("subtitle_old_player"))
            return False, "old_player"
        self.log(t("subtitle_failed", error=error))
        self.notify(t("subtitle_failed", error=error))
        return False, error

    def _local_video_on(self, host: str) -> str | None:
        """Το τοπικό αρχείο που παίζει τώρα η TV (αν το σερβίρει αυτό το TVmedia)."""
        status = direct_status(host) or {}
        match = re.search(r"/media/([\w-]+)/", str(status.get("url", "")))
        if not match or self.media_server is None:
            return None
        return self.media_server.path_for_token(match.group(1))

    def _auto_sync(self, video: str, text: str) -> str:
        """Συγχρονίζει τους υπότιτλους με τον ήχο του βίντεο (αν είναι ενεργό στις ρυθμίσεις)."""
        if not load_config().get("subtitle_autosync", True):
            return text
        synced, _result = self._sync_text(video, text)
        return text if synced is None else synced

    def _sync_text(self, video: str, text: str) -> tuple[str | None, str]:
        """(υπότιτλοι, αποτέλεσμα): done = συγχρονίστηκαν, already = ήταν ήδη σωστοί (το ίδιο
        κείμενο)· None με no_ffmpeg / unsure / failed όταν δεν έγινε."""
        if subsync.find_ffmpeg() is None:
            self.log(t("subsync_no_ffmpeg"))
            return None, "no_ffmpeg"
        self.log(t("subsync_running"))
        self.status(t("subsync_running"))
        try:
            result = subsync.sync(video, text)
        except Exception as exc:
            self.log(t("subsync_failed", error=exc))
            return None, "failed"
        finally:
            self.status(t("ready"))
        if result is None:
            self.log(t("subsync_unsure"))
            return None, "unsure"
        synced, offset, scale, _confidence = result
        if abs(offset) < 150 and scale == 1.0:
            self.log(t("subsync_already"))
            return text, "already"
        shift = f"{'+' if offset >= 0 else '−'}{abs(offset) / 1000:.1f}″"
        speed = "" if scale == 1.0 else t("subsync_speed", percent=f"{(scale - 1) * 100:+.2f}%")
        self.log(t("subsync_done", shift=shift, speed=speed))
        return synced, "done"

    def _remember_sub(self, url: str, source: dict):
        """Κρατάει από πού βγήκε ένα link υποτίτλου (αρχείο ή αρχικό κείμενο)."""
        entry = {k: source.get(k) for k in ("path", "text", "name", "lang", "label") if source.get(k)}
        if not entry.get("path") and not entry.get("text"):
            return
        with self._sub_lock:
            self._sub_sources.pop(url, None)
            self._sub_sources[url] = entry
            while len(self._sub_sources) > 2000:
                self._sub_sources.pop(next(iter(self._sub_sources)))

    def _resync_request(self, address: str, status: dict):
        """Thread (poll): ο χρήστης πάτησε «Αυτόματος συγχρονισμός» στην TV."""
        request_id = status.get("resync")
        if not request_id or self._resync_seen.get(address) == request_id:
            return
        self._resync_seen[address] = request_id
        threading.Thread(target=self._resync_worker, args=(address, dict(status)), daemon=True).start()

    def _resync_worker(self, address: str, status: dict):
        """Ξανασυγχρονίζει με τον ήχο τον υπότιτλο που βλέπει η TV, ξεκινώντας από τον αρχικό,
        και τον αντικαθιστά. Αν δεν γίνεται, η TV δείχνει τον λόγο."""
        host = host_of(address)
        self.log(t("resync_requested", tv=self._tv_name(address)))
        match = re.search(r"/media/([\w-]+)/", str(status.get("url", "")))
        video = self.media_server.path_for_token(match.group(1)) if match and self.media_server else None
        if not video or not os.path.isfile(video):
            self.log(t("resync_not_local"))
            direct_resync_error(host, "not_local")
            return
        current = str(status.get("subtitle") or "")
        with self._sub_lock:
            source = dict(self._sub_sources.get(current) or {})
        if not source:  # π.χ. μετά από επανεκκίνηση του TVmedia: οι υπότιτλοι δίπλα στο αρχείο
            wanted = status.get("subtitle_lang")
            found = []
            for path in find_local_subtitles(video):
                stem = os.path.splitext(os.path.basename(path))[0]
                lang, label = subtitle_language(stem)
                found.append({"path": path, "lang": lang, "label": label or stem})
            source = next((s for s in found if wanted and s["lang"] == wanted), found[0] if found else {})
        text = source.get("text")
        if not text and source.get("path"):
            try:
                with open(source["path"], "rb") as f:
                    text = media_server_decode_subtitle(f.read(6 * 1024 * 1024))
            except OSError:
                text = None
        if not text:
            self.log(t("resync_no_subtitles"))
            direct_resync_error(host, "no_subtitles")
            return
        synced, result = self._sync_text(video, text)
        if synced is None:
            direct_resync_error(host, result)
            return
        name = source.get("name") or os.path.basename(source.get("path") or "") or "subtitles.srt"
        url = self._media().publish_subtitle_text(synced, name, host)
        self._remember_sub(url, source)
        ok, error = direct_add_subtitle(host, url, source.get("lang"), source.get("label"), replace=current or None)
        if not ok:
            self.log(t("subtitle_failed", error=error))

    def _sync_sidecar_later(self, host: str, source: str, subtitles: list[dict]):
        """Μετά το Play: συγχρονίζει τον κύριο υπότιτλο ενός τοπικού βίντεο με τον ήχο και τον
        αντικαθιστά στην TV (η ταινία ξεκινά αμέσως, χωρίς να περιμένει την ανάλυση του ήχου)."""
        local = [s for s in subtitles if s.get("path")]
        if not local or not load_config().get("subtitle_autosync", True):
            return
        main = next((s for s in local if s.get("lang") == get_language()), local[0])
        self._autosync_started[(host, os.path.normcase(source))] = time.time()

        def run():
            try:
                with open(main["path"], "rb") as f:
                    text = media_server_decode_subtitle(f.read(6 * 1024 * 1024))
            except OSError:
                return
            synced = self._auto_sync(source, text)
            if synced is text:
                return
            url = self._media().publish_subtitle_text(synced, os.path.basename(main["path"]), host)
            self._remember_sub(url, main)
            direct_add_subtitle(host, url, main.get("lang"), main.get("label"), replace=main["url"])

        threading.Thread(target=run, daemon=True).start()

    def send_subtitle_file(self, path: str):
        """Δεξί κλικ / drag & drop αρχείου υποτίτλων."""
        self._log_detail(t("received_subtitle", path=path))
        try:
            with open(path, "rb") as f:
                data = f.read(6 * 1024 * 1024)
        except OSError as exc:
            self.log(t("subtitle_failed", error=exc))
            return
        text = media_server_decode_subtitle(data)
        threading.Thread(target=self.send_subtitle, args=(text, os.path.basename(path)), daemon=True).start()

    def _subtitles_for(self, source: str, tv_host: str, subtitles: list | None) -> list[dict]:
        """Οι υπότιτλοι που πάνε στην TV: της επέκτασης, ή για τοπικό αρχείο όσοι
        βρίσκονται δίπλα του (σερβίρονται από τον υπολογιστή σε UTF-8)."""
        result = list(subtitles or [])
        if os.path.isfile(source):
            for path in find_local_subtitles(source):
                url = self._media().publish_subtitle(path, tv_host)
                if not url:
                    continue
                name = os.path.basename(path)
                lang, label = subtitle_language(os.path.splitext(name)[0])
                sub = {"url": url, "label": label or os.path.splitext(name)[0], "path": path}
                if lang:
                    sub["lang"] = lang
                result.append(sub)
                self._remember_sub(url, sub)
        if result:
            self.log(t("subtitles_found", names=", ".join(s.get("label") or s.get("lang") or "?" for s in result)))
        return result

    @staticmethod
    def _for_tv(subtitles: list[dict]) -> list[dict]:
        """Χωρίς τα τοπικά paths (δεν τα χρειάζεται η TV)."""
        return [{k: v for k, v in s.items() if k != "path"} for s in subtitles]

    def _play_direct(self, host: str, source: str, headers: dict | None, title: str,
                     subtitles: list | None = None):
        self.log(t("direct_sending", host=host))
        self._ensure_can_open(host)
        if os.path.isfile(source):
            url = self._media().publish(source, host)
            self.log(t("serving_file", url=url))
            title = title or os.path.splitext(os.path.basename(source))[0]
        else:
            url = source
        subtitles = self._subtitles_for(source, host, subtitles)
        self.status(t("starting_player"))
        self.progress(85)
        # Για τοπικά αρχεία στέλνουμε πάντα τη λίστα: οι υπότιτλοι από παλιότερη φορά
        # (links του υπολογιστή που δεν ισχύουν πια) δεν πρέπει να μείνουν στο ιστορικό.
        tv_subs = self._for_tv(subtitles) if subtitles or os.path.isfile(source) else None
        ok, error = direct_play(host, url, title, headers, subtitles=tv_subs)
        if ok and os.path.isfile(source):
            self._sync_sidecar_later(host, source, subtitles)
        if not ok:
            self.log(t("direct_failed", error=error))
        else:
            update_config(last_address=f"{host}:{DEFAULT_ADB_PORT}")
            self._remember_mac(host, use_adb=False)
        self._report_play(ok, source, url, title)

    def _explain_no_connection(self, address: str):
        """Η TV ανοιχτή αλλά χωρίς TVmedia Player και χωρίς ADB: εξήγησε τι να κάνει."""
        host = host_of(address)
        if tv_port_reachable(address, timeout=1) or not host_alive(host):
            self.log(t("direct_hint"))
            return
        self.log(t("adb_off_log", host=host))
        self.status(t("adb_off_status"))
        self.notify(t("adb_off_status"))

        def show():
            if self.hidden:
                self.show_window()
            messagebox.showwarning(t("adb_off_title"), t("adb_off_body", host=host), parent=self.root)

        self.ui(show)

    def _connect(self, address: str) -> str | None:
        """Συνδέεται στην TV και επιστρέφει τη διεύθυνση που δούλεψε (μπορεί να
        διαφέρει αν η TV άλλαξε IP), ή None αν απέτυχε."""
        if find_adb() is None:
            self.log(t("adb_missing_log"))
            self.status(t("adb_missing_status"))
            return None

        self.status(t("connecting", address=address))
        if not tv_port_reachable(address) and not self._wol_tried and self._wake_on_lan(address):
            pass  # ξύπνησε με Wake-on-LAN
        elif not tv_port_reachable(address):
            self.log(t("not_responding_searching", address=address))
            # Η ίδια TV με άλλο IP: μόνο με ίδια MAC (αποθηκεύεται στην πρώτη σύνδεση),
            # για να μην παίξει ποτέ σε άλλη τηλεόραση του σπιτιού.
            mac = load_config().get("tv_macs", {}).get(host_of(address))
            found = None
            if mac:
                found = next((a for _name, a in adb_mdns_devices()
                              if host_of(a) != host_of(address) and tv_port_reachable(a)
                              and arp_mac_address(host_of(a)) == mac), None)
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
            self.notify(t("auth_status"))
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
                self.notify(t("auth_status"))
            time.sleep(1)

        if state != "device":
            self.log(t("tv_not_ready_log", state=state, hint=t("unreachable_hint")))
            self.status(t("tv_not_ready_status"))
            return None

        update_config(last_address=address)
        self._remember_mac(address)
        return address

    def _play_worker(self, address: str, source: str, headers: dict | None = None, title: str = "",
                     subtitles: list | None = None):
        if not os.path.isfile(source) and looks_like_web_page(source, headers):
            self.log(t("web_page_not_video"))
            self.status(t("web_page_status"))
            self.notify(t("web_page_status"))
            return
        self.log(t("play_to", address=address))
        host = self._find_direct(address)
        if host:
            self._play_direct(host, source, headers, title, subtitles)
            return
        target = address
        address = self._connect(address)
        if address is None:
            self._explain_no_connection(target)
            return
        self.progress(20)

        adb_wake(address)
        player = self._ready_player(address)
        if player is None:
            self.notify(t("notify_failed"))
            return
        self.progress(85)

        if player == "tvmedia":
            self._play_with_player(address, source, headers, title, subtitles)
        else:
            self._play_with_vlc(address, source, headers, subtitles)

    # ---------- Player στην TV (TVmedia Player ή VLC) ----------

    def _player_installed(self, address: str, player: str) -> bool | None:
        """True/False, ή None αν ο έλεγχος απέτυχε."""
        if player == "vlc":
            return adb_is_vlc_installed(address)
        version = adb_player_version(address)
        return None if version is None else version > 0

    def _ready_player(self, address: str) -> str | None:
        """Επιστρέφει τον player που θα παίξει ("tvmedia"/"vlc"), αφού τον εγκαταστήσει
        αν χρειάζεται. Αν ο επιλεγμένος λείπει, ρωτάει τον χρήστη. None = ακύρωση/σφάλμα."""
        chosen = "vlc" if load_config().get("player") == "vlc" else "tvmedia"
        self.status(t("checking_player"))
        state = self._player_installed(address, chosen)

        if state is None:
            self.log(t("player_check_failed"))
            return chosen  # δοκιμάζουμε έτσι κι αλλιώς
        if state:
            if chosen == "tvmedia" and not self._update_player_if_needed(address):
                return None
            return chosen

        if chosen == "tvmedia":
            # Ο προεπιλεγμένος player: εγκαθίσταται χωρίς ερωτήσεις.
            self.log(t("player_missing", player=t("player_name_tvmedia")))
            return chosen if self._install_tvmedia_player(address) else None

        other = "tvmedia"
        other_installed = self._player_installed(address, other) is True
        self.log(t("player_missing", player=t(f"player_name_{chosen}")))
        self.status(t("player_missing_status"))
        picked = self._ask_player_choice(chosen, other if other_installed else None)
        if picked is None:
            self.status(t("player_cancelled"))
            return None
        update_config(player=picked)
        self.log(t("player_selected", player=t(f"player_name_{picked}")))

        if picked == other and other_installed:
            if picked == "tvmedia" and not self._update_player_if_needed(address):
                return None
            return picked
        ok = self._install_tvmedia_player(address) if picked == "tvmedia" else self._install_vlc(address)
        return picked if ok else None

    def _ask_player_choice(self, missing: str, installed_other: str | None) -> str | None:
        """Παράθυρο (στο UI thread) που ρωτάει ποιον player να εγκαταστήσει. Καλείται από
        worker thread και περιμένει την απάντηση."""
        result: dict[str, str | None] = {"player": None}
        done = threading.Event()

        def show():
            dialog = ui.dark_dialog(self.root, t("player_dialog_title"), resource_path("logo.ico"))
            dialog.resizable(False, False)
            dialog.attributes("-topmost", True)

            def choose(player: str | None):
                result["player"] = player
                dialog.destroy()
                done.set()

            dialog.protocol("WM_DELETE_WINDOW", lambda: choose(None))
            body = tk.Frame(dialog, bg=ui.BG)
            body.pack(fill="both", expand=True)
            wrap = ui.px(420)
            tk.Label(body, text=t("player_dialog_text", player=t(f"player_name_{missing}")), bg=ui.BG,
                     fg=ui.TEXT, font=ui.FONT, wraplength=wrap, justify="left", anchor="w").pack(fill="x")

            for player in ("tvmedia", "vlc"):
                use_existing = player == installed_other
                card = tk.Frame(body, bg=ui.SURFACE, padx=ui.px(12), pady=ui.px(10))
                card.pack(fill="x", pady=(ui.px(12), 0))
                label = t("player_use_existing" if use_existing else "player_install",
                          player=t(f"player_name_{player}"))
                button = ui.FlatButton(card, label, lambda p=player: choose(p),
                                       kind="primary" if player == "tvmedia" else "secondary")
                button.pack(fill="x")
                tk.Label(card, text=t(f"player_desc_{player}"), bg=ui.SURFACE, fg=ui.MUTED, font=ui.FONT_SMALL,
                         wraplength=wrap - ui.px(24), justify="left", anchor="w").pack(fill="x", pady=(ui.px(6), 0))
                if player == "tvmedia":
                    button.focus_set()

            tk.Label(body, text=t("player_dialog_note"), bg=ui.BG, fg=ui.DIM, font=ui.FONT_SMALL,
                     wraplength=wrap, justify="left", anchor="w").pack(fill="x", pady=(ui.px(14), 0))
            ui.FlatButton(body, t("cancel"), lambda: choose(None)).pack(anchor="e", pady=(ui.px(14), 0))

            dialog.update_idletasks()
            x = self.root.winfo_screenwidth() // 2 - dialog.winfo_width() // 2
            y = self.root.winfo_screenheight() // 3 - dialog.winfo_height() // 2
            dialog.geometry(f"+{x}+{y}")
            dialog.lift()
            dialog.focus_force()

        self.ui(show)
        done.wait()
        return result["player"]

    def _update_player_if_needed(self, address: str) -> bool:
        version = adb_player_version(address)
        if version is None or version == 0 or version >= PLAYER_VERSION_CODE:
            return True
        return self._install_tvmedia_player(address, update=True)

    def _install_tvmedia_player(self, address: str, update: bool = False) -> bool:
        apk = bundled_player_apk()
        if apk is None:
            self.log(t("player_apk_missing"))
            self.status(t("install_failed"))
            return False
        self.status(t("updating_player") if update else t("installing_player"))
        self.progress(40)
        ok, output = adb_install_apk(address, apk)
        self.log(f"adb install: {output}")
        if not ok:
            if "space" in output.lower():
                self.log(t("tv_no_space"))
            self.status(t("install_failed"))
            return False
        self.log(t("player_installed"))
        # Για να ανοίγει μόνος του όταν στέλνεις βίντεο χωρίς ADB («Εμφάνιση πάνω από άλλες εφαρμογές»).
        adb_shell(address, f"appops set {PLAYER_PACKAGE} SYSTEM_ALERT_WINDOW allow")
        return True

    def _play_with_player(self, address: str, source: str, headers: dict | None, title: str,
                          subtitles: list | None = None):
        if os.path.isfile(source):
            url = self._media().publish(source, address.rpartition(":")[0])
            self.log(t("serving_file", url=url))
            title = title or os.path.splitext(os.path.basename(source))[0]
        else:
            url = source

        subtitles = self._subtitles_for(source, address.rpartition(":")[0], subtitles)
        self.status(t("starting_player"))
        tv_subs = self._for_tv(subtitles) if subtitles or os.path.isfile(source) else None
        ok, output = adb_play_player(address, url, title, headers, subtitles=tv_subs)
        if ok and os.path.isfile(source):
            self._sync_sidecar_later(address.rpartition(":")[0], source, subtitles)
        self.log(f"am start: {output}")
        self._report_play(ok, source, url, title)

    def _play_with_vlc(self, address: str, source: str, headers: dict | None, subtitles: list | None = None):
        if os.path.isfile(source):
            url = self._media().publish(source, address.rpartition(":")[0])
            self.log(t("serving_file", url=url))
        elif headers and not url_works_without_headers(source):
            # Ο server θέλει το Referer της σελίδας (συνηθισμένο σε embedded players)
            # και το VLC της TV δεν μπορεί να το στείλει: το βίντεο περνάει μέσα από
            # τον υπολογιστή, που προσθέτει τα headers.
            url = self._media().publish_remote(source, headers, address.rpartition(":")[0])
            self.log(t("proxying_stream"))
        else:
            url = source

        # Κλείνουμε τυχόν 'κολλημένο' VLC ώστε να ξεκινάει φρέσκο.
        adb_stop_vlc(address)
        self.progress(90)

        subtitles = self._subtitles_for(source, address.rpartition(":")[0], subtitles)
        # Το VLC παίρνει έναν: προτιμάμε τη γλώσσα του προγράμματος.
        preferred = next((s for s in subtitles if s.get("lang") == get_language()), None)
        subtitle = (preferred or (subtitles[0] if subtitles else {})).get("url")
        self.status(t("starting_vlc"))
        ok, output = adb_play_vlc(address, url, subtitle=subtitle)
        self.log(f"am start: {output}")
        self._report_play(ok, source, url)

    def _report_play(self, ok: bool, source: str, url: str, title: str = ""):
        if ok:
            self.status(t("playing"))
            self.progress(100)
            self.notify(t("notify_playing", name=title or source_name(source)))
            if url != source:  # η TV διαβάζει από τον υπολογιστή
                self.log(t("firewall_hint"))
        else:
            self.status(t("play_failed"))
            self.notify(t("notify_failed"))

    def _mirror_worker(self, address: str, token: str, title: str):
        self.log(t("play_to", address=address))
        # Η μετάδοση παίζει μόνο στον TVmedia Player, όποιον player κι αν έχει επιλέξει.
        host = host_of(address) if direct_player_info(host_of(address)) else None
        if host is None and load_config().get("player") != "vlc":
            host = self._find_direct(address)
        if host:
            self.log(t("direct_sending", host=host))
            self._ensure_can_open(host)
            url = self._media().live_url(token, host)
            self.log(t("mirror_serving", url=url))
            self.status(t("starting_player"))
            ok, error = direct_play(host, url, title, live_mirror=True)
            if ok:
                self.status(t("mirror_playing"))
                self.progress(100)
                self.notify(t("mirror_playing"))
            else:
                self.log(t("direct_failed", error=error))
                self._media().close_live(token)
                self.status(t("play_failed"))
                self.notify(t("notify_failed"))
            return
        target = address
        address = self._connect(address)
        if address is None:
            self._media().close_live(token)
            self._explain_no_connection(target)
            return
        self.progress(20)
        adb_wake(address)

        # Η μετάδοση παίζει μόνο στον TVmedia Player (το VLC δεν έχει live WebM με μικρή καθυστέρηση).
        installed = self._player_installed(address, "tvmedia")
        if installed is False:
            ok = self._install_tvmedia_player(address)
        else:
            ok = self._update_player_if_needed(address)
        if not ok:
            self._media().close_live(token)
            self.notify(t("notify_failed"))
            return
        self.progress(85)

        url = self._media().live_url(token, address.rpartition(":")[0])
        self.log(t("mirror_serving", url=url))
        self.status(t("starting_player"))
        ok, output = adb_play_player(address, url, title, live_mirror=True)
        self.log(f"am start: {output}")
        if ok:
            self.status(t("mirror_playing"))
            self.progress(100)
            self.notify(t("mirror_playing"))
            self.log(t("firewall_hint"))
        else:
            self._media().close_live(token)
            self.status(t("play_failed"))
            self.notify(t("notify_failed"))

    def _stop_worker(self, address: str):
        if self.media_server is not None:
            self.media_server.close_live()  # σταματά και τη μετάδοση καρτέλας στην επέκταση
        if direct_player_info(host_of(address)) and direct_stop(host_of(address)):
            self.status(t("stopped"))
            self.progress(100)
            self.notify(t("stopped"))
            return
        address = self._connect(address)
        if address is None:
            return
        ok, output = adb_stop_players(address)
        if ok:
            self.status(t("stopped"))
            self.progress(100)
            self.notify(t("stopped"))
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
                if "space" in output.lower():
                    self.log(t("tv_no_space"))
                self.status(t("install_failed"))
                return False
            self.log(t("vlc_installed"))
            return True
        except Exception as exc:
            self.log(t("install_error", error=exc))
            self.status(t("install_failed"))
            return False

    def shutdown(self):
        self._stopping.set()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.cast_browser is not None:
            try:
                pychromecast.discovery.stop_discovery(self.cast_browser)
            except Exception:
                pass
        for server in (self.control_server, self.media_server):
            if server is not None:
                try:
                    server.shutdown()
                except Exception:
                    pass


# ---------- Εκκίνηση ----------

def parse_args(argv: list[str]) -> tuple[bool, str | None]:
    """--minimized, και ένα αρχείο/link για αναπαραγωγή (--play X, ή σκέτο X όταν
    ρίχνεις αρχείο πάνω στη συντόμευση)."""
    minimized = "--minimized" in argv
    source = None
    rest = [a for a in argv if a != "--minimized"]
    if "--play" in rest:
        i = rest.index("--play")
        source = rest[i + 1] if i + 1 < len(rest) else None
    elif rest:
        source = rest[0]
    return minimized, source


def ensure_ipc_token() -> str:
    token = load_config().get("ipc_token")
    if not token:
        token = secrets.token_hex(16)
        update_config(ipc_token=token)
    return token


def forward_to_running_instance(token: str, source: str | None) -> bool:
    """Αν τρέχει ήδη το TVmedia, του στέλνει το αρχείο/link (ή να εμφανιστεί)."""
    payload = {"action": "play", "source": source} if source else {"action": "show"}
    request = urllib.request.Request(
        f"http://127.0.0.1:{CONTROL_SERVER_PORT}/ipc",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-TVmedia-Token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def main():
    minimized, source = parse_args(sys.argv[1:])
    set_language(load_config().get("language") or system_language())
    token = ensure_ipc_token()
    if forward_to_running_instance(token, source):
        return

    ui.init_dpi()  # κοφτά γράμματα σε 125%/150% (όχι θολή μεγέθυνση από τα Windows)
    root = TkinterDnD.Tk() if TkinterDnD is not None else tk.Tk()
    # Από δεξί κλικ/συντόμευση ξεκινά στο tray: παίζει χωρίς να ανοίγει το παράθυρο.
    app = CastApp(root, token, start_hidden=minimized or bool(source))
    if source:
        root.after(800, lambda: app.receive_external_source(source))
    root.mainloop()


if __name__ == "__main__":
    main()
