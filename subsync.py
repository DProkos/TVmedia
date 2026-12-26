"""Αυτόματος συγχρονισμός υποτίτλων με τον ήχο ενός τοπικού βίντεο.

Η ιδέα (όπως στο ffsubsync): από τον ήχο βγαίνει ένα σήμα "μιλάνε τώρα", από τους
υπότιτλους ένα σήμα "υπάρχει υπότιτλος τώρα". Η μετατόπιση που τα κάνει να ταιριάζουν
καλύτερα (cross-correlation με FFT) είναι η διόρθωση. Δοκιμάζονται και οι συνηθισμένες
διαφορές ταχύτητας (υπότιτλοι για 25 fps σε βίντεο 23,976 κλπ.).

Χρειάζεται το ffmpeg (για τον ήχο) και το numpy.
"""

import glob
import os
import re
import shutil
import subprocess
import threading

FRAME_MS = 20          # ανάλυση του σήματος
SAMPLE_RATE = 8000
MAX_OFFSET_MS = 10 * 60 * 1000
MIN_CONFIDENCE = 6.0   # πόσο ξεχωρίζει η καλύτερη μετατόπιση από τις υπόλοιπες
# Λόγοι ταχύτητας: υπότιτλοι φτιαγμένοι για άλλα fps (π.χ. PAL 25 έναντι 23,976).
SCALES = (1.0, 25 / 23.976, 23.976 / 25, 25 / 24, 24 / 25, 24 / 23.976, 23.976 / 24)

_CUE_TIME = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})([,.])(\d{3})")
_ASS_LINE = re.compile(r"^(Dialogue:\s*[^,]*,)(\d+:\d{2}:\d{2}\.\d{2}),(\d+:\d{2}:\d{2}\.\d{2}),")


def find_ffmpeg() -> str | None:
    """Το ffmpeg: δίπλα στο πρόγραμμα, στο PATH ή εγκατεστημένο με winget."""
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, "ffmpeg.exe"), shutil.which("ffmpeg")):
        if candidate and os.path.isfile(candidate):
            return candidate
    local = os.environ.get("LOCALAPPDATA", "")
    found = glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "*", "bin", "ffmpeg.exe"))
    return found[0] if found else None


def _ms(h: str, m: str, s: str, frac: str, frac_ms: int) -> int:
    return ((int(h or 0) * 60 + int(m)) * 60 + int(s)) * 1000 + int(frac) * frac_ms


def parse_cues(text: str) -> list[tuple[int, int]]:
    """[(αρχή, τέλος)] σε ms, από SRT, WebVTT ή SSA/ASS."""
    cues = []
    for line in text.splitlines():
        if "-->" in line:
            times = _CUE_TIME.findall(line)
            if len(times) >= 2:
                (h1, m1, s1, _, f1), (h2, m2, s2, _, f2) = times[:2]
                cues.append((_ms(h1, m1, s1, f1, 1), _ms(h2, m2, s2, f2, 1)))
        else:
            match = _ASS_LINE.match(line)
            if match:
                start, end = (re.match(r"(\d+):(\d{2}):(\d{2})\.(\d{2})", t).groups() for t in match.groups()[1:])
                cues.append((_ms(*start[:3], start[3], 10), _ms(*end[:3], end[3], 10)))
    return [(a, b) for a, b in cues if b > a]


def apply(text: str, offset_ms: int, scale: float = 1.0) -> str:
    """Νέοι χρόνοι: t·scale + offset (σε ms, ποτέ αρνητικοί)."""
    if offset_ms == 0 and scale == 1.0:
        return text

    def fix(ms: int) -> int:
        return max(0, round(ms * scale + offset_ms))

    def cue_time(match: re.Match) -> str:
        h, m, s, sep, frac = match.groups()
        total = fix(_ms(h, m, s, frac, 1))
        return f"{total // 3600000:02d}:{total // 60000 % 60:02d}:{total // 1000 % 60:02d}{sep}{total % 1000:03d}"

    def ass_time(value: str) -> str:
        h, m, s, cs = re.match(r"(\d+):(\d{2}):(\d{2})\.(\d{2})", value).groups()
        total = fix(_ms(h, m, s, cs, 10))
        return f"{total // 3600000}:{total // 60000 % 60:02d}:{total // 1000 % 60:02d}.{total % 1000 // 10:02d}"

    lines = []
    for line in text.split("\n"):
        if "-->" in line:
            line = _CUE_TIME.sub(cue_time, line)
        else:
            match = _ASS_LINE.match(line)
            if match:
                line = f"{match.group(1)}{ass_time(match.group(2))},{ass_time(match.group(3))}," + line[match.end():]
        lines.append(line)
    return "\n".join(lines)


def speech_signal(video_path: str, ffmpeg: str):
    """Ένταση της ομιλίας ανά FRAME_MS (numpy array), από τον ήχο του βίντεο."""
    import numpy as np

    command = [ffmpeg, "-nostdin", "-v", "error", "-i", video_path, "-vn", "-sn", "-dn",
               "-af", "highpass=f=200,lowpass=f=3400", "-ac", "1", "-ar", str(SAMPLE_RATE),
               "-f", "s16le", "-"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    frame = SAMPLE_RATE * FRAME_MS // 1000
    chunk_bytes = frame * 2 * 5000
    energies = []
    leftover = b""
    try:
        while True:
            data = process.stdout.read(chunk_bytes)
            if not data:
                break
            data = leftover + data
            usable = len(data) // (frame * 2) * frame * 2
            leftover = data[usable:]
            samples = np.frombuffer(data[:usable], dtype=np.int16).astype(np.float32).reshape(-1, frame)
            energies.append(np.log10((samples ** 2).mean(axis=1) + 1.0))
    finally:
        process.stdout.close()
        process.wait()
    if not energies:
        return None
    energy = np.concatenate(energies)
    # Ομιλία ≈ ό,τι είναι πάνω από τη μέση ένταση της ταινίας (η σιωπή και ο θόρυβος από κάτω).
    return (energy > np.percentile(energy, 50)).astype(np.float32)


def subtitle_signal(cues: list[tuple[int, int]], length: int, scale: float):
    import numpy as np

    signal = np.zeros(length, dtype=np.float32)
    for start, end in cues:
        a, b = int(start * scale / FRAME_MS), int(end * scale / FRAME_MS)
        if a < length:
            signal[max(a, 0):min(b, length)] = 1.0
    return signal


def best_offset(speech, cues: list[tuple[int, int]]) -> tuple[int, float, float]:
    """(μετατόπιση σε ms, ταχύτητα, βεβαιότητα) που ταιριάζουν καλύτερα τους υπότιτλους στην ομιλία."""
    import numpy as np

    max_lag = MAX_OFFSET_MS // FRAME_MS
    audio = speech - speech.mean()
    size = 1
    while size < len(audio) * 2:
        size *= 2
    audio_fft = np.fft.rfft(audio, size)
    best = (0, 1.0, 0.0)
    for scale in SCALES:
        subs = subtitle_signal(cues, len(audio), scale)
        if not subs.any():
            continue
        subs -= subs.mean()
        # corr[k] = Σ audio[n] · subs[n − k]: ταιριάζουν όταν οι υπότιτλοι μετακινηθούν κατά k
        corr = np.fft.irfft(audio_fft * np.conj(np.fft.rfft(subs, size)), size)
        window = np.concatenate([corr[-max_lag:], corr[:max_lag + 1]])  # lags −max..+max
        peak = int(window.argmax())
        confidence = float((window[peak] - window.mean()) / (window.std() + 1e-9))
        if confidence > best[2]:
            best = ((peak - max_lag) * FRAME_MS, scale, confidence)
    return best


_speech_cache: dict[tuple, object] = {}
_cache_lock = threading.Lock()


def cached_speech(video_path: str, ffmpeg: str):
    """Ο ήχος κάθε ταινίας αναλύεται μία φορά (~15″ για δίωρη ταινία)."""
    try:
        stat = os.stat(video_path)
    except OSError:
        return None
    key = (os.path.abspath(video_path).lower(), stat.st_size, stat.st_mtime)
    with _cache_lock:
        if key in _speech_cache:
            return _speech_cache[key]
        speech = speech_signal(video_path, ffmpeg)
        if len(_speech_cache) >= 3:
            _speech_cache.pop(next(iter(_speech_cache)))
        _speech_cache[key] = speech
        return speech


def sync(video_path: str, subtitle_text: str) -> tuple[str, int, float, float] | None:
    """Συγχρονισμένοι υπότιτλοι: (κείμενο, μετατόπιση ms, ταχύτητα, βεβαιότητα), ή None αν δεν
    γίνεται (χωρίς ffmpeg/numpy, χωρίς ήχο) ή αν το αποτέλεσμα δεν είναι αρκετά σίγουρο."""
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        return None
    try:
        import numpy  # noqa: F401
    except ImportError:
        return None
    cues = parse_cues(subtitle_text)
    if len(cues) < 20:
        return None
    speech = cached_speech(video_path, ffmpeg)
    if speech is None or len(speech) < 1000:
        return None
    offset, scale, confidence = best_offset(speech, cues)
    if confidence < MIN_CONFIDENCE:
        return None
    return apply(subtitle_text, offset, scale), offset, scale, confidence
