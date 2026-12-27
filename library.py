"""Video club: οι ταινίες και οι σειρές των φακέλων σου, με στοιχεία από το TMDB.

- Ψάχνει βίντεο στους φακέλους που διάλεξες και καταλαβαίνει από το όνομα του αρχείου
  τίτλο, χρονιά και επεισόδιο (S01E02, 1x02).
- Ρωτάει το TMDB (με το δικό σου δωρεάν κλειδί) για αφίσα, φόντο, περιγραφή, βαθμολογία
  και είδος. Οι απαντήσεις κρατιούνται (library.json), ώστε κάθε αρχείο να ψάχνεται μία φορά.
- Οι εικόνες δεν κατεβαίνουν στον υπολογιστή: η TV τις παίρνει απευθείας από το TMDB.

This product uses the TMDB API but is not endorsed or certified by TMDB.
"""

import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

LIBRARY_PATH = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "TVmedia", "library.json")
VIDEO_EXTENSIONS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".m2ts", ".wmv", ".mpg", ".mpeg")
IMAGE_BASE = "https://image.tmdb.org/t/p/"
API_BASE = "https://api.themoviedb.org/3"
MIN_SIZE = 30 * 1024 * 1024  # μικρότερα αρχεία είναι συνήθως trailers / samples

_lock = threading.Lock()

# ---------- όνομα αρχείου -> τίτλος / χρονιά / επεισόδιο ----------

_EPISODE_RES = (
    re.compile(r"[Ss](\d{1,2})[ ._-]?[Ee](\d{1,3})"),
    re.compile(r"(?<!\d)(\d{1,2})x(\d{2,3})(?!\d)"),
    re.compile(r"[Ss]eason[ ._-]?(\d{1,2}).*?[Ee]pisode[ ._-]?(\d{1,3})", re.I),
)
_YEAR_RE = re.compile(r"(?<!\d)(19[2-9]\d|20[0-4]\d)(?!\d)")
# Ό,τι ακολουθεί τέτοιες λέξεις δεν είναι μέρος του τίτλου.
_JUNK_RE = re.compile(
    r"\b(2160p|1080p|720p|576p|480p|4k|uhd|hdr\d*|dv|bluray|blu-ray|brrip|bdrip|webrip|web-dl|webdl|web|hdtv|"
    r"dvdrip|dvdscr|hdrip|remux|x264|x265|h264|h265|hevc|avc|xvid|divx|aac\d*|ac3|eac3|dts|ddp?5\.?1|atmos|"
    r"10bit|8bit|proper|repack|extended|unrated|directors\.?cut|imax|multi|dual|greek|ell?|subs?|nf|amzn|"
    r"dsnp|hmax|atvp|yts|yify|rarbg)\b", re.I)


def _clean_title(text: str) -> str:
    text = re.sub(r"[\[(].*?[\])]", " ", text)  # [group], (xxx)
    text = text.replace(".", " ").replace("_", " ")
    text = re.sub(r"\s+-\s*$", "", text)
    text = re.sub(r"\s{2,}", " ", text).strip(" -([")
    return text


def parse_filename(path: str) -> dict:
    """{"type": "movie"|"episode", "title", "year", "season", "episode"}"""
    name = os.path.splitext(os.path.basename(path))[0]
    for regex in _EPISODE_RES:
        match = regex.search(name)
        if match:
            season, episode = int(match.group(1)), int(match.group(2))
            title = _clean_title(name[:match.start()])
            if not title:  # «S01E02.mkv»: ο τίτλος είναι ο φάκελος (ή ο γονικός, αν αυτός είναι «Season 1»)
                folder = os.path.basename(os.path.dirname(path))
                if re.match(r"^(season|σεζόν|s)\s*\d+$", folder.strip(), re.I):
                    folder = os.path.basename(os.path.dirname(os.path.dirname(path)))
                title = _clean_title(folder)
            year = _YEAR_RE.search(title)
            if year and year.start() > 0:
                title = title[:year.start()].strip(" -(")
            return {"type": "episode", "title": title or name, "year": int(year.group(1)) if year else None,
                    "season": season, "episode": episode}
    # ταινία: τίτλος μέχρι τη χρονιά ή τις «τεχνικές» λέξεις
    cut = len(name)
    year = None
    for match in _YEAR_RE.finditer(name):
        if match.start() > 0:  # «2012.mkv»: η χρονιά είναι ο τίτλος
            year = int(match.group(1))
            cut = match.start()
    junk = _JUNK_RE.search(name)
    if junk and junk.start() > 0:
        cut = min(cut, junk.start())
    title = _clean_title(name[:cut]) or _clean_title(name)
    return {"type": "movie", "title": title, "year": year}


def find_videos(folders: list[str]) -> list[str]:
    found = []
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("sample", "samples", "extras",
                                                                                     "featurettes", "trailers")]
            for name in files:
                if not name.lower().endswith(VIDEO_EXTENSIONS) or "sample" in name.lower():
                    continue
                path = os.path.join(root, name)
                try:
                    if os.path.getsize(path) < MIN_SIZE:
                        continue
                except OSError:
                    continue
                found.append(os.path.normpath(path))
    return sorted(set(found))


def item_id(path: str) -> str:
    return hashlib.sha1(os.path.abspath(path).lower().encode("utf-8")).hexdigest()[:12]


# ---------- TMDB ----------

class TmdbError(Exception):
    pass


class Tmdb:
    """Δέχεται και τα δύο είδη κλειδιού του TMDB: «API Key» (v3) ή «API Read Access Token» (v4)."""

    def __init__(self, key: str, language: str = "el-GR"):
        self.key = key.strip()
        self.language = language
        self._genres: dict[str, dict[int, str]] = {}

    def get(self, path: str, **params) -> dict:
        headers = {"Accept": "application/json", "User-Agent": "TVmedia"}
        if self.key.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {self.key}"
        else:
            params["api_key"] = self.key
        url = f"{API_BASE}{path}?{urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})}"
        for attempt in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as response:
                    return json.loads(response.read())
            except urllib.error.HTTPError as exc:
                if exc.code == 401:
                    raise TmdbError("invalid_key") from exc
                if exc.code == 404:
                    return {}
                if exc.code == 429 and attempt < 2:  # πολλά αιτήματα: λίγη αναμονή
                    time.sleep(2 + attempt * 2)
                    continue
                raise TmdbError(f"HTTP {exc.code}") from exc
            except (OSError, ValueError) as exc:
                if attempt < 2:
                    time.sleep(1)
                    continue
                raise TmdbError(str(exc)) from exc
        return {}

    def check(self) -> bool:
        return bool(self.get("/configuration").get("images"))

    def genres(self, kind: str) -> dict[int, str]:
        if kind not in self._genres:
            data = self.get(f"/genre/{kind}/list", language=self.language)
            self._genres[kind] = {g["id"]: g["name"] for g in data.get("genres", [])}
        return self._genres[kind]

    def search(self, kind: str, title: str, year: int | None = None) -> list[dict]:
        """kind: "movie" ή "tv". Αποτελέσματα με τη σειρά του TMDB."""
        key = "year" if kind == "movie" else "first_air_date_year"
        results = self.get(f"/search/{kind}", query=title, language=self.language, **{key: year}).get("results", [])
        if not results and year:
            results = self.get(f"/search/{kind}", query=title, language=self.language).get("results", [])
        return results

    def details(self, kind: str, tmdb_id: int) -> dict:
        data = self.get(f"/{kind}/{tmdb_id}", language=self.language)
        if data and not data.get("overview") and self.language != "en-US":
            english = self.get(f"/{kind}/{tmdb_id}", language="en-US")
            data["overview"] = english.get("overview", "")
        return data

    def episode(self, tv_id: int, season: int, episode: int) -> dict:
        data = self.get(f"/tv/{tv_id}/season/{season}/episode/{episode}", language=self.language)
        if data and not data.get("overview") and self.language != "en-US":
            english = self.get(f"/tv/{tv_id}/season/{season}/episode/{episode}", language="en-US")
            data["overview"] = english.get("overview", "")
            if not data.get("name") or re.match(r"^(Επεισόδιο|Episode) \d+$", data.get("name", "")):
                data["name"] = english.get("name") or data.get("name")
        return data


def image(path: str | None, size: str) -> str:
    return f"{IMAGE_BASE}{size}{path}" if path else ""


# ---------- βιβλιοθήκη ----------

def load() -> dict:
    with _lock:
        try:
            with open(LIBRARY_PATH, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
    data.setdefault("items", {})      # path -> item
    data.setdefault("matches", {})    # "movie|τίτλος|χρονιά" -> στοιχεία TMDB (ή {} = δεν βρέθηκε)
    data.setdefault("overrides", {})  # path -> {"kind": "movie"|"tv", "tmdb_id": n}  (διόρθωση αντιστοίχισης)
    data.setdefault("episodes", {})   # "tvid|s|e" -> στοιχεία επεισοδίου
    return data


def save(data: dict):
    with _lock:
        os.makedirs(os.path.dirname(LIBRARY_PATH), exist_ok=True)
        tmp = LIBRARY_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, LIBRARY_PATH)


def _match_info(tmdb: Tmdb, kind: str, tmdb_id: int) -> dict:
    d = tmdb.details(kind, tmdb_id)
    if not d:
        return {}
    date = d.get("release_date") if kind == "movie" else d.get("first_air_date")
    return {
        "tmdb_id": tmdb_id,
        "title": d.get("title") or d.get("name") or "",
        "original_title": d.get("original_title") or d.get("original_name") or "",
        "year": int(date[:4]) if date and date[:4].isdigit() else None,
        "overview": d.get("overview") or "",
        "poster": image(d.get("poster_path"), "w342"),
        "backdrop": image(d.get("backdrop_path"), "w780"),
        "rating": round(float(d.get("vote_average") or 0), 1),
        "genres": [g["name"] for g in d.get("genres", [])],
    }


def _best(results: list[dict], title: str, year: int | None, kind: str) -> dict | None:
    if not results:
        return None
    if year:
        key = "release_date" if kind == "movie" else "first_air_date"
        for r in results[:5]:
            if (r.get(key) or "")[:4] == str(year):
                return r
    return results[0]


def lookup(tmdb: Tmdb, data: dict, kind: str, title: str, year: int | None) -> dict:
    """Στοιχεία TMDB για τίτλο (με cache). {} αν δεν βρέθηκε."""
    key = f"{kind}|{title.lower()}|{year or ''}"
    if key in data["matches"]:
        return data["matches"][key]
    best = _best(tmdb.search(kind, title, year), title, year, kind)
    info = _match_info(tmdb, kind, best["id"]) if best else {}
    data["matches"][key] = info
    return info


def episode_info(tmdb: Tmdb, data: dict, tv_id: int, season: int, episode: int) -> dict:
    key = f"{tv_id}|{season}|{episode}"
    if key not in data["episodes"]:
        e = tmdb.episode(tv_id, season, episode)
        data["episodes"][key] = {
            "name": e.get("name") or "",
            "overview": e.get("overview") or "",
            "still": image(e.get("still_path"), "w300"),
            "runtime": e.get("runtime") or 0,
        } if e else {}
    return data["episodes"][key]


def build_item(path: str, data: dict, tmdb: Tmdb | None) -> dict:
    parsed = parse_filename(path)
    try:
        added = int(os.path.getmtime(path))
    except OSError:
        added = 0
    item = {"id": item_id(path), "path": path, "type": parsed["type"], "added": added,
            "title": parsed["title"], "year": parsed["year"], "overview": "", "poster": "", "backdrop": "",
            "rating": 0, "genres": [], "matched": False}
    if parsed["type"] == "episode":
        item.update(season=parsed["season"], episode=parsed["episode"], series=parsed["title"],
                    series_id="name:" + parsed["title"].lower(), episode_title="", still="")
    if tmdb is None:
        return item
    override = data["overrides"].get(path)
    kind = "tv" if parsed["type"] == "episode" else "movie"
    if override:
        kind = override["kind"]
        key = f"id|{kind}|{override['tmdb_id']}"
        if key not in data["matches"]:
            data["matches"][key] = _match_info(tmdb, kind, override["tmdb_id"])
        info = data["matches"][key]
    else:
        info = lookup(tmdb, data, kind, parsed["title"], parsed["year"])
    if not info:
        return item
    item.update(title=info["title"], year=info["year"], overview=info["overview"], poster=info["poster"],
                backdrop=info["backdrop"], rating=info["rating"], genres=info["genres"], matched=True,
                tmdb_id=info["tmdb_id"])
    if kind == "tv":
        if item["type"] != "episode":  # διόρθωση: ταινία -> επεισόδιο χωρίς SxxEyy
            item.update(type="episode", season=1, episode=1)
        item.update(series=info["title"], series_id=f"tv:{info['tmdb_id']}", series_overview=info["overview"])
        ep = episode_info(tmdb, data, info["tmdb_id"], item["season"], item["episode"])
        if ep:
            item.update(episode_title=ep["name"], still=ep["still"], overview=ep["overview"] or info["overview"])
    elif item["type"] == "episode":  # διόρθωση: επεισόδιο -> ταινία
        item["type"] = "movie"
        for k in ("season", "episode", "series", "series_id", "episode_title", "still"):
            item.pop(k, None)
    return item


def scan(folders: list[str], key: str, language: str = "el-GR", progress=None, rebuild: bool = False) -> dict:
    """Σαρώνει τους φακέλους· ψάχνει στο TMDB μόνο ό,τι είναι καινούργιο (ή όλα με rebuild).
    progress(done, total). Επιστρέφει τη βιβλιοθήκη."""
    data = load()
    tmdb = Tmdb(key, language) if key else None
    if data.get("language") != language or data.get("has_key") != bool(key):
        rebuild = True  # άλλη γλώσσα ή νέο κλειδί: ξανά τα στοιχεία
        data["matches"], data["episodes"] = {}, {}
    data["language"], data["has_key"] = language, bool(key)
    paths = find_videos(folders)
    old = data["items"]
    items = {}
    for index, path in enumerate(paths):
        previous = old.get(path)
        if previous and not rebuild and (previous.get("matched") or tmdb is None):
            items[path] = previous
        else:
            items[path] = build_item(path, data, tmdb)
        if progress:
            progress(index + 1, len(paths))
        if index % 20 == 19:  # αποθήκευση στην πορεία, για να μη χαθεί δουλειά
            data["items"] = {**old, **items}
            save(data)
    data["items"] = items
    data["overrides"] = {p: o for p, o in data["overrides"].items() if p in items}
    save(data)
    return data


def rematch(path: str, kind: str, tmdb_id: int, key: str, language: str = "el-GR") -> dict:
    """Διόρθωση αντιστοίχισης ενός αρχείου (και όσων άλλων επεισοδίων της ίδιας σειράς)."""
    data = load()
    tmdb = Tmdb(key, language)
    old = data["items"].get(path, {})
    targets = [path]
    if old.get("type") == "episode":  # όλα τα επεισόδια με την ίδια (λάθος) σειρά
        targets = [p for p, it in data["items"].items() if it.get("series_id") == old.get("series_id")] or [path]
    for p in targets:
        data["overrides"][p] = {"kind": kind, "tmdb_id": tmdb_id}
        data["items"][p] = build_item(p, data, tmdb)
    save(data)
    return data
