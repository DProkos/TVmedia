"""Η λίστα καναλιών του TVmedia: κατηγορίες και κανάλια που οργανώνεις στον υπολογιστή.

Αποθηκεύεται στο %APPDATA%\\TVmedia\\channels.json και στέλνεται ολόκληρη στον TVmedia
Player κάθε TV (POST /channels), που την κρατάει. Έτσι τα κανάλια παίζουν στην TV
ακόμα κι όταν ο υπολογιστής είναι κλειστός.

Η σειρά της λίστας είναι και η αρίθμηση των καναλιών (1, 2, 3…), όπως στην TV.
"""

import hashlib
import json
import os
import re
import tempfile
import threading
import unicodedata
import urllib.request

CHANNELS_PATH = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "TVmedia", "channels.json")
FIELDS = ("name", "url", "category", "logo", "fav", "user_agent", "referer")

_lock = threading.Lock()


def empty() -> dict:
    return {"categories": [], "channels": []}


def clean_channel(raw: dict) -> dict | None:
    name = str(raw.get("name") or "").strip()
    url = str(raw.get("url") or "").strip()
    if not name or not url:
        return None
    return {
        "name": name[:120],
        "url": url[:2000],
        "category": str(raw.get("category") or "").strip()[:80],
        "logo": str(raw.get("logo") or "").strip()[:2000],
        "fav": bool(raw.get("fav")),
        "user_agent": str(raw.get("user_agent") or "").strip()[:500],
        "referer": str(raw.get("referer") or "").strip()[:2000],
        "offline": bool(raw.get("offline")),  # δεν απάντησε στον έλεγχο: δεν φαίνεται στις TV
    }


def name_key(name: str) -> str:
    """Για τα διπλά: χωρίς κεφαλαία, τόνους και περιττά κενά («ALPHA  HD» = «Alpha HD»)."""
    text = unicodedata.normalize("NFD", name.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip()


def without_duplicates(channels: list[dict], existing: list[dict] | None = None) -> list[dict]:
    """Τα κανάλια χωρίς όσα έχουν ίδιο όνομα (ή ίδιο link) με προηγούμενο ή με τα existing."""
    seen_names = {name_key(c["name"]) for c in existing or []}
    seen_urls = {c["url"] for c in existing or []}
    result = []
    for c in channels:
        key = name_key(c["name"])
        if key in seen_names or c["url"] in seen_urls:
            continue
        seen_names.add(key)
        seen_urls.add(c["url"])
        result.append(c)
    return result


def normalize(data: dict) -> dict:
    """Καθαρά δεδομένα: κάθε κατηγορία καναλιού υπάρχει και στη λίστα κατηγοριών."""
    channels = [c for c in (clean_channel(x) for x in data.get("channels", []) if isinstance(x, dict)) if c]
    categories: list[str] = []
    for name in list(data.get("categories", [])) + [c["category"] for c in channels]:
        name = str(name or "").strip()
        if name and name not in categories:
            categories.append(name)
    return {"categories": categories, "channels": channels}


def load() -> dict:
    with _lock:
        try:
            with open(CHANNELS_PATH, encoding="utf-8") as f:
                return normalize(json.load(f))
        except (OSError, ValueError, AttributeError):
            return empty()


def save(data: dict) -> dict:
    data = normalize(data)
    with _lock:
        os.makedirs(os.path.dirname(CHANNELS_PATH), exist_ok=True)
        tmp = CHANNELS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CHANNELS_PATH)
    return data


def payload(data: dict) -> dict:
    """Αυτό που παίρνει η TV. "version" αλλάζει με κάθε αλλαγή της λίστας."""
    data = normalize(data)
    # Τα κανάλια εκτός λειτουργίας δεν πάνε στην TV· οι αριθμοί των άλλων δεν αλλάζουν.
    channels = [{"n": i + 1, **{k: v for k, v in c.items() if k != "offline"}}
                for i, c in enumerate(data["channels"]) if not c.get("offline")]
    body = {"categories": data["categories"], "channels": channels}
    version = hashlib.sha1(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return {"version": version, **body}


# ---------- M3U ----------

_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')
# Γραμμή-link ροής (http, https, rtmp, rtsp, udp, mms…): όχι σκουπίδια (π.χ. HTML σελίδας).
_STREAM_RE = re.compile(r"^[a-z][a-z0-9+.-]{1,9}://\S+$", re.IGNORECASE)
_GITHUB_BLOB_RE = re.compile(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/]+)/(?:blob|raw)/(.+)$", re.IGNORECASE)


def raw_list_url(url: str) -> str:
    """Link σελίδας GitHub (…/blob/…) → το ίδιο το αρχείο (raw.githubusercontent.com)."""
    match = _GITHUB_BLOB_RE.match(url.split("?", 1)[0].split("#", 1)[0])
    if match:
        user, repo, rest = match.groups()
        return f"https://raw.githubusercontent.com/{user}/{repo}/{rest}"
    return url


def looks_like_html(text: str) -> bool:
    """Κατέβηκε ιστοσελίδα αντί για λίστα M3U;"""
    head = text.lstrip("\ufeff \r\n\t")[:1000].lower()
    return head.startswith("<") and ("<html" in head or "<!doctype" in head)


def parse_m3u(text: str, default_category: str = "") -> list[dict]:
    """#EXTINF (tvg-logo, group-title, όνομα μετά το κόμμα), #EXTVLCOPT (user agent/referrer),
    #EXTGRP και μετά το URL."""
    channels = []
    info: dict = {}
    for line in text.lstrip("\ufeff").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.upper().startswith("#EXTINF"):
            head, _, name = line.partition(",")
            attrs = dict(_ATTR_RE.findall(head))
            info = {
                "name": name.strip() or attrs.get("tvg-name", ""),
                "logo": attrs.get("tvg-logo", ""),
                "category": attrs.get("group-title", "") or info.get("category", ""),
            }
        elif line.upper().startswith("#EXTGRP:"):
            info["category"] = line.split(":", 1)[1].strip()
        elif line.upper().startswith("#EXTVLCOPT:"):
            key, _, value = line.split(":", 1)[1].partition("=")
            if key.strip().lower() == "http-user-agent":
                info["user_agent"] = value.strip()
            elif key.strip().lower() in ("http-referrer", "http-referer"):
                info["referer"] = value.strip()
        elif not line.startswith("#"):
            if not _STREAM_RE.match(line):
                info = {}
                continue
            channel = clean_channel({
                **info,
                "url": line,
                "name": info.get("name") or line.rsplit("/", 1)[-1],
                "category": info.get("category") or default_category,
            })
            if channel:
                channels.append(channel)
            info = {}
    return channels


def to_m3u(data: dict) -> str:
    lines = ["#EXTM3U"]
    for c in normalize(data)["channels"]:
        attrs = ""
        if c["logo"]:
            attrs += f' tvg-logo="{c["logo"]}"'
        if c["category"]:
            attrs += f' group-title="{c["category"]}"'
        lines.append(f"#EXTINF:-1{attrs},{c['name']}")
        if c["user_agent"]:
            lines.append(f"#EXTVLCOPT:http-user-agent={c['user_agent']}")
        if c["referer"]:
            lines.append(f"#EXTVLCOPT:http-referrer={c['referer']}")
        lines.append(c["url"])
    return "\n".join(lines) + "\n"


_HLS_TAGS = ("#EXT-X-TARGETDURATION", "#EXT-X-STREAM-INF", "#EXT-X-MEDIA-SEQUENCE", "#EXT-X-PLAYLIST-TYPE")


def is_stream_playlist(text: str) -> bool:
    """Το .m3u8 ενός καναλιού (HLS) και όχι λίστα καναλιών;"""
    head = text[:20000].upper()
    return any(tag in head for tag in _HLS_TAGS)


def fetch_link(url: str, timeout: float = 20) -> tuple[str, str]:
    """Τι είναι το link: ("list", κείμενο) για λίστα M3U, ("stream", "") για ένα κανάλι
    (HLS ή κατευθείαν βίντεο). Το βίντεο δεν κατεβαίνει: κοιτάμε μόνο την αρχή."""
    request = urllib.request.Request(raw_list_url(url), headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0 Safari/537.36",
        "Accept": "*/*",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = (response.headers.get("Content-Type") or "").lower()
        first = response.read(64 * 1024)
        media = content_type.startswith(("video/", "audio/")) and "mpegurl" not in content_type  # (.m3u = audio/x-mpegurl)
        if media or b"\x00" in first:
            return "stream", ""
        raw = first + response.read(20 * 1024 * 1024)
    text = _decode(raw)
    return ("stream", "") if is_stream_playlist(text) else ("list", text)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1253", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def fetch_text(url: str, timeout: float = 20) -> str:
    """Κατεβάζει μια λίστα M3U από link."""
    # Κάποιοι servers απορρίπτουν άγνωστους πελάτες: ζητάμε τη λίστα σαν browser/player.
    url = raw_list_url(url)
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0 Safari/537.36",
        "Accept": "*/*",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(20 * 1024 * 1024)
    for encoding in ("utf-8-sig", "cp1253", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


# Ο έλεγχος συστήνεται όπως ο player της TV (κάποιοι servers κόβουν άλλους πελάτες).
PLAYER_USER_AGENT = ("Mozilla/5.0 (Linux; Android 10; Android TV) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/120.0 Safari/537.36")
CHECK_TIME_LIMIT = 30.0   # δευτερόλεπτα το πολύ ανά κανάλι (με τις επαναλήψεις)


class _Transient(Exception):
    """Αποτυχία που μπορεί να είναι προσωρινή (timeout, 5xx, κομμένη σύνδεση): ξαναδοκιμάζεται."""


def _fetch(url: str, headers: dict, timeout: float, limit: int = 64 * 1024, byte_range: bool = False):
    """(τελικό URL, content-type, πρώτα bytes). HTTPError 4xx = οριστικό· τα υπόλοιπα _Transient."""
    import socket
    import urllib.error

    request = urllib.request.Request(url, headers={**headers, **({"Range": "bytes=0-4095"} if byte_range else {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.geturl(), (response.headers.get("Content-Type") or "").lower(), response.read(limit)
    except urllib.error.HTTPError as exc:
        if exc.code >= 500 or exc.code in (408, 429):
            raise _Transient(str(exc)) from exc
        raise
    except (TimeoutError, socket.timeout, ConnectionError, urllib.error.URLError, OSError) as exc:
        raise _Transient(str(exc)) from exc


def _playlist_lines(data: bytes) -> list[str]:
    return [line.strip() for line in data.decode("utf-8", "replace").lstrip("\ufeff").splitlines() if line.strip()]


def _probe(url: str, headers: dict, timeout: float) -> bool:
    """Ένας έλεγχος: True δουλεύει, False οριστικά νεκρό· _Transient = ξαναδοκίμασε."""
    import urllib.error
    import urllib.parse

    try:
        final, ctype, data = _fetch(url, headers, timeout)
    except urllib.error.HTTPError:
        return False  # 403/404/410…: δεν θα παίξει ούτε στην TV
    head = data.lstrip()[:200].lower()
    if head.startswith(b"#extm3u") or "mpegurl" in ctype:
        lines = _playlist_lines(data)
        if not lines or not lines[0].upper().startswith("#EXTM3U"):
            return False
        # Master playlist: ελέγχεται και η πρώτη ποιότητα· media playlist: το πρώτο κομμάτι.
        uris = [line for line in lines if not line.startswith("#")]
        if not uris:
            return False
        nxt = urllib.parse.urljoin(final, uris[0])
        is_master = any(line.startswith("#EXT-X-STREAM-INF") for line in lines)
        try:
            sub_final, sub_ctype, sub_data = _fetch(nxt, headers, timeout, byte_range=not is_master,
                                                    limit=64 * 1024 if is_master else 4096)
        except urllib.error.HTTPError:
            return False
        if is_master:
            sub_lines = _playlist_lines(sub_data)
            if not sub_lines or not sub_lines[0].upper().startswith("#EXTM3U"):
                return False
            segments = [line for line in sub_lines if not line.startswith("#")]
            if not segments:
                return False
            try:
                _fetch(urllib.parse.urljoin(sub_final, segments[0]), headers, timeout, limit=4096, byte_range=True)
            except urllib.error.HTTPError:
                return False
        return True
    # Ιστοσελίδα αντί για βίντεο (σελίδα σφάλματος, «το κανάλι δεν υπάρχει»…)
    if "text/html" in ctype or head.startswith((b"<!doctype", b"<html")):
        return False
    return len(data) > 0


def check_url(url: str, user_agent: str = "", referer: str = "", timeout: float = 10) -> bool | None:
    """Παίζει το κανάλι; True / False, ή None όταν δεν γίνεται να ελεγχθεί (π.χ. rtmp/udp).
    Για HLS ελέγχει και ότι η λίστα είναι πραγματική λίστα και ότι απαντά το πρώτο κομμάτι
    βίντεο. Οι προσωρινές αποτυχίες (timeout, σφάλμα server) ξαναδοκιμάζονται πριν κριθεί νεκρό."""
    import time

    if not url.lower().startswith(("http://", "https://")):
        return None
    headers = {"User-Agent": user_agent or PLAYER_USER_AGENT, "Accept": "*/*"}
    if referer:
        headers["Referer"] = referer
    deadline = time.monotonic() + CHECK_TIME_LIMIT
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining < 2:
            break
        try:
            return _probe(url, headers, min(timeout, remaining))
        except _Transient:
            if attempt < 2:
                time.sleep(1.0 + attempt)
        except Exception:
            return False
    return False