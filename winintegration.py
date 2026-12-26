"""Ενσωμάτωση στα Windows (μόνο HKCU, χωρίς δικαιώματα διαχειριστή):
εκκίνηση με τα Windows, "Play to TV" στο δεξί κλικ των αρχείων βίντεο και
"Υπότιτλοι στην TV" στο δεξί κλικ των αρχείων υποτίτλων."""

import os
import sys
import winreg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "TVmedia"
VERB = "TVmedia.PlayToTV"
VIDEO_EXTENSIONS = (
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".m2ts",
    ".flv", ".wmv", ".mpg", ".mpeg", ".3gp", ".vob",
)
SUBTITLE_EXTENSIONS = (".srt", ".vtt", ".ass", ".ssa")


def app_command() -> str:
    """Η εντολή που ξεκινά το TVmedia (το exe, ή το app.py όταν τρέχει από κώδικα)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")
    return f'"{pythonw}" "{script}"'


def app_icon() -> str:
    if getattr(sys, "frozen", False):
        return sys.executable
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.ico")


def is_start_with_windows() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_start_with_windows(enabled: bool):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, f"{app_command()} --minimized")
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def _verb_key(ext: str) -> str:
    return rf"Software\Classes\SystemFileAssociations\{ext}\shell\{VERB}"


def register_context_menu(label: str, subtitle_label: str):
    """Το TVmedia ξεχωρίζει μόνο του αν το αρχείο είναι βίντεο ή υπότιτλος."""
    command = f'{app_command()} --play "%1"'
    entries = [(ext, label) for ext in VIDEO_EXTENSIONS] + [(ext, subtitle_label) for ext in SUBTITLE_EXTENSIONS]
    for ext, text in entries:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _verb_key(ext)) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, text)
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, app_icon())
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _verb_key(ext) + r"\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, command)


def unregister_context_menu():
    for ext in VIDEO_EXTENSIONS + SUBTITLE_EXTENSIONS:
        for sub in (r"\command", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _verb_key(ext) + sub)
            except OSError:
                pass
