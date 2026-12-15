# TVmedia

**English** | [Ελληνικά](README.el.md)

[![Download TVmedia](https://img.shields.io/badge/Download-TVmedia%20for%20Windows-2196f3?style=for-the-badge&logo=windows)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)

**[⬇ Download the latest version (TVmedia-Setup.exe)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)** · [All releases](https://github.com/DProkos/TVmedia/releases)

Send a video link (m3u8 / mp4) from your computer to **VLC on your Android TV** with one click, over ADB.

It comes with a Chrome/Edge extension. The extension automatically finds the videos on the page you're watching and sends them to the TV, so you don't have to dig through DevTools.

The app, the extension and the installer are available in **English and Greek**.

## How it works

1. Finds the Android TVs on your local network automatically (via mDNS).
2. Connects to the TV with ADB over Wi-Fi/Ethernet.
3. If VLC is missing on the TV, downloads it from the official `get.videolan.org` and installs it.
4. Opens the link in the TV's VLC, just as if you had done it with the remote.

adb is bundled with the app, so you don't need to install anything else on your computer.

## Requirements

- Windows 10/11
- Android TV / Google TV on the **same network** as your computer
- **Network debugging** enabled on the TV (see below)

## Installation

1. Download **[TVmedia-Setup.exe](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)** (latest version).
2. Run it. It doesn't need admin rights, because it installs to `%LOCALAPPDATA%\Programs\TVmedia`.
3. On the last page, leave **"Install the Chrome extension"** checked and follow the 3 steps shown.

To uninstall, use Windows **Settings → Apps** or the Start menu.

## TV setup (once)

1. **Settings → Device Preferences → About**. Press **Build** 7 times until you see "You are now a developer".
2. **Settings → Device Preferences → Developer options**. Turn on **USB debugging** and, if available, **Network debugging** or **Wireless debugging**.
3. The first time you press Play, the TV will ask **"Allow USB debugging?"**. Check "Always allow from this computer" and press **OK**.

## Usage

1. Open **TVmedia**. Your TV shows up in the list automatically.
2. Add the video link: type it, press **📋 Paste**, or send it from the extension.
3. Press **▶ Play on VLC** or Enter. **⏹ Stop** stops VLC on the TV.

The app remembers your last TV. If the TV's IP changes (e.g. after a restart), the app finds it again automatically.

**Language:** the app starts in your Windows language. You can switch it from the **Language / Γλώσσα** menu; the change applies right away, without a restart. The extension follows your browser's language.

### Browser extension

1. In the app, press **🧩 Install in Chrome** (or Edge).
2. On the extensions page, turn on **Developer mode**, click **Load unpacked** and select the `extension` folder.
3. Start playing a video on the page and click the TVmedia icon. The number on the icon shows how many videos were found.
4. **▶ Play on TV** plays it; **📋 Copy** copies the link.

TVmedia must be running for the extension to work. The extension only talks to `127.0.0.1:8765`, and the app only accepts requests from the extension, not from websites.

## Troubleshooting

| Problem | Fix |
|---|---|
| "The TV is not responding on the network" | The TV is in standby or its IP changed. Turn it on and press **🔄 Refresh**. |
| Ping works but it won't connect | The TV's ADB service is stuck. Turn USB/Network debugging off and on again, or unplug the TV for 10 seconds. |
| "Approval needed on the TV" | Look at the TV screen and press **OK** on "Allow USB debugging". |
| The extension shows no videos | Play the video on the page and reopen the extension. If you see a yellow warning, click ↻ on TVmedia in the extensions page. |
| "TVmedia not found" (in the extension) | Open TVmedia. |
| VLC opens but doesn't play | Some links expire or only work inside the page (headers/cookies). Try another link from the list, usually the `.m3u8`. |

Every step and error message is shown in the app's **Details** box.

## For developers

### Structure

```
app.py              The app (Tkinter)
i18n.py             App texts (Greek / English)
extension/          Chrome/Edge extension (Manifest V3, texts in _locales/)
platform-tools/     Bundled adb (adb.exe + AdbWinApi.dll + AdbWinUsbApi.dll)
logo.ico, logo.png  Icons
make_icon.py        Icon generator
installer.nsi       NSIS installer
```

### Run from source

```
pip install -r requirements.txt
python app.py
```

### Build the exe

With PyInstaller (`pip install pyinstaller`):

```
python -m PyInstaller --noconfirm --onefile --windowed --name TVmedia --icon "%CD%\logo.ico" --add-data "%CD%\platform-tools;platform-tools" --collect-submodules zeroconf --distpath build\pyi-dist --workpath build\pyi-work --specpath build app.py
```

The exe is written to `build\pyi-dist\TVmedia.exe`. It loads the icons and the extension from the folder it's in. adb is embedded in the exe and copied to `%LOCALAPPDATA%\TVmedia\platform-tools` on first run.

### Build the installer

With [NSIS 3](https://nsis.sourceforge.io/), after building the exe:

```
"C:\Program Files (x86)\NSIS\makensis.exe" installer.nsi
```

The installer is written to `build\TVmedia-Setup.exe`. Keep this name when attaching it to a release, so the download link above always points to the latest version.

For a new release, update `APP_VERSION` in both `app.py` and `installer.nsi`. The extension has its own version. If you change it, update it in both places: `extension/manifest.json` and `EXPECTED_VERSION` in `extension/popup.js`.

Settings (e.g. last TV, language) are stored in `%APPDATA%\TVmedia\config.json`.

## Licenses

`adb` is part of Google's Android SDK Platform-Tools; its licenses are in `platform-tools/NOTICE.txt`. VLC for Android is downloaded from VideoLAN's official site.

Author: Dionysis Prokos
