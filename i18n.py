"""Κείμενα του TVmedia σε ελληνικά και αγγλικά."""

import ctypes

LANGUAGES = {"el": "Ελληνικά", "en": "English"}

STRINGS = {
    "el": {
        "window_title": "{app} - Βίντεο στην Android TV",
        "menu_help": "Βοήθεια",
        "menu_about": "Σχετικά...",
        "about_title": "Σχετικά με το {app}",
        "about_version": "Έκδοση {version}",
        "about_author": "Δημιουργός: Διονύσης Προκός",
        "about_desc": "Αναπαραγωγή βίντεο στην Android TV μέσω ADB, με τον TVmedia Player ή το VLC.",
        "close": "Κλείσιμο",
        "url_label": "Link βίντεο (Enter για Play):",
        "paste_btn": "📋 Επικόλληση",
        "tvs_label": "Τηλεοράσεις στο δίκτυο:",
        "refresh_btn": "🔄 Ανανέωση",
        "address_label": "IP τηλεόρασης (γεμίζει αυτόματα, ή γράψε χειροκίνητα):",
        "play_btn": "▶ Play στην TV",
        "stop_btn": "■ Stop",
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
        "playing": "✓ Παίζει στην τηλεόραση.",
        "play_failed": "Αποτυχία εκκίνησης του player στην τηλεόραση — δες τις Λεπτομέρειες.",
        "stopped": "⏹ Η αναπαραγωγή σταμάτησε.",
        "stop_failed": "Αποτυχία διακοπής αναπαραγωγής.",
        "checking_abi": "Έλεγχος αρχιτεκτονικής τηλεόρασης...",
        "abi_unknown": "Δεν αναγνωρίστηκε η αρχιτεκτονική της τηλεόρασης — εγκατάστησε το VLC χειροκίνητα.",
        "abi": "Αρχιτεκτονική τηλεόρασης: {abi}",
        "finding_vlc": "Εύρεση τελευταίας έκδοσης VLC...",
        "downloading_vlc": "Λήψη VLC... {percent}%",
        "installing_vlc": "Εγκατάσταση VLC στην τηλεόραση (μπορεί να πάρει 1-2 λεπτά)...",
        "install_failed": "Η εγκατάσταση απέτυχε — δες τις Λεπτομέρειες.",
        "vlc_installed": "Το VLC εγκαταστάθηκε επιτυχώς.",
        "install_error": "Σφάλμα εγκατάστασης VLC: {error}",
        "apk_not_found": "Δεν βρέθηκε APK για αρχιτεκτονική '{abi}' στο {url}",
        "apk_download_failed": "Αποτυχία λήψης APK μετά από {attempts} προσπάθειες: {error}",
        "apk_checksum": "Το SHA256 checksum του APK δεν ταιριάζει — πιθανό corrupted download.",
        "menu_settings": "Ρυθμίσεις",
        "tv_no_adb": "Χωρίς ADB ⓘ",
        "adb_needed_title": "Πιο σταθερά με ADB",
        "adb_why_body": (
            "Αυτή η TV δουλεύει χωρίς ADB: παίζει βίντεο, αρχεία και μετάδοση καρτέλας μέσω του TVmedia Player.\n\n"
            "Με ενεργό ADB (Debugging) δουλεύουν πιο σταθερά:\n"
            "• το ξύπνημα της TV όταν είναι σε αδράνεια\n"
            "• οι αυτόματες ενημερώσεις του TVmedia Player\n"
            "• το άνοιγμα του player όταν είναι κλειστός\n"
            "• το VLC, αν το προτιμάς\n\n"
            "Ενεργοποίηση: Ρυθμίσεις → Προτιμήσεις συσκευής → Σχετικά → πάτα 7 φορές το «Build». "
            "Μετά: Επιλογές για προγραμματιστές → «Εντοπισμός σφαλμάτων USB» / «ADB μέσω δικτύου». "
            "Στο πρώτο Play στην TV επίλεξε «Να επιτρέπεται πάντα»."
        ),
        "overlay_granted": "Δόθηκε στον TVmedia Player η άδεια να ανοίγει μόνος του (μέσω ADB).",
        "overlay_missing_log": "Ο TVmedia Player της TV δεν έχει την άδεια να ανοίγει μόνος του και το ADB δεν είναι ενεργό.",
        "overlay_missing_body": (
            "Ο TVmedia Player της TV δεν έχει την άδεια να ανοίγει μόνος του, οπότε το βίντεο θα ξεκινήσει μόνο "
            "αν ο player είναι ήδη ανοιχτός στην οθόνη.\n\n"
            "Διόρθωση (μία φορά):\n"
            "• Άνοιξε τον TVmedia Player στην TV και πάτα «Άνοιγμα ρυθμίσεων» στο μήνυμα που βγάζει, ή\n"
            "• ενεργοποίησε το ADB στην TV: τότε το πρόγραμμα δίνει την άδεια αυτόματα."
        ),
        "tv_search_btn": "↻ Αναζήτηση TV",
        "request_failed": "Η επέκταση ζήτησε {path} και πήρε σφάλμα {status} ({error}).",
        "request_rejected": "Απορρίφθηκε αίτημα από {origin} ({path}).",
        "source_title": "Link βίντεο ή αρχείο",
        "drop_hint": "Μπορείς και να σύρεις ένα αρχείο ή link μέσα στο παράθυρο. Enter = Play.",
        "tvs_title": "Οι τηλεοράσεις σου",
        "manual_address": "Άλλη TV (IP):",
        "tvs_empty": "Δεν βρέθηκε τηλεόραση ακόμα. Άνοιξε την TV και πάτα «Αναζήτηση TV», ή γράψε την IP της δεξιά.",
        "play_to_named": "▶ Play στην «{name}»",
        "details_show": "Λεπτομέρειες ▾",
        "details_hide": "Λεπτομέρειες ▴",
        "ext_short_chrome": "Επέκταση Chrome",
        "ext_short_edge": "Επέκταση Edge",
        "tv_state_playing": "Παίζει",
        "tv_state_paused": "Σε παύση",
        "tv_state_buffering": "Φορτώνει",
        "tv_state_ended": "Τελείωσε",
        "tv_state_idle": "Ανοιχτή, δεν παίζει κάτι",
        "tv_state_no_player": "Ανοιχτή, χωρίς TVmedia Player",
        "tv_state_offline": "Κλειστή ή εκτός δικτύου",
        "tv_state_checking": "Έλεγχος...",
        "tv_casting": "Μετάδοση καρτέλας",
        "tv_live": "Live",
        "tv_install": "Εγκατάσταση player",
        "tv_screen_idle": "Δεν παίζει τίποτα",
        "tv_screen_no_player": "Δεν φαίνεται τι παίζει\n(χωρίς TVmedia Player)",
        "tv_screen_off": "Κλειστή",
        "menu_tv": "TV",
        "menu_install_player": "Εγκατάσταση TVmedia Player στην TV...",
        "install_player_to": "Εγκατάσταση του TVmedia Player στο {address}",
        "player_install_done": "✓ Ο TVmedia Player είναι έτοιμος στην TV",
        "source_label": "Link ή αρχείο βίντεο (Enter για Play — ή ρίξε εδώ αρχείο/link):",
        "browse_btn": "📂 Αρχείο...",
        "browse_title": "Διάλεξε αρχείο βίντεο",
        "video_files": "Αρχεία βίντεο",
        "all_files": "Όλα τα αρχεία",
        "bad_source": "Βάλε ένα link (http:// ή https://) ή ένα υπάρχον αρχείο βίντεο.",
        "received_file": "Αρχείο για αναπαραγωγή: {path}",
        "file_not_found": "Δεν βρέθηκε το αρχείο: {path}",
        "serving_file": "Το αρχείο σερβίρεται στην TV από: {url}",
        "subtitles_found": "Υπότιτλοι: {names}",
        "subsync_running": "Συγχρονισμός υποτίτλων με τον ήχο της ταινίας...",
        "subsync_done": "Οι υπότιτλοι συγχρονίστηκαν με τον ήχο: {shift}{speed}.",
        "subsync_speed": ", ταχύτητα {percent} (άλλα fps)",
        "subsync_already": "Οι υπότιτλοι ήταν ήδη συγχρονισμένοι με τον ήχο.",
        "subsync_unsure": "Ο αυτόματος συγχρονισμός δεν ήταν σίγουρος· οι υπότιτλοι στάλθηκαν όπως είναι (στην TV: Μενού για χειροκίνητο συγχρονισμό).",
        "subsync_no_ffmpeg": "Για αυτόματο συγχρονισμό υποτίτλων χρειάζεται το ffmpeg (winget install ffmpeg). Στάλθηκαν όπως είναι.",
        "subsync_failed": "Ο αυτόματος συγχρονισμός απέτυχε: {error}",
        "settings_subsync": "Αυτόματος συγχρονισμός υποτίτλων με τον ήχο (τοπικά αρχεία)",
        "received_subtitle": "Υπότιτλοι για το βίντεο που παίζει: {path}",
        "subtitle_sent": "Οι υπότιτλοι «{label}» μπήκαν στο βίντεο της «{tv}».",
        "subtitle_no_video": "Δεν παίζει βίντεο σε καμία TV. Ξεκίνα πρώτα το βίντεο και μετά στείλε τους υπότιτλους.",
        "subtitle_old_player": "Ο TVmedia Player της TV είναι παλιός. Στείλε ένα βίντεο μέσω ADB για να ενημερωθεί.",
        "subtitle_failed": "Οι υπότιτλοι δεν στάλθηκαν: {error}",
        "proxying_stream": "Ο server του βίντεο θέλει τα headers της σελίδας — το βίντεο περνάει μέσα από τον υπολογιστή (κράτα το TVmedia ανοιχτό).",
        "starting_player": "Άνοιγμα στον TVmedia Player...",
        "installing_player": "Εγκατάσταση του TVmedia Player στην TV...",
        "updating_player": "Ενημέρωση του TVmedia Player στην TV...",
        "player_installed": "Ο TVmedia Player εγκαταστάθηκε στην TV.",
        "player_check_failed": "Δεν μπόρεσα να ελέγξω αν ο TVmedia Player είναι εγκατεστημένος — δοκιμάζω κανονικά.",
        "player_apk_missing": "Λείπει το αρχείο εγκατάστασης του TVmedia Player. Εγκατέστησε ξανά το TVmedia ή διάλεξε VLC στις Ρυθμίσεις.",
        "tv_no_space": "Η TV δεν έχει αρκετό ελεύθερο χώρο. Σβήσε εφαρμογές που δεν χρησιμοποιείς ή άδειασε την cache (Ρυθμίσεις TV → Εφαρμογές).",
        "settings_player": "Player στην TV:",
        "settings_player_tvmedia": "TVmedia Player (ελαφρύς, με ιστορικό — προτείνεται)",
        "settings_player_vlc": "VLC",
        "checking_player": "Έλεγχος player στην TV...",
        "wol_sending": "Η TV δεν απαντά — στέλνω σήμα αφύπνισης (Wake-on-LAN) στο {mac}...",
        "wol_status": "Ξυπνάω την τηλεόραση...",
        "wol_woke": "Η TV ξύπνησε.",
        "adb_off_log": "Η TV {host} είναι ανοιχτή, αλλά δεν έχει τον TVmedia Player και το ADB (Debugging) δεν είναι ενεργό.",
        "adb_off_status": "Το ADB δεν είναι ενεργό στην TV",
        "adb_off_title": "Το ADB δεν είναι ενεργό",
        "adb_off_body": (
            "Η TV ({host}) δεν έχει τον TVmedia Player και το ADB (Debugging) δεν είναι ενεργό, "
            "οπότε το πρόγραμμα δεν μπορεί να τον εγκαταστήσει.\n\n"
            "Κάνε ένα από τα δύο:\n\n"
            "1. Ενεργοποίησε το ADB στην TV: Ρυθμίσεις → Προτιμήσεις συσκευής → Σχετικά → πάτα 7 φορές "
            "το «Build». Μετά: Επιλογές για προγραμματιστές → «Εντοπισμός σφαλμάτων USB» / «ADB μέσω δικτύου». "
            "Πάτα ξανά Play και στην TV επίλεξε «Να επιτρέπεται πάντα».\n\n"
            "2. Ή βάλε το TVmedia Player στην TV με USB stick (αρχείο TVmediaPlayer.apk), "
            "άνοιξέ το μία φορά και επίτρεψε την «Εμφάνιση πάνω από άλλες εφαρμογές»."
        ),
        "direct_sending": "Αποστολή απευθείας στον TVmedia Player της TV ({host}), χωρίς ADB",
        "direct_found_new": "Ο TVmedia Player βρέθηκε στη νέα διεύθυνση {host}",
        "direct_failed": "Ο TVmedia Player της TV δεν δέχτηκε το βίντεο: {error}",
        "direct_hint": "Χωρίς ADB: άνοιξε μία φορά τον TVmedia Player στην TV και επίτρεψέ του την «Εμφάνιση πάνω από άλλες εφαρμογές».",
        "direct_tv_label": "TVmedia Player",
        "wol_no_response": "Η TV δεν ξύπνησε με Wake-on-LAN. Στις ρυθμίσεις δικτύου της TV ενεργοποίησε το «Wake on LAN» / «Wake on WLAN» (ή «Γρήγορη εκκίνηση» / «Networked standby»).",
        "mirror_default_title": "Μετάδοση καρτέλας",
        "mirror_received": "Μετάδοση καρτέλας από τον browser: {title}",
        "mirror_serving": "Η καρτέλα μεταδίδεται στην TV από: {url}",
        "mirror_playing": "📺 Η καρτέλα μεταδίδεται στην τηλεόραση.",
        "web_page_status": "Αυτό το link είναι ιστοσελίδα, όχι βίντεο.",
        "web_page_not_video": "Το link ανοίγει ιστοσελίδα (π.χ. τη σελίδα ενός player) και όχι το ίδιο το βίντεο, οπότε η TV δεν μπορεί να το παίξει. Άνοιξε τη σελίδα στον browser, ξεκίνα το βίντεο και στείλ' το με την επέκταση TVmedia.",
        "player_missing": "Το {player} δεν είναι εγκατεστημένο στην TV.",
        "player_missing_status": "Διάλεξε player για την TV...",
        "player_cancelled": "Ακυρώθηκε — δεν εγκαταστάθηκε player.",
        "player_selected": "Player: {player} (αλλάζει από τις Ρυθμίσεις).",
        "player_name_tvmedia": "TVmedia Player",
        "player_name_vlc": "VLC",
        "player_dialog_title": "Player στην TV",
        "player_dialog_text": "Το {player} δεν είναι εγκατεστημένο στην τηλεόραση. Με ποιο να παίζουν τα βίντεο;",
        "player_install": "Εγκατάσταση {player}",
        "player_use_existing": "Χρήση του {player} (υπάρχει ήδη στην TV)",
        "player_desc_tvmedia": "Ελαφρύ (~1 MB), με ιστορικό και συνέχεια από εκεί που σταμάτησες. Η TV δεν μπαίνει σε αδράνεια όσο παίζει. Προτείνεται.",
        "player_desc_vlc": "Παίζει σχεδόν κάθε μορφή αρχείου, αλλά πιάνει ~100 MB και κατεβαίνει από το internet.",
        "player_dialog_note": "Η επιλογή σου αποθηκεύεται· μπορείς να την αλλάξεις από Ρυθμίσεις → Player στην TV.",
        "firewall_hint": "Αν η TV δεν ανοίγει το αρχείο, επέτρεψε στο TVmedia πρόσβαση στο 'Ιδιωτικό δίκτυο' στο Windows Firewall.",
        "busy_skip": "Το TVmedia στέλνει ήδη ένα βίντεο — δοκίμασε ξανά σε λίγο.",
        "tray_open": "Άνοιγμα TVmedia",
        "tray_stop": "⏹ Stop στην TV",
        "tray_settings": "Ρυθμίσεις...",
        "tray_exit": "Έξοδος",
        "tray_notice": "Το TVmedia συνεχίζει να τρέχει στο tray (κάτω δεξιά). Δεξί κλικ στο εικονίδιο για έξοδο.",
        "notify_playing": "Παίζει στην TV: {name}",
        "notify_failed": "Αποτυχία αναπαραγωγής — άνοιξε το TVmedia για λεπτομέρειες.",
        "context_menu_label": "Play στην TV (TVmedia)",
        "context_menu_subtitle_label": "Υπότιτλοι στην TV (TVmedia)",
        "settings_title": "Ρυθμίσεις",
        "settings_target": "Όταν στέλνεις από δεξί κλικ, επέκταση browser ή συντόμευση:",
        "settings_ask": "Ρώτα κάθε φορά σε ποια τηλεόραση",
        "settings_default": "Πάντα σε αυτή την τηλεόραση:",
        "settings_no_tvs": "(δεν βρέθηκαν τηλεοράσεις — πάτα Ανανέωση στο κύριο παράθυρο)",
        "settings_start_windows": "Εκκίνηση με τα Windows (στο tray)",
        "settings_close_tray": "Το X κρύβει το παράθυρο στο tray αντί να κλείνει το πρόγραμμα",
        "settings_context_menu": "\"Play στην TV\" στο δεξί κλικ των αρχείων βίντεο και υποτίτλων",
        "settings_saved": "Οι ρυθμίσεις αποθηκεύτηκαν.",
        "settings_error": "Δεν αποθηκεύτηκε η ρύθμιση των Windows: {error}",
        "save": "Αποθήκευση",
        "cancel": "Άκυρο",
        "picker_title": "Σε ποια τηλεόραση;",
        "picker_label": "Διάλεξε τηλεόραση για:\n{name}",
        "picker_remember": "Να χρησιμοποιείται πάντα αυτή (αλλάζει από τις Ρυθμίσεις)",
        "picker_play": "▶ Play",
    },
    "en": {
        "window_title": "{app} - Video on Android TV",
        "menu_help": "Help",
        "menu_about": "About...",
        "about_title": "About {app}",
        "about_version": "Version {version}",
        "about_author": "Author: Dionysis Prokos",
        "about_desc": "Play videos on your Android TV via ADB, with TVmedia Player or VLC.",
        "close": "Close",
        "url_label": "Video link (Enter to play):",
        "paste_btn": "📋 Paste",
        "tvs_label": "TVs on the network:",
        "refresh_btn": "🔄 Refresh",
        "address_label": "TV IP address (filled automatically, or type it in):",
        "play_btn": "▶ Play on TV",
        "stop_btn": "■ Stop",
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
        "playing": "✓ Playing on the TV.",
        "play_failed": "Could not start the player on the TV — see Details.",
        "stopped": "⏹ Playback stopped.",
        "stop_failed": "Could not stop playback.",
        "checking_abi": "Checking the TV's architecture...",
        "abi_unknown": "Unknown TV architecture — install VLC manually.",
        "abi": "TV architecture: {abi}",
        "finding_vlc": "Finding the latest VLC version...",
        "downloading_vlc": "Downloading VLC... {percent}%",
        "installing_vlc": "Installing VLC on the TV (this can take 1-2 minutes)...",
        "install_failed": "Installation failed — see Details.",
        "vlc_installed": "VLC installed successfully.",
        "install_error": "VLC installation error: {error}",
        "apk_not_found": "No APK found for architecture '{abi}' at {url}",
        "apk_download_failed": "APK download failed after {attempts} attempts: {error}",
        "apk_checksum": "The APK's SHA256 checksum does not match — the download may be corrupted.",
        "menu_settings": "Settings",
        "tv_no_adb": "No ADB ⓘ",
        "adb_needed_title": "More reliable with ADB",
        "adb_why_body": (
            "This TV works without ADB: it plays videos, files and tab casting through TVmedia Player.\n\n"
            "With ADB (debugging) turned on, these work more reliably:\n"
            "• waking the TV from standby\n"
            "• automatic TVmedia Player updates\n"
            "• opening the player when it's closed\n"
            "• VLC, if you prefer it\n\n"
            "To turn it on: Settings → Device Preferences → About → press \"Build\" 7 times. "
            "Then: Developer options → \"USB debugging\" / \"Network debugging (ADB)\". "
            "On the first Play, choose \"Always allow\" on the TV."
        ),
        "overlay_granted": "Gave TVmedia Player permission to open by itself (over ADB).",
        "overlay_missing_log": "The TV's TVmedia Player isn't allowed to open by itself and ADB is off.",
        "overlay_missing_body": (
            "The TV's TVmedia Player isn't allowed to open by itself, so the video starts only if the player "
            "is already on screen.\n\n"
            "To fix it (once):\n"
            "• Open TVmedia Player on the TV and press \"Open settings\" in the message it shows, or\n"
            "• turn on ADB on the TV: the app then grants the permission automatically."
        ),
        "tv_search_btn": "↻ Find TVs",
        "request_failed": "The extension asked for {path} and got error {status} ({error}).",
        "request_rejected": "Rejected a request from {origin} ({path}).",
        "source_title": "Video link or file",
        "drop_hint": "You can also drag a file or link into the window. Enter = Play.",
        "tvs_title": "Your TVs",
        "manual_address": "Other TV (IP):",
        "tvs_empty": "No TV found yet. Turn on the TV and press \"Find TVs\", or type its IP on the right.",
        "play_to_named": "▶ Play on \"{name}\"",
        "details_show": "Details ▾",
        "details_hide": "Details ▴",
        "ext_short_chrome": "Chrome extension",
        "ext_short_edge": "Edge extension",
        "tv_state_playing": "Playing",
        "tv_state_paused": "Paused",
        "tv_state_buffering": "Loading",
        "tv_state_ended": "Finished",
        "tv_state_idle": "On, nothing playing",
        "tv_state_no_player": "On, no TVmedia Player",
        "tv_state_offline": "Off or not on the network",
        "tv_state_checking": "Checking...",
        "tv_casting": "Casting a tab",
        "tv_live": "Live",
        "tv_install": "Install player",
        "tv_screen_idle": "Nothing playing",
        "tv_screen_no_player": "Can't see what's playing\n(no TVmedia Player)",
        "tv_screen_off": "Off",
        "menu_tv": "TV",
        "menu_install_player": "Install TVmedia Player on the TV...",
        "install_player_to": "Installing TVmedia Player on {address}",
        "player_install_done": "✓ TVmedia Player is ready on the TV",
        "source_label": "Video link or file (Enter to play — or drop a file/link here):",
        "browse_btn": "📂 File...",
        "browse_title": "Choose a video file",
        "video_files": "Video files",
        "all_files": "All files",
        "bad_source": "Enter a link (http:// or https://) or an existing video file.",
        "received_file": "File to play: {path}",
        "file_not_found": "File not found: {path}",
        "serving_file": "Serving the file to the TV from: {url}",
        "subtitles_found": "Subtitles: {names}",
        "subsync_running": "Syncing the subtitles with the movie's audio...",
        "subsync_done": "Subtitles synced with the audio: {shift}{speed}.",
        "subsync_speed": ", speed {percent} (different fps)",
        "subsync_already": "The subtitles were already in sync with the audio.",
        "subsync_unsure": "Automatic sync wasn't confident, so the subtitles were sent as they are (on the TV: Menu for manual sync).",
        "subsync_no_ffmpeg": "Automatic subtitle sync needs ffmpeg (winget install ffmpeg). Sent as they are.",
        "subsync_failed": "Automatic sync failed: {error}",
        "settings_subsync": "Sync subtitles with the audio automatically (local files)",
        "received_subtitle": "Subtitles for the video that's playing: {path}",
        "subtitle_sent": "Subtitles \"{label}\" added to the video on \"{tv}\".",
        "subtitle_no_video": "No video is playing on any TV. Start the video first, then send the subtitles.",
        "subtitle_old_player": "The TV's TVmedia Player is out of date. Send a video over ADB to update it.",
        "subtitle_failed": "Couldn't send the subtitles: {error}",
        "proxying_stream": "The video server requires the page's headers — streaming through this computer (keep TVmedia open).",
        "starting_player": "Opening in TVmedia Player...",
        "installing_player": "Installing TVmedia Player on the TV...",
        "updating_player": "Updating TVmedia Player on the TV...",
        "player_installed": "TVmedia Player was installed on the TV.",
        "player_check_failed": "Couldn't check whether TVmedia Player is installed — trying anyway.",
        "player_apk_missing": "The TVmedia Player installer file is missing. Reinstall TVmedia or choose VLC in Settings.",
        "tv_no_space": "The TV doesn't have enough free space. Remove apps you don't use or clear their cache (TV Settings → Apps).",
        "settings_player": "Player on the TV:",
        "settings_player_tvmedia": "TVmedia Player (lightweight, with history — recommended)",
        "settings_player_vlc": "VLC",
        "checking_player": "Checking the player on the TV...",
        "wol_sending": "The TV isn't responding — sending a wake-up signal (Wake-on-LAN) to {mac}...",
        "wol_status": "Waking up the TV...",
        "wol_woke": "The TV woke up.",
        "adb_off_log": "The TV {host} is on, but it doesn't have TVmedia Player and ADB (debugging) is off.",
        "adb_off_status": "ADB is not enabled on the TV",
        "adb_off_title": "ADB is not enabled",
        "adb_off_body": (
            "The TV ({host}) doesn't have TVmedia Player and ADB (debugging) is off, "
            "so the app can't install it.\n\n"
            "Do one of these:\n\n"
            "1. Turn on ADB on the TV: Settings → Device Preferences → About → press \"Build\" 7 times. "
            "Then: Developer options → \"USB debugging\" / \"Network debugging (ADB)\". "
            "Press Play again and choose \"Always allow\" on the TV.\n\n"
            "2. Or put TVmedia Player on the TV with a USB stick (file TVmediaPlayer.apk), "
            "open it once and allow \"Display over other apps\"."
        ),
        "direct_sending": "Sending straight to the TV's TVmedia Player ({host}), without ADB",
        "direct_found_new": "Found TVmedia Player at its new address {host}",
        "direct_failed": "The TV's TVmedia Player didn't accept the video: {error}",
        "direct_hint": "Without ADB: open TVmedia Player on the TV once and allow it to \"Display over other apps\".",
        "direct_tv_label": "TVmedia Player",
        "wol_no_response": "The TV didn't wake with Wake-on-LAN. In the TV's network settings turn on \"Wake on LAN\" / \"Wake on WLAN\" (or \"Quick start\" / \"Networked standby\").",
        "mirror_default_title": "Tab casting",
        "mirror_received": "Tab casting from the browser: {title}",
        "mirror_serving": "Casting the tab to the TV from: {url}",
        "mirror_playing": "📺 The tab is being cast to the TV.",
        "web_page_status": "This link is a web page, not a video.",
        "web_page_not_video": "The link opens a web page (for example a player's page), not the video itself, so the TV can't play it. Open the page in your browser, start the video and send it with the TVmedia extension.",
        "player_missing": "{player} is not installed on the TV.",
        "player_missing_status": "Choose a player for the TV...",
        "player_cancelled": "Cancelled — no player was installed.",
        "player_selected": "Player: {player} (change it in Settings).",
        "player_name_tvmedia": "TVmedia Player",
        "player_name_vlc": "VLC",
        "player_dialog_title": "Player on the TV",
        "player_dialog_text": "{player} is not installed on the TV. Which player should play your videos?",
        "player_install": "Install {player}",
        "player_use_existing": "Use {player} (already on the TV)",
        "player_desc_tvmedia": "Lightweight (~1 MB), with history and resume where you stopped. Keeps the TV awake while playing. Recommended.",
        "player_desc_vlc": "Plays almost any file format, but takes ~100 MB and is downloaded from the internet.",
        "player_dialog_note": "Your choice is saved; change it any time in Settings → Player on the TV.",
        "firewall_hint": "If the TV can't open the file, allow TVmedia on 'Private networks' in Windows Firewall.",
        "busy_skip": "TVmedia is already sending a video — try again in a moment.",
        "tray_open": "Open TVmedia",
        "tray_stop": "⏹ Stop on TV",
        "tray_settings": "Settings...",
        "tray_exit": "Exit",
        "tray_notice": "TVmedia keeps running in the tray (bottom right). Right-click the icon to exit.",
        "notify_playing": "Playing on TV: {name}",
        "notify_failed": "Playback failed — open TVmedia for details.",
        "context_menu_label": "Play to TV (TVmedia)",
        "context_menu_subtitle_label": "Subtitles to TV (TVmedia)",
        "settings_title": "Settings",
        "settings_target": "When sending from right-click, the browser extension or a shortcut:",
        "settings_ask": "Ask which TV every time",
        "settings_default": "Always use this TV:",
        "settings_no_tvs": "(no TVs found — press Refresh in the main window)",
        "settings_start_windows": "Start with Windows (in the tray)",
        "settings_close_tray": "The X button hides the window to the tray instead of exiting",
        "settings_context_menu": "\"Play to TV\" in the right-click menu of video and subtitle files",
        "settings_saved": "Settings saved.",
        "settings_error": "Could not save the Windows setting: {error}",
        "save": "Save",
        "cancel": "Cancel",
        "picker_title": "Which TV?",
        "picker_label": "Choose a TV for:\n{name}",
        "picker_remember": "Always use this one (change it in Settings)",
        "picker_play": "▶ Play",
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
