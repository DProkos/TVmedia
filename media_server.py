"""HTTP server στο τοπικό δίκτυο για το VLC της TV.

- /media/<token>/...: σερβίρει τοπικά αρχεία βίντεο.
- /sub/<token>/...: υπότιτλοι τοπικών αρχείων, μετατρεπμένοι σε UTF-8.
- /proxy/<token>/...?u=<url>: περνάει online βίντεο μέσα από τον υπολογιστή,
  προσθέτοντας headers (Referer κλπ.) που ο server απαιτεί αλλά το VLC της TV
  δεν μπορεί να στείλει. Στα HLS playlists ξαναγράφει τα links ώστε και τα
  κομμάτια να περνούν από το proxy.

Σερβίρει μόνο ό,τι δημοσιεύτηκε ρητά (με τυχαίο token στο URL) και υποστηρίζει
Range requests, ώστε το VLC να μπορεί να πηγαίνει μπρος-πίσω.
"""

import base64
import hashlib
import hmac
import http.server
import json
import mimetypes
import os
import queue
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

def _install_https_certificates():
    """Η Python στα Windows συχνά δεν βρίσκει τα ενδιάμεσα πιστοποιητικά και κάθε
    αίτημα HTTPS αποτυγχάνει (CERTIFICATE_VERIFY_FAILED). Το certifi φέρνει δικό
    του σύνολο πιστοποιητικών· το βάζουμε σε όλα τα urllib αιτήματα του TVmedia."""
    try:
        import ssl

        import certifi
    except ImportError:
        return
    context = ssl.create_default_context(cafile=certifi.where())
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=context)))


_install_https_certificates()

mimetypes.add_type("video/x-matroska", ".mkv")
mimetypes.add_type("video/mp2t", ".ts")
mimetypes.add_type("video/mp2t", ".m2ts")
mimetypes.add_type("video/webm", ".webm")

CHUNK = 256 * 1024
MAX_PLAYLIST = 8 * 1024 * 1024
PLAYLIST_TYPES = (
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
    "audio/mpegurl",
    "audio/x-mpegurl",
)
# Headers της απάντησης που περνάμε στο VLC όπως είναι.
PASS_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag")


def _is_playlist(url: str, content_type: str, head: bytes) -> bool:
    content_type = content_type.split(";")[0].strip().lower()
    if content_type in PLAYLIST_TYPES:
        return True
    if re.search(r"\.m3u8?(\?|$)", urllib.parse.urlsplit(url).path + "?", re.I):
        return True
    return head.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"#EXTM3U")


def _rewrite_playlist(text: str, base_url: str, proxify) -> str:
    """Κάνει κάθε URI του playlist (γραμμές και URI="..." σε tags) link του proxy."""
    def attr(match):
        return f'URI="{proxify(urllib.parse.urljoin(base_url, match.group(1)))}"'

    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            lines.append(line)
        elif stripped.startswith("#"):
            lines.append(re.sub(r'URI="([^"]+)"', attr, line))
        else:
            lines.append(proxify(urllib.parse.urljoin(base_url, stripped)))
    return "\n".join(lines) + "\n"


CLUSTER_ID = b"\x1f\x43\xb6\x75"  # αρχή Cluster στο WebM· ο Chrome ξεκινά νέο σε κάθε keyframe
MAX_GOP = 64 * 1024 * 1024
LIVE_IDLE_TIMEOUT = 30


class LiveStream:
    """Ζωντανό WebM από τη μετάδοση καρτέλας της επέκτασης.

    Κρατάει το header (ό,τι υπάρχει πριν από το πρώτο Cluster) και τα δεδομένα από
    το τελευταίο Cluster και μετά, ώστε όποιος συνδεθεί (ή ξανασυνδεθεί) να παίρνει
    ένα έγκυρο stream που ξεκινά από keyframe."""

    def __init__(self):
        self.header = bytearray()
        self.header_done = False
        self.gop = bytearray()
        self.closed = False
        self.last_data = time.time()
        self._clients: list[queue.Queue] = []
        self._cond = threading.Condition()

    def append(self, data: bytes):
        with self._cond:
            if self.closed:
                return
            self.last_data = time.time()
            if not self.header_done:
                self.header += data
                start = self.header.find(CLUSTER_ID)
                if start >= 0:
                    self.gop = self.header[start:]
                    self.header = self.header[:start]
                    self.header_done = True
                    self._cond.notify_all()
                return
            previous = len(self.gop)
            self.gop += data
            start = self.gop.rfind(CLUSTER_ID, max(0, previous - 3))
            if start > 0:
                del self.gop[:start]
            elif len(self.gop) > MAX_GOP:
                del self.gop[: len(self.gop) - MAX_GOP]
            for client in list(self._clients):
                try:
                    client.put_nowait(data)
                except queue.Full:
                    self._clients.remove(client)  # πολύ αργός πελάτης· θα ξανασυνδεθεί
                    client.put(None)

    def subscribe(self, timeout: float = 30) -> tuple[bytes, queue.Queue] | None:
        with self._cond:
            self._cond.wait_for(lambda: self.header_done or self.closed, timeout=timeout)
            if self.closed or not self.header_done:
                return None
            client: queue.Queue = queue.Queue(maxsize=600)
            self._clients.append(client)
            return bytes(self.header) + bytes(self.gop), client

    def unsubscribe(self, client: queue.Queue):
        with self._cond:
            if client in self._clients:
                self._clients.remove(client)

    def close(self):
        with self._cond:
            self.closed = True
            for client in self._clients:
                try:
                    client.put_nowait(None)
                except queue.Full:
                    pass
            self._clients.clear()
            self._cond.notify_all()


SUBTITLE_TYPES = {
    ".srt": "application/x-subrip",
    ".vtt": "text/vtt",
    ".ass": "text/x-ssa",
    ".ssa": "text/x-ssa",
}
MAX_SUBTITLE = 5 * 1024 * 1024


def decode_subtitle(data: bytes) -> str:
    """Κείμενο υποτίτλων σε σωστή κωδικοποίηση. Τα ελληνικά .srt είναι συχνά σε
    Windows-1253 (και τα δυτικά σε Windows-1252), ενώ ο player περιμένει UTF-8."""
    for bom, codec in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            return data.decode(codec, errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Στα ελληνικά σχεδόν όλα τα γράμματα είναι bytes ≥ 0xC0· στα δυτικά (é, ü…) είναι λίγα.
    letters = sum(1 for b in data if b >= 0xC0 or 65 <= b <= 90 or 97 <= b <= 122)
    high = sum(1 for b in data if b >= 0xC0)
    codec = "cp1253" if letters and high / letters > 0.3 else "cp1252"
    return data.decode(codec, errors="replace")


def srt_to_vtt(text: str) -> str:
    """SRT σε WebVTT (το Chromecast δέχεται μόνο WebVTT)."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    if text.lstrip().startswith("WEBVTT"):
        return text
    text = re.sub(r"(\d\d:\d\d:\d\d),(\d\d\d)", r"\1.\2", text)
    return "WEBVTT\n\n" + text


def local_ip_for(host: str) -> str:
    """Η IP του υπολογιστή στο δίκτυο από το οποίο φαίνεται η TV."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((host, 9))  # UDP: δεν στέλνει τίποτα, μόνο διαλέγει interface
        return s.getsockname()[0]


class MediaServer:
    def __init__(self, port: int = 8766, secret: str = ""):
        # Με το secret, κάθε τοπικό αρχείο έχει πάντα το ίδιο link (ο player της TV
        # αναγνωρίζει έτσι το βίντεο και συνεχίζει από εκεί που είχε μείνει).
        self._secret = secret.encode("utf-8")
        self._files: dict[str, str] = {}
        self._remote: dict[str, dict] = {}
        self._live: dict[str, LiveStream] = {}
        self._texts: dict[str, tuple[bytes, str]] = {}
        self._subfiles: dict[str, str] = {}  # σταθερά link υποτίτλων (video club) -> αρχείο
        # Κινητό/tablet που βρήκε μόνο του τον υπολογιστή («γεια»): καλείται με την IP του.
        self.on_hello = None
        # Το APK του TVmedia Player (για να ενημερώνονται μόνα τους τα κινητά/tablet) και η έκδοσή του.
        self.player_apk: str | None = None
        self.player_version = 0
        self.name = socket.gethostname()
        self._lock = threading.Lock()
        handler = self._make_handler()
        try:
            self.httpd = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
        except OSError:
            self.httpd = http.server.ThreadingHTTPServer(("0.0.0.0", 0), handler)
        self.httpd.daemon_threads = True
        # Η TV κλείνει συχνά συνδέσεις στη μέση (seek, έλεγχος τύπου αρχείου): δεν είναι σφάλμα.
        default_handle_error = self.httpd.handle_error
        self.httpd.handle_error = lambda request, address: (
            None if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError))
            else default_handle_error(request, address))
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def publish(self, path: str, tv_host: str) -> str:
        if self._secret:
            digest = hmac.new(self._secret, os.path.abspath(path).lower().encode("utf-8"), hashlib.sha256).digest()
            token = base64.urlsafe_b64encode(digest[:16]).decode().rstrip("=")
        else:
            token = secrets.token_urlsafe(16)
        with self._lock:
            self._files[token] = os.path.abspath(path)
        name = urllib.parse.quote(os.path.basename(path))
        return f"http://{local_ip_for(tv_host)}:{self.port}/media/{token}/{name}"

    def publish_subtitle(self, path: str, tv_host: str) -> str | None:
        """Δημοσιεύει αρχείο υποτίτλων (σε UTF-8). None αν δεν διαβάζεται."""
        try:
            if os.path.splitext(path)[1].lower() not in SUBTITLE_TYPES or os.path.getsize(path) > MAX_SUBTITLE:
                return None
            with open(path, "rb") as f:
                text = decode_subtitle(f.read())
        except OSError:
            return None
        return self.publish_subtitle_text(text, os.path.basename(path), tv_host)

    def publish_subtitle_file(self, path: str, tv_host: str) -> str | None:
        """Υπότιτλος με σταθερό link (ίδιο αρχείο = ίδιο link, και μετά από επανεκκίνηση),
        για τη βιβλιοθήκη του video club. Διαβάζεται (σε UTF-8) όταν τον ζητήσει η TV."""
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUBTITLE_TYPES:
            return None
        key = ("sub:" + os.path.abspath(path).lower()).encode("utf-8")
        digest = hmac.new(self._secret or b"tvmedia", key, hashlib.sha256).digest()
        token = base64.urlsafe_b64encode(digest[:16]).decode().rstrip("=")
        with self._lock:
            self._subfiles[token] = os.path.abspath(path)
        return f"http://{local_ip_for(tv_host)}:{self.port}/sub/{token}/{urllib.parse.quote(os.path.basename(path))}"

    def publish_subtitle_text(self, text: str, name: str, tv_host: str) -> str:
        """Υπότιτλοι από κείμενο (π.χ. από την επέκταση). Ο τύπος από την κατάληξη ή το περιεχόμενο."""
        ext = os.path.splitext(name)[1].lower()
        if ext not in SUBTITLE_TYPES:
            ext = ".vtt" if text.lstrip("\ufeff \r\n").startswith("WEBVTT") else ".srt"
            name += ext
        token = secrets.token_urlsafe(16)
        with self._lock:
            self._texts[token] = (text.encode("utf-8"), SUBTITLE_TYPES[ext] + "; charset=utf-8")
        return f"http://{local_ip_for(tv_host)}:{self.port}/sub/{token}/{urllib.parse.quote(name)}"

    def publish_remote(self, url: str, headers: dict, tv_host: str) -> str:
        """Επιστρέφει link του proxy που ανοίγει το `url` με τα δοσμένα headers."""
        token = secrets.token_urlsafe(16)
        with self._lock:
            self._remote[token] = dict(headers)
        return f"http://{local_ip_for(tv_host)}:{self.port}" + self._proxy_path(token, url)

    @staticmethod
    def _proxy_path(token: str, url: str) -> str:
        name = os.path.basename(urllib.parse.urlsplit(url).path) or "stream"
        name = urllib.parse.quote(name[:80])
        return f"/proxy/{token}/{name}?u={urllib.parse.quote(url, safe='')}"

    # ---------- Μετάδοση καρτέλας ----------

    def create_live(self) -> str:
        """Νέο live stream· επιστρέφει το token του. Κλείνει όσα έχουν μείνει."""
        token = secrets.token_urlsafe(16)
        with self._lock:
            old = list(self._live.values())
            self._live = {token: LiveStream()}
        for stream in old:
            stream.close()
        threading.Thread(target=self._watch_live, args=(token,), daemon=True).start()
        return token

    def live(self, token: str) -> LiveStream | None:
        with self._lock:
            return self._live.get(token)

    def live_url(self, token: str, tv_host: str) -> str:
        return f"http://{local_ip_for(tv_host)}:{self.port}/live/{token}/tab.webm"

    def close_live(self, token: str | None = None):
        with self._lock:
            tokens = [token] if token else list(self._live)
            streams = [self._live.pop(t) for t in tokens if t in self._live]
        for stream in streams:
            stream.close()

    def _watch_live(self, token: str):
        # Αν η επέκταση σταματήσει να στέλνει (καρτέλα έκλεισε, Chrome κόλλησε), κλείνει.
        while True:
            time.sleep(5)
            stream = self.live(token)
            if stream is None or stream.closed:
                return
            if time.time() - stream.last_data > LIVE_IDLE_TIMEOUT:
                self.close_live(token)
                return

    def shutdown(self):
        self.close_live()
        self.httpd.shutdown()

    def path_for_token(self, token: str) -> str | None:
        """Το τοπικό αρχείο πίσω από ένα link /media/<token>/ (αν το δημοσίευσε αυτός ο server)."""
        return self._lookup(token)

    def _lookup(self, token: str) -> str | None:
        with self._lock:
            return self._files.get(token)

    def _lookup_remote(self, token: str) -> dict | None:
        with self._lock:
            return self._remote.get(token)

    def _make_handler(server):
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def do_HEAD(self):
                self._dispatch(send_body=False)

            def do_GET(self):
                self._dispatch(send_body=True)

            def do_POST(self):
                # «Γεια, είμαι εδώ» από TVmedia Player (κινητό/tablet): ο υπολογιστής ελέγχει
                # την IP από όπου ήρθε (όχι κάτι που γράφει το αίτημα) και της στέλνει το video club.
                length = min(int(self.headers.get("Content-Length", 0) or 0), 4096)
                if length:
                    self.rfile.read(length)
                if self.path != "/tvmedia/hello" or server.on_hello is None:
                    self._send_empty(404)
                    return
                ip = self.client_address[0]
                threading.Thread(target=server.on_hello, args=(ip,), daemon=True).start()
                self._send_json({"ok": True, "app": "tvmedia-pc", "name": server.name,
                                 "player_version": server.player_version if server.player_apk else 0})

            def _send_json(self, body: dict):
                payload = json.dumps(body).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def _dispatch(self, send_body: bool):
                if self.path == "/tvmedia":
                    # Για να βρίσκουν τα κινητά τον υπολογιστή στο δίκτυο.
                    self._send_json({"app": "tvmedia-pc", "name": server.name,
                                     "player_version": server.player_version if server.player_apk else 0})
                    return
                if self.path == "/tvmedia/player.apk":
                    self._player_apk(send_body)
                    return
                if self.path.startswith("/proxy/"):
                    self._proxy(send_body)
                elif self.path.startswith("/live/"):
                    self._live(send_body)
                elif self.path.startswith("/sub/"):
                    self._subtitle(send_body)
                else:
                    self._serve(send_body)

            def _player_apk(self, send_body: bool):
                """Το νεότερο APK του player (το ίδιο με το GitHub): τα κινητά ενημερώνονται από εδώ."""
                path = server.player_apk
                try:
                    size = os.path.getsize(path) if path else -1
                except OSError:
                    size = -1
                if size < 0:
                    self._send_empty(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                if send_body:
                    try:
                        with open(path, "rb") as f:
                            shutil.copyfileobj(f, self.wfile, 256 * 1024)
                    except (OSError, ConnectionError):
                        pass

            def _send_empty(self, status: int):
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _subtitle(self, send_body: bool):
                match = re.match(r"^/sub/([\w-]+)/", self.path)
                with server._lock:
                    item = server._texts.get(match.group(1)) if match else None
                    sub_path = server._subfiles.get(match.group(1)) if match and item is None else None
                if item is None and sub_path:
                    try:
                        if os.path.getsize(sub_path) <= MAX_SUBTITLE:
                            with open(sub_path, "rb") as f:
                                ext = os.path.splitext(sub_path)[1].lower()
                                item = (decode_subtitle(f.read()).encode("utf-8"),
                                        SUBTITLE_TYPES[ext] + "; charset=utf-8")
                    except OSError:
                        item = None
                if item is None:
                    self._send_empty(404)
                    return
                data, mime = item
                # ?vtt=1: για Chromecast (θέλει WebVTT και CORS).
                if "vtt=1" in self.path.partition("?")[2] and mime.startswith("application/x-subrip"):
                    data = srt_to_vtt(data.decode("utf-8", errors="replace")).encode("utf-8")
                    mime = "text/vtt; charset=utf-8"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if send_body:
                    self.wfile.write(data)

            def _live(self, send_body: bool):
                match = re.match(r"^/live/([\w-]+)/", self.path)
                stream = server.live(match.group(1)) if match else None
                subscription = stream.subscribe() if stream else None
                if subscription is None:
                    self._send_empty(404)
                    return
                initial, client = subscription
                try:
                    # Χωρίς Content-Length: το stream τελειώνει όταν κλείσει η σύνδεση.
                    self.send_response(200)
                    self.send_header("Content-Type", "video/webm")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    if not send_body:
                        return
                    self.wfile.write(initial)
                    while True:
                        data = client.get(timeout=LIVE_IDLE_TIMEOUT)
                        if data is None:
                            break
                        self.wfile.write(data)
                except (queue.Empty, ConnectionError, OSError):
                    pass
                finally:
                    stream.unsubscribe(client)

            def _proxy(self, send_body: bool):
                split = urllib.parse.urlsplit(self.path)
                match = re.match(r"^/proxy/([\w-]+)/", split.path)
                headers = server._lookup_remote(match.group(1)) if match else None
                target = urllib.parse.parse_qs(split.query).get("u", [""])[0]
                if headers is None or not target.lower().startswith(("http://", "https://")):
                    self._send_empty(404)
                    return
                token = match.group(1)

                request_headers = dict(headers)
                if self.headers.get("Range"):
                    request_headers["Range"] = self.headers["Range"]
                request = urllib.request.Request(target, headers=request_headers)
                try:
                    resp = urllib.request.urlopen(request, timeout=20)
                except urllib.error.HTTPError as exc:
                    self._send_empty(exc.code)
                    return
                except Exception:
                    self._send_empty(502)
                    return

                try:
                    with resp:
                        content_type = resp.headers.get("Content-Type", "")
                        head = resp.read(64)
                        if _is_playlist(target, content_type, head):
                            body = head + resp.read(MAX_PLAYLIST)
                            text = body.decode("utf-8", errors="replace")
                            text = _rewrite_playlist(
                                text, resp.geturl(), lambda u: server._proxy_path(token, u)
                            )
                            data = text.encode("utf-8")
                            self.send_response(200)
                            self.send_header("Content-Type", "application/vnd.apple.mpegurl")
                            self.send_header("Content-Length", str(len(data)))
                            self.send_header("Cache-Control", "no-cache")
                            self.end_headers()
                            if send_body:
                                self.wfile.write(data)
                            return

                        self.send_response(resp.status)
                        for name in PASS_HEADERS:
                            if resp.headers.get(name):
                                self.send_header(name, resp.headers[name])
                        if not resp.headers.get("Content-Length"):
                            self.send_header("Connection", "close")
                            self.close_connection = True
                        self.end_headers()
                        if not send_body:
                            return
                        self.wfile.write(head)
                        while True:
                            data = resp.read(CHUNK)
                            if not data:
                                break
                            self.wfile.write(data)
                except (ConnectionError, OSError):
                    pass  # το VLC κλείνει συνδέσεις όταν κάνει seek ή αλλάζει ποιότητα

            def _serve(self, send_body: bool):
                match = re.match(r"^/media/([\w-]+)/", self.path)
                path = server._lookup(match.group(1)) if match else None
                if not path or not os.path.isfile(path):
                    self.send_error(404)
                    return

                size = os.path.getsize(path)
                start, end = 0, size - 1
                status = 200
                range_header = self.headers.get("Range", "")
                m = re.match(r"bytes=(\d*)-(\d*)$", range_header.strip())
                if m and (m.group(1) or m.group(2)):
                    if m.group(1):
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else size - 1
                    else:
                        start = max(0, size - int(m.group(2)))
                    end = min(end, size - 1)
                    if start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status = 206

                length = end - start + 1
                self.send_response(status)
                self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(length))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.end_headers()
                if not send_body:
                    return

                try:
                    with open(path, "rb") as f:
                        f.seek(start)
                        remaining = length
                        while remaining > 0:
                            data = f.read(min(CHUNK, remaining))
                            if not data:
                                break
                            self.wfile.write(data)
                            remaining -= len(data)
                except (ConnectionError, OSError):
                    pass  # το VLC κλείνει συνδέσεις όταν κάνει seek

        return Handler
