# TVmedia

**English** | [Ελληνικά](README.el.md)

[![Download TVmedia](https://img.shields.io/badge/Download-TVmedia%20for%20Windows-2196f3?style=for-the-badge&logo=windows)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)

**[⬇ Download the latest version (TVmedia-Setup.exe)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)** · [TVmedia Player for the TV (APK)](https://github.com/DProkos/TVmedia/releases/latest/download/TVmediaPlayer.apk) · [All releases](https://github.com/DProkos/TVmedia/releases)

Send videos from your computer to your **Android TV** with one click: video links (m3u8 / mp4), files from your PC, or a whole browser tab.

- **TVmedia** (Windows) sends the video and shows what every TV in the house is playing right now.
- **TVmedia Player** (Android TV, phones and tablets) is a small player (about 1.4 MB) that plays it. It keeps a history and resumes where you stopped. On a phone or tablet it has its own touch screens, downloads for offline viewing, and can send what you watch to a TV.
- A **Chrome/Edge extension** finds the videos on the page you're watching and sends them to the TV you choose.

The app, the TV player, the extension and the installer are available in **English and Greek**.

## What it does

- **Play on TV**: video links, local files (drag & drop, or right-click → *Play to TV (TVmedia)*), or links from the extension.
- **Your TVs at a glance**: each TV is drawn as a small screen with what it's playing, the progress, and pause/stop buttons.
- **Subtitles**: the extension finds the page's subtitles and sends them with the video; a local video takes the subtitle files next to it (`Movie.srt`, `Movie.el.srt`). You can also add subtitles to a video that's already playing: right-click a subtitle file → *Subtitles to TV (TVmedia)*, or **To TV** in the extension.
- **Subtitle sync**: for videos played from your PC, TVmedia listens to the movie's audio and fixes subtitles that are early, late or made for a different frame rate (needs [ffmpeg](https://ffmpeg.org): `winget install ffmpeg`). On the TV, the **Subtitles** button (or **Menu**) syncs them again with the audio whenever you want, or lets you sync them by hand.
- **Video club**: pick the folders with your movies and series (*🎬 Video club*) and TVmedia shows them on the TV like a streaming service: posters, backdrops, descriptions, ratings and genres from [TMDB](https://www.themoviedb.org) (needs a free TMDB key), rows for Continue watching, Recently added, Movies, Series and genres, and a season/episode screen for series. Subtitles next to the files come along and are synced with the audio. The PC needs to be on to play them. Movies and episodes found online can be added too, with **🎬 Video club** in the extension; those play even with the PC off. **Export…** / **Import…** move these web movies (with their TMDB details) to TVmedia on another PC; files on disk stay on their own PC.
- **Channels**: build your own channel list on the PC (*📺 Channels*): categories, favorites, logos, order, M3U import/export (into the list's own categories, or all into one category, existing or new), a single channel from its link (*Import from link* recognizes it and opens *New channel* filled in) and a check that finds channels that don't play and moves them to an *Offline* category. Copy, cut, paste, select all and delete work with the keyboard (Ctrl+C/X/V/A, Delete) and right-click. It goes to every TV by itself, and the TV keeps it, so channels play even when the PC is off.
- **Tab casting**: when a site has no direct link, the extension captures the tab (picture and sound) and shows it on the TV with a delay of a couple of seconds.
- **Works without ADB**: once TVmedia Player is on the TV, the app sends straight to it over your network.
- **Wakes the TV** from standby (over ADB, and with Wake-on-LAN where the TV supports it).
- Lives in the **system tray**, can start with Windows, and can play to a default TV or ask every time.

## Requirements

- Windows 10/11
- Android TV / Google TV on the **same network** as your computer
- For the player on a phone or tablet: Android 5 or newer (Fire tablets work too)
- Chrome or Edge 116+ for the extension

## Installation

1. Download **[TVmedia-Setup.exe](https://github.com/DProkos/TVmedia/releases/latest/download/TVmedia-Setup.exe)** and run it. It doesn't need admin rights, because it installs to `%LOCALAPPDATA%\Programs\TVmedia`.
2. On the last page, leave **"Install the Chrome extension"** checked and follow the 3 steps shown.
3. Put **TVmedia Player** on the TV, in one of two ways:
   - **With ADB (easiest):** turn on debugging on the TV (see below) and press Play in TVmedia. The app installs the player by itself and keeps it up to date.
   - **Without ADB:** copy [TVmediaPlayer.apk](https://github.com/DProkos/TVmedia/releases/latest/download/TVmediaPlayer.apk) to a USB stick (or use an app like *Downloader*) and install it on the TV. Open it once and allow **"Display over other apps"** when it asks, so it can open by itself when you send a video.

To uninstall, use Windows **Settings → Apps** or the Start menu.

### Turning on ADB on the TV (optional, recommended)

ADB isn't required, but with it these work more reliably: waking the TV from standby, automatic player updates, and opening the player when it's closed.

1. **Settings → Device Preferences → About**. Press **Build** 7 times until you see "You are now a developer".
2. **Settings → Device Preferences → Developer options**. Turn on **USB debugging** and, if available, **Network debugging** or **Wireless debugging**.
3. The first time you press Play, the TV asks **"Allow USB debugging?"**. Check "Always allow from this computer" and press **OK**.

In the app, a TV that works without ADB shows **"No ADB ⓘ"**; click it for details.

## Usage

1. Open **TVmedia**. Your TVs appear as small screens. Click one to choose where to play.
2. Add a video: paste a link, press **📂 File...**, or drag a file or link into the window.
3. Press **▶ Play on "…"** (or Enter). The TV's screen in the app shows what's playing; use **‖** / **▶** to pause or resume and **■** to stop. Right-click a device to **Rename…** it or **Delete…** it from the list (for example, a phone you connected only once).

**Language:** the app starts in your Windows language. Switch it from the **Language / Γλώσσα** menu. The extension and the TV player follow the browser's and the TV's language. Video club descriptions and genres come from TMDB in the app's language, and update as soon as you switch it.

**Settings:** default TV or ask every time, start with Windows, keep running in the tray when closed, right-click *Play to TV (TVmedia)* for video and subtitle files, and the TV player (TVmedia Player or VLC).

### Browser extension

1. In the app, press **Chrome extension** (or Edge) at the bottom of the window.
2. On the extensions page, turn on **Developer mode**, click **Load unpacked** and select the `extension` folder.
3. Open the page with the video and click the TVmedia icon:
   - choose the TV from the **TV:** list at the top;
   - **▶ Play on TV** sends a link found on the page;
   - **🎬 Video club** keeps the movie in the Video club, with its poster and details from TMDB (found from the page title, or exactly from the IMDb code when the link has one). The TV plays it from there even with the PC off. If the site later changes its link, add the new one the same way: it replaces the old one and keeps your place. **Check links** in the app's Video club finds the ones that stopped working;
   - **▶ Find the video and send it to the TV** starts the page's player and picks up its link;
   - **📺 Cast the tab to the TV** shows the whole tab on the TV when there's no usable link;
   - under **Subtitles**, **To TV** adds them to the video already playing on the TV, and **Save** downloads them as `.srt`. Give the file the same name as a video you downloaded, and TVmedia will find it when you send that video.

TVmedia must be running for the extension to work. The extension only talks to `127.0.0.1:8765`, and the app rejects requests coming from websites.

### TVmedia Player on the TV

- The home screen lists recent videos. **OK** plays, **long-press OK** or **Menu** gives *Continue from…*, *Start over* and *Remove*.
- While playing: **◀** back 10 s, **▶** forward 30 s, **OK** pause, **Back** shows or hides the controls, **CC** turns subtitles on or off. The **Subtitles** button at the top right (shown with the controls) or **Menu** opens: *Sync automatically with the audio* (done by TVmedia on the PC, for videos played from it), *Sync manually* and subtitles on/off. In manual sync (also **▲** with the controls hidden), **◀ ▶** move them 0.25 s earlier or later, **▲ ▼** 1 s, **OK** done.
- Subtitles in the TV's language turn on by themselves. The subtitles button in the controls switches language.
- **Video club** tab: move through the rows; the top shows the selected title. **OK** plays (continues where you stopped), **Menu** or **long-press OK** gives *Start over*. A series opens its seasons and episodes. **🔍 Search** (top right, or the remote's search key) opens a search screen: the keyboard opens only when you press OK on the field, the categories are buttons with how many titles each has, and it shows how many it found before you press **Show**. It finds movies, series and episodes by title, with or without accents and in Greeklish too. **Back** shows everything again.
- **Channels** tab: categories on the left, channels on the right. While watching a channel, **▲ ▼** or **CH+ / CH−** change channel and the **number keys** jump straight to one.

### TVmedia Player on a phone or tablet

Install the same `TVmediaPlayer.apk` on the phone or tablet (allow installing from unknown sources). It finds TVmedia on your PC by itself and gets your video club and channels; the gear at the top right lets you type the PC's IP by hand instead.

- Tabs at the bottom: **Continue**, **Video club**, **Channels**, **Downloads**. A movie opens its page with *Play / Continue*, *Start over*, *Send to TV* and *Download*.
- **Downloads**: movies and episodes are saved on the device (HLS up to 720p, with their subtitles) and play without internet. A yellow dot marks what's downloaded. Downloads continue in the background and pick up again when you reopen the app.
- **Send to TV**: from a movie's page or the cast icon while playing. It finds TVs with TVmedia Player (best: plays everything, with subtitles), Chromecast / Google TV and smart TVs with DLNA, and continues from the same point. Some web links that need special headers only play on a TV with TVmedia Player.
- While playing, the **←** at the top left goes back.
- **Updates**: when TVmedia on your PC has a newer player, the phone or tablet asks *Update?* and installs it from the PC; your history, settings and downloads stay. On Android 12 or newer, after the first time it updates by itself when you close the app. TVs are updated by the PC over ADB when nothing is playing.

### In the car (Android Auto)

On a phone with Android Auto, TVmedia Player shows up in the car as an audio app: **Channels** (by category), **Continue**, **Movies**, **Series** and **Downloads**, with the steering-wheel buttons and voice commands. It plays only the sound (Android Auto doesn't allow video from apps like this) using the smallest stream, so it uses little data; downloaded movies play without internet, and the position carries over to the phone and the TV.

Android Auto hides apps that don't come from Google Play, so turn this on once: Android Auto settings → tap **Version** 10 times → ⋮ → **Developer settings** → **Unknown sources**. Then reconnect the phone to the car.

## Troubleshooting

| Problem | Fix |
|---|---|
| A TV shows "Off or not on the network" | Turn it on. If its IP changed, press **↻ Find TVs**. |
| "ADB is not enabled" | The TV doesn't have TVmedia Player and ADB is off. Turn on ADB or install the APK (see *Installation*). |
| The video doesn't open by itself on the TV | Open TVmedia Player on the TV once and allow **"Display over other apps"**, or turn on ADB so the app can allow it for you. |
| "Approval needed on the TV" | Look at the TV screen and press **OK** on "Allow USB debugging". |
| The extension shows no TV | Make sure TVmedia is running, then press **↻** next to the list. |
| The extension shows no videos | Play the video on the page and reopen the extension, or use **Cast the tab to the TV**. If you see a yellow warning, click ↻ on TVmedia in the extensions page. |
| A link plays on the PC but not on the TV | Some links expire or only work inside the page. Try another link (usually the `.m3u8`) or cast the tab. |
| The TV can't play a file from the PC | Allow TVmedia on **Private networks** in Windows Firewall. |

Every step and error message is shown in the app under **Details ▾**, and written to `%APPDATA%\TVmedia\tvmedia.log`.

## For developers

### Structure

```
app.py              The app (Tkinter): sending, ADB, TV status, settings, tray
ui_widgets.py       The main window's widgets (dark theme, TV screens)
media_server.py     Serves local files, a proxy for links that need headers, and the live tab stream
winintegration.py   Start with Windows and the right-click menu
channels.py         The channel list (storage, M3U import/export)
channels_ui.py      The Channels window
library.py          Video club: folder scan, file names, TMDB
library_ui.py       The Video club window
subsync.py          Subtitle sync from the movie's audio
i18n.py             App texts (Greek / English)
extension/          Chrome/Edge extension (Manifest V3, texts in _locales/)
android/            TVmedia Player for Android TV (Kotlin, Media3/ExoPlayer)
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

### Build TVmedia Player (APK)

Needs Android Studio (for the JDK and the Android SDK). Release signing reads `android/keystore.properties`, which is not in git; without it the APK is signed with the debug key.

```
cd android
set JAVA_HOME=C:\Program Files\Android\Android Studio\jbr
gradlew.bat assembleRelease
copy app\build\outputs\apk\release\app-release.apk ..\apk\TVmediaPlayer.apk
```

When you change the player, raise `versionCode` in `android/app/build.gradle.kts` and `PLAYER_VERSION_CODE` in `app.py` together, so the app updates the TVs.

### Build the exe

With PyInstaller (`pip install pyinstaller`), after building the APK:

```
python -m PyInstaller --noconfirm --onefile --windowed --name TVmedia --icon "%CD%\logo.ico" --add-data "%CD%\platform-tools;platform-tools" --add-data "%CD%\apk;apk" --collect-submodules zeroconf --collect-all tkinterdnd2 --collect-data certifi --hidden-import pystray._win32 --hidden-import channels_ui --hidden-import library_ui --distpath build\pyi-dist --workpath build\pyi-work --specpath build app.py
```

The exe is written to `build\pyi-dist\TVmedia.exe`. It loads the icons and the extension from the folder it's in. adb and TVmedia Player are embedded in the exe; adb is copied to `%LOCALAPPDATA%\TVmedia\platform-tools` on first run.

### Build the installer

With [NSIS 3](https://nsis.sourceforge.io/), after building the exe:

```
"C:\Program Files (x86)\NSIS\makensis.exe" installer.nsi
```

The installer is written to `build\TVmedia-Setup.exe`. Keep the names `TVmedia-Setup.exe` and `TVmediaPlayer.apk` when attaching them to a release, so the download links above always point to the latest version.

For a new release, update `APP_VERSION` in both `app.py` and `installer.nsi`. The extension has its own version: update it in `extension/manifest.json` and `EXPECTED_VERSION` in `extension/popup.js`.

Settings (e.g. TVs, language) are stored in `%APPDATA%\TVmedia\config.json`.

## Licenses

This product uses the TMDB API but is not endorsed or certified by TMDB.


`adb` is part of Google's Android SDK Platform-Tools; its licenses are in `platform-tools/NOTICE.txt`. TVmedia Player uses [AndroidX Media3](https://github.com/androidx/media) (Apache 2.0). VLC for Android, if you choose it, is downloaded from VideoLAN's official site.

Author: Dionysis Prokos
