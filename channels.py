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
    }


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
    channels = [{"n": i + 1, **c} for i, c in enumerate(data["channels"])]
    body = {"categories": data["categories"], "channels": channels}
    version = hashlib.sha1(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return {"version": version, **body}


# ---------- M3U ----------

_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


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


def fetch_text(url: str, timeout: float = 20) -> str:
    """Κατεβάζει μια λίστα M3U από link."""
    request = urllib.request.Request(url, headers={"User-Agent": "TVmedia"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(20 * 1024 * 1024)
    for encoding in ("utf-8-sig", "cp1253", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def check_url(url: str, user_agent: str = "", referer: str = "", timeout: float = 8) -> bool:
    """Απαντά το κανάλι; (για τον έλεγχο νεκρών link)"""
    headers = {"User-Agent": user_agent or "Mozilla/5.0"}
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(1024)
            return response.status < 400
    except Exception:
        return False
