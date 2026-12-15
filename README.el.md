# TVmedia

[English](README.md) | **Ελληνικά**

[![Λήψη TVmedia](https://img.shields.io/badge/%CE%9B%CE%AE%CF%88%CE%B7-TVmedia%20%CE%B3%CE%B9%CE%B1%20Windows-2196f3?style=for-the-badge&logo=windows)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)

**[⬇ Λήψη της τελευταίας έκδοσης (TVmedia-Setup.exe)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)** · [Όλες οι εκδόσεις](https://github.com/DProkos/TVmedia/releases)

Στέλνει ένα link βίντεο (m3u8 / mp4) από τον υπολογιστή στο **VLC της Android TV** με ένα κλικ, μέσω ADB.

Μαζί του υπάρχει μια επέκταση για Chrome/Edge. Η επέκταση εντοπίζει αυτόματα τα βίντεο της σελίδας που βλέπεις και τα στέλνει στην τηλεόραση, χωρίς ψάξιμο στο DevTools.

Το πρόγραμμα, η επέκταση και ο installer είναι διαθέσιμα σε **ελληνικά και αγγλικά**.

## Πώς δουλεύει

1. Βρίσκει μόνο του τις Android TV στο τοπικό δίκτυο (μέσω mDNS).
2. Συνδέεται στην τηλεόραση με ADB μέσω Wi-Fi/Ethernet.
3. Αν λείπει το VLC από την τηλεόραση, το κατεβάζει από το επίσημο `get.videolan.org` και το εγκαθιστά.
4. Ανοίγει το VLC της τηλεόρασης με το link. Είναι ακριβώς σαν να το έκανες με το τηλεχειριστήριο.

Το adb είναι ενσωματωμένο στο πρόγραμμα, οπότε δεν χρειάζεται να εγκαταστήσεις τίποτα άλλο στον υπολογιστή.

## Τι χρειάζεσαι

- Windows 10/11
- Android TV / Google TV στο **ίδιο δίκτυο** με τον υπολογιστή
- **Network debugging** ενεργό στην τηλεόραση (βλ. παρακάτω)

## Εγκατάσταση

1. Κατέβασε τον **[TVmedia-Setup.exe](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)** (τελευταία έκδοση).
2. Τρέξε τον. Δεν χρειάζεται δικαιώματα διαχειριστή, γιατί εγκαθίσταται στο `%LOCALAPPDATA%\Programs\TVmedia`.
3. Στο τέλος, άφησε τσεκαρισμένο το **"Εγκατάσταση της επέκτασης στο Chrome"** και ακολούθησε τα 3 βήματα που θα εμφανιστούν.

Η απεγκατάσταση γίνεται από τις **Ρυθμίσεις → Εφαρμογές** των Windows ή από το μενού Έναρξη.

## Ρύθμιση τηλεόρασης (μία φορά)

1. **Ρυθμίσεις → Προτιμήσεις συσκευής → Σχετικά**. Πάτα 7 φορές το **Build** μέχρι να εμφανιστεί το μήνυμα "Είστε πλέον προγραμματιστής".
2. **Ρυθμίσεις → Προτιμήσεις συσκευής → Επιλογές προγραμματιστή**. Ενεργοποίησε το **USB debugging** και, αν υπάρχει, το **Network debugging** ή **Wireless debugging**.
3. Την πρώτη φορά που θα πατήσεις Play, η τηλεόραση θα δείξει το μήνυμα **"Allow USB debugging?"**. Τσέκαρε το "Always allow from this computer" και πάτα **OK**.

## Χρήση

1. Άνοιξε το **TVmedia**. Η τηλεόραση εμφανίζεται μόνη της στη λίστα.
2. Βάλε το link του βίντεο: γράψ' το, πάτα **📋 Επικόλληση** ή στείλ' το από την επέκταση.
3. Πάτα **▶ Play στο VLC** ή Enter. Με το **⏹ Stop** σταματάει το VLC στην τηλεόραση.

Το πρόγραμμα θυμάται την τελευταία τηλεόραση. Αν αλλάξει η IP της (π.χ. μετά από restart), τη βρίσκει μόνο του.

**Γλώσσα:** η πρώτη επιλογή ακολουθεί τη γλώσσα των Windows. Αλλάζει από το μενού **Language / Γλώσσα**, αμέσως και χωρίς επανεκκίνηση. Η επέκταση ακολουθεί τη γλώσσα του browser.

### Επέκταση browser

1. Στο πρόγραμμα πάτα **🧩 Εγκατάσταση στο Chrome** (ή Edge).
2. Στη σελίδα επεκτάσεων ενεργοποίησε το **Developer mode**, πάτα **Load unpacked** και διάλεξε τον φάκελο `extension`.
3. Βάλε να παίξει ένα βίντεο στη σελίδα και πάτα το εικονίδιο του TVmedia. Το νούμερο πάνω στο εικονίδιο δείχνει πόσα βίντεο βρέθηκαν.
4. **▶ Play στην TV** για να παίξει, **📋 Αντιγραφή** για να πάρεις το link.

Το TVmedia πρέπει να είναι ανοιχτό για να δουλέψει η επέκταση. Η επέκταση επικοινωνεί μόνο με το `127.0.0.1:8765` και το πρόγραμμα δέχεται αιτήματα μόνο από την επέκταση, όχι από ιστοσελίδες.

## Αντιμετώπιση προβλημάτων

| Πρόβλημα | Λύση |
|---|---|
| "Η τηλεόραση δεν απαντά στο δίκτυο" | Η τηλεόραση είναι σε αναμονή ή άλλαξε IP. Άναψέ την και πάτα **🔄 Ανανέωση**. |
| Κάνει ping αλλά δεν συνδέεται | Η υπηρεσία ADB της τηλεόρασης έχει κολλήσει. Κλείσε και ξανάνοιξε το USB/Network debugging, ή βγάλε την τηλεόραση από την πρίζα για 10 δευτερόλεπτα. |
| "Χρειάζεται αποδοχή στην τηλεόραση" | Κοίτα την οθόνη της τηλεόρασης και πάτα **OK** στο "Allow USB debugging". |
| Η επέκταση δεν δείχνει βίντεο | Πάτα Play στο βίντεο της σελίδας και ξανάνοιξε την επέκταση. Αν βγάζει κίτρινη προειδοποίηση, πάτα ↻ στο TVmedia στη σελίδα επεκτάσεων. |
| "Δεν βρέθηκε το TVmedia" (στην επέκταση) | Άνοιξε το TVmedia. |
| Το VLC ανοίγει αλλά δεν παίζει | Μερικά links λήγουν ή δουλεύουν μόνο μέσα στη σελίδα (headers/cookies). Δοκίμασε άλλο link από τη λίστα, συνήθως το `.m3u8`. |

Όλα τα βήματα και τα μηνύματα σφάλματος φαίνονται στο πλαίσιο **Λεπτομέρειες** του προγράμματος.

## Για developers

### Δομή

```
app.py              Το πρόγραμμα (Tkinter)
i18n.py             Κείμενα του προγράμματος (ελληνικά / αγγλικά)
extension/          Επέκταση Chrome/Edge (Manifest V3, κείμενα στο _locales/)
platform-tools/     Ενσωματωμένο adb (adb.exe + AdbWinApi.dll + AdbWinUsbApi.dll)
logo.ico, logo.png  Εικονίδια
make_icon.py        Δημιουργία εικονιδίων
installer.nsi       NSIS installer
```

### Τρέξιμο από τον κώδικα

```
pip install -r requirements.txt
python app.py
```

### Build του exe

Με PyInstaller (`pip install pyinstaller`):

```
python -m PyInstaller --noconfirm --onefile --windowed --name TVmedia --icon "%CD%\logo.ico" --add-data "%CD%\platform-tools;platform-tools" --collect-submodules zeroconf --distpath build\pyi-dist --workpath build\pyi-work --specpath build app.py
```

Το exe βγαίνει στο `build\pyi-dist\TVmedia.exe`. Διαβάζει τα εικονίδια και την επέκταση από τον φάκελο όπου βρίσκεται. Το adb είναι μέσα στο exe, και στην πρώτη εκκίνηση αντιγράφεται στο `%LOCALAPPDATA%\TVmedia\platform-tools`.

### Build του installer

Με [NSIS 3](https://nsis.sourceforge.io/), αφού γίνει πρώτα το build του exe:

```
"C:\Program Files (x86)\NSIS\makensis.exe" installer.nsi
```

Ο installer βγαίνει στο `build\TVmedia-Setup.exe`. Κράτα αυτό το όνομα όταν τον ανεβάζεις σε release, ώστε ο σύνδεσμος λήψης στην αρχή να δείχνει πάντα στην τελευταία έκδοση.

Όταν βγάζεις νέα έκδοση, άλλαξε τον αριθμό της στο `APP_VERSION` του `app.py` και του `installer.nsi`. Η επέκταση έχει δική της έκδοση. Αν την αλλάξεις, άλλαξέ τη και στα δύο σημεία: στο `extension/manifest.json` και στο `EXPECTED_VERSION` του `extension/popup.js`.

Οι ρυθμίσεις (π.χ. τελευταία τηλεόραση, γλώσσα) αποθηκεύονται στο `%APPDATA%\TVmedia\config.json`.

## Άδειες

Το `adb` είναι μέρος των Android SDK Platform-Tools της Google. Οι άδειές του βρίσκονται στο `platform-tools/NOTICE.txt`. Το VLC για Android κατεβαίνει από το επίσημο site του VideoLAN.

Δημιουργός: Διονύσης Προκός
