"""Κείμενα του TVmedia σε ελληνικά και αγγλικά."""

import ctypes

LANGUAGES = {"el": "Ελληνικά", "en": "English"}

STRINGS = {
    "el": {
        "window_title": "{app} - VLC στην Android TV",
        "menu_help": "Βοήθεια",
        "menu_about": "Σχετικά...",
        "about_title": "Σχετικά με το {app}",
        "about_version": "Έκδοση {version}",
        "about_author": "Δημιουργός: Διονύσης Προκός",
        "about_desc": "Αναπαραγωγή video links στο VLC της Android TV μέσω ADB.",
        "close": "Κλείσιμο",
        "url_label": "Link βίντεο (Enter για Play):",
        "paste_btn": "📋 Επικόλληση",
        "tvs_label": "Τηλεοράσεις στο δίκτυο:",
        "refresh_btn": "🔄 Ανανέωση",
        "address_label": "IP τηλεόρασης (γεμίζει αυτόματα, ή γράψε χειροκίνητα):",
        "play_btn": "▶ Play στο VLC",
        "stop_btn": "⏹ Stop",
        "ext_label": "Επέκταση browser (βρίσκει video links αυτόματα):",
        "install_chrome": "🧩 Εγκατάσταση στο Chrome",
        "install_edge": "🧩 Εγκατάσταση στο Edge",
        "details_label": "Λεπτομέρειες:",
        "clear_btn": "Καθαρισμός",
        "cm_cut": "Αποκοπή",
        "cm_copy": "Αντιγραφή",
        "cm_paste": "Επικόλληση",
        "cm_select_all": "Επιλογή όλων",
        "clipboard_empty": "Το πρόχειρο είναι άδειο.",
        "searching_tvs": "Αναζήτηση τηλεοράσεων στο δίκτυο...",
        "no_tv_found": "Δεν βρέθηκε καμία τηλεόραση. Μπορείς να γράψεις την IP χειροκίνητα.",
        "found_tvs": "Βρέθηκαν {n} τηλεόραση/εις. Βάλε link και πάτα Play.",
        "ready": "Έτοιμο.",
        "server_port_busy": "Δεν άνοιξε ο τοπικός server της επέκτασης (θύρα {port} σε χρήση — μήπως είναι ήδη ανοιχτό το {app};): {error}",
        "server_ready": "Έτοιμο για την επέκταση browser (θύρα {port}).",
        "received_link": "Λήφθηκε link από επέκταση browser: {url}",
        "received_link_pick_tv": "Λήφθηκε link από browser — διάλεξε τηλεόραση και πάτα Play.",
        "ext_folder_missing": "Δεν βρέθηκε ο φάκελος της επέκτασης:\n{path}",
        "browser_missing": "Δεν βρέθηκε εγκατεστημένο {browser}.",
        "explorer_failed": "Δεν άνοιξε ο Explorer: {error}",
        "browser_failed": "Δεν άνοιξε ο browser: {error}",
        "ext_install_title": "Εγκατάσταση επέκτασης",
        "ext_install_body": (
            "Άνοιξαν ο φάκελος της επέκτασης και η σελίδα επεκτάσεων του browser.\n\n"
            "1) Ενεργοποίησε 'Λειτουργία προγραμματιστή' / 'Developer mode' (πάνω δεξιά).\n"
            "2) Πάτα 'Load unpacked' / 'Φόρτωση χωρίς πακετάρισμα'.\n"
            "3) Διάλεξε τον φάκελο 'extension' που μόλις άνοιξε στο Explorer.\n\n"
            "Αν η επέκταση είναι ήδη εγκατεστημένη, πάτα απλώς το ↻ για να ενημερωθεί."
        ),
        "need_url": "Βάλε πρώτα ένα link βίντεο.",
        "bad_url": "Το link πρέπει να ξεκινά με http:// ή https://",
        "need_tv": "Διάλεξε τηλεόραση από τη λίστα ή γράψε IP χειροκίνητα.",
        "internal_error": "Εσωτερικό σφάλμα: {error}",
        "unexpected_error": "Απρόσμενο σφάλμα: {error}",
        "something_wrong": "Κάτι πήγε στραβά — δες τις Λεπτομέρειες.",
        "adb_missing_log": "Δεν βρέθηκε το adb (λείπει ο φάκελος platform-tools;).",
        "adb_missing_status": "Δεν βρέθηκε το adb.",
        "adb_not_found": "Δεν βρέθηκε το 'adb'.",
        "adb_timeout": "Η εντολή 'adb {cmd}' δεν απάντησε σε {seconds:g} δευτερόλεπτα.",
        "connecting": "Σύνδεση με {address}...",
        "not_responding_searching": "Δεν απαντά το {address} — ψάχνω αν άλλαξε IP η TV...",
        "unreachable_hint": (
            "Έλεγξε ότι η TV είναι αναμμένη (όχι σε αναμονή), πάτα 'Ανανέωση' μήπως άλλαξε IP, "
            "και ότι το Network/Wireless debugging είναι ενεργό. Αν δεν φτιάξει, βγάλε την TV "
            "από την πρίζα για 10 δευτερόλεπτα."
        ),
        "tv_unreachable_log": "Η τηλεόραση δεν απαντά. {hint}",
        "tv_unreachable_status": "Η τηλεόραση δεν απαντά στο δίκτυο.",
        "found_new_address": "Βρέθηκε η TV στη νέα διεύθυνση {address}",
        "auth_status": "Χρειάζεται αποδοχή στην τηλεόραση — κοίτα την οθόνη της TV!",
        "auth_hint": (
            "Η τηλεόραση χρειάζεται μία αποδοχή: κοίτα την οθόνη της TV και πάτα "
            "'OK/Αποδοχή' στο μήνυμα 'Allow USB debugging'. Περιμένω λίγο μήπως το αποδεχτείς..."
        ),
        "connect_failed_status": "Αποτυχία σύνδεσης με την TV (έλεγξε IP / Network debugging).",
        "tv_not_ready_log": "Η TV δεν είναι έτοιμη (κατάσταση: {state}). {hint}",
        "tv_not_ready_status": "Η τηλεόραση δεν απαντά μέσω ADB.",
        "play_to": "→ Play στο {address}",
        "vlc_missing": "Το VLC δεν είναι εγκατεστημένο στην τηλεόραση.",
        "vlc_check_failed": "Δεν μπόρεσα να ελέγξω αν υπάρχει VLC — δοκιμάζω εκκίνηση ούτως ή άλλως.",
        "starting_vlc": "Εκκίνηση VLC...",
        "playing": "✓ Παίζει στο VLC της τηλεόρασης.",
        "play_failed": "Αποτυχία εκκίνησης VLC στην τηλεόραση — δες τις Λεπτομέρειες.",
        "stopped": "⏹ Το VLC σταμάτησε.",
        "stop_failed": "Αποτυχία διακοπής VLC.",
        "checking_abi": "Έλεγχος αρχιτεκτονικής τηλεόρασης...",
        "abi_unknown": "Δεν αναγνωρίστηκε η αρχιτεκτονική της τηλεόρασης — εγκατάστησε το VLC χειροκίνητα.",
        "abi": "Αρχιτεκτονική τηλεόρασης: {abi}",
        "finding_vlc": "Εύρεση τελευταίας έκδοσης VLC...",
        "downloading_vlc": "Λήψη VLC... {percent}%",
        "installing_vlc": "Εγκατάσταση VLC στην τηλεόραση (μπορεί να πάρει 1-2 λεπτά)...",
        "install_failed": "Αποτυχία εγκατάστασης VLC.",
        "vlc_installed": "Το VLC εγκαταστάθηκε επιτυχώς.",
        "install_error": "Σφάλμα εγκατάστασης VLC: {error}",
        "apk_not_found": "Δεν βρέθηκε APK για αρχιτεκτονική '{abi}' στο {url}",
        "apk_download_failed": "Αποτυχία λήψης APK μετά από {attempts} προσπάθειες: {error}",
        "apk_checksum": "Το SHA256 checksum του APK δεν ταιριάζει — πιθανό corrupted download.",
    },
    "en": {
        "window_title": "{app} - VLC on Android TV",
        "menu_help": "Help",
        "menu_about": "About...",
        "about_title": "About {app}",
        "about_version": "Version {version}",
        "about_author": "Author: Dionysis Prokos",
        "about_desc": "Play video links on your Android TV's VLC via ADB.",
        "close": "Close",
        "url_label": "Video link (Enter to play):",
        "paste_btn": "📋 Paste",
        "tvs_label": "TVs on the network:",
        "refresh_btn": "🔄 Refresh",
        "address_label": "TV IP address (filled automatically, or type it in):",
        "play_btn": "▶ Play on VLC",
        "stop_btn": "⏹ Stop",
        "ext_label": "Browser extension (finds video links automatically):",
        "install_chrome": "🧩 Install in Chrome",
        "install_edge": "🧩 Install in Edge",
        "details_label": "Details:",
        "clear_btn": "Clear",
        "cm_cut": "Cut",
        "cm_copy": "Copy",
        "cm_paste": "Paste",
        "cm_select_all": "Select all",
        "clipboard_empty": "The clipboard is empty.",
        "searching_tvs": "Searching for TVs on the network...",
        "no_tv_found": "No TV found. You can type the IP address manually.",
        "found_tvs": "Found {n} TV(s). Enter a link and press Play.",
        "ready": "Ready.",
        "server_port_busy": "Could not start the extension's local server (port {port} in use — is {app} already open?): {error}",
        "server_ready": "Ready for the browser extension (port {port}).",
        "received_link": "Received link from browser extension: {url}",
        "received_link_pick_tv": "Received link from browser — pick a TV and press Play.",
        "ext_folder_missing": "Extension folder not found:\n{path}",
        "browser_missing": "{browser} is not installed.",
        "explorer_failed": "Could not open Explorer: {error}",
        "browser_failed": "Could not open the browser: {error}",
        "ext_install_title": "Install extension",
        "ext_install_body": (
            "The extension folder and the browser's extensions page are now open.\n\n"
            "1) Turn on 'Developer mode' (top right).\n"
            "2) Click 'Load unpacked'.\n"
            "3) Select the 'extension' folder that just opened in Explorer.\n\n"
            "If the extension is already installed, just click ↻ to update it."
        ),
        "need_url": "Enter a video link first.",
        "bad_url": "The link must start with http:// or https://",
        "need_tv": "Pick a TV from the list or type its IP address.",
        "internal_error": "Internal error: {error}",
        "unexpected_error": "Unexpected error: {error}",
        "something_wrong": "Something went wrong — see Details.",
        "adb_missing_log": "adb not found (is the platform-tools folder missing?).",
        "adb_missing_status": "adb not found.",
        "adb_not_found": "'adb' not found.",
        "adb_timeout": "The 'adb {cmd}' command did not respond within {seconds:g} seconds.",
        "connecting": "Connecting to {address}...",
        "not_responding_searching": "{address} is not responding — checking whether the TV's IP changed...",
        "unreachable_hint": (
            "Make sure the TV is on (not in standby), press 'Refresh' in case its IP changed, "
            "and that Network/Wireless debugging is enabled. If that doesn't help, unplug the TV "
            "for 10 seconds."
        ),
        "tv_unreachable_log": "The TV is not responding. {hint}",
        "tv_unreachable_status": "The TV is not responding on the network.",
        "found_new_address": "Found the TV at its new address {address}",
        "auth_status": "Approval needed on the TV — look at the TV screen!",
        "auth_hint": (
            "The TV needs a one-time approval: look at the TV screen and press "
            "'OK/Allow' on the 'Allow USB debugging' prompt. Waiting for you to accept..."
        ),
        "connect_failed_status": "Could not connect to the TV (check IP / Network debugging).",
        "tv_not_ready_log": "The TV is not ready (state: {state}). {hint}",
        "tv_not_ready_status": "The TV is not responding over ADB.",
        "play_to": "→ Play on {address}",
        "vlc_missing": "VLC is not installed on the TV.",
        "vlc_check_failed": "Could not check whether VLC is installed — trying to start it anyway.",
        "starting_vlc": "Starting VLC...",
        "playing": "✓ Playing on the TV's VLC.",
        "play_failed": "Could not start VLC on the TV — see Details.",
        "stopped": "⏹ VLC stopped.",
        "stop_failed": "Could not stop VLC.",
        "checking_abi": "Checking the TV's architecture...",
        "abi_unknown": "Unknown TV architecture — install VLC manually.",
        "abi": "TV architecture: {abi}",
        "finding_vlc": "Finding the latest VLC version...",
        "downloading_vlc": "Downloading VLC... {percent}%",
        "installing_vlc": "Installing VLC on the TV (this can take 1-2 minutes)...",
        "install_failed": "VLC installation failed.",
        "vlc_installed": "VLC installed successfully.",
        "install_error": "VLC installation error: {error}",
        "apk_not_found": "No APK found for architecture '{abi}' at {url}",
        "apk_download_failed": "APK download failed after {attempts} attempts: {error}",
        "apk_checksum": "The APK's SHA256 checksum does not match — the download may be corrupted.",
    },
}

_language = "en"


def system_language() -> str:
    try:
        # Το κάτω μέρος του LANGID είναι η βασική γλώσσα· 0x08 = ελληνικά.
        if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x08:
            return "el"
    except Exception:
        pass
    return "en"


def set_language(language: str):
    global _language
    _language = language if language in STRINGS else "en"


def get_language() -> str:
    return _language


def t(key: str, **kwargs) -> str:
    text = STRINGS[_language].get(key) or STRINGS["en"][key]
    return text.format(**kwargs) if kwargs else text
