# EpisodeTracker

> **Windows 10/11 + PotPlayer only.** EpisodeTracker is a companion tracker,
> not a video player. It can only track TV playback that happens in **Daum
> PotPlayer** (`PotPlayerMini64.exe` or `PotPlayerMini.exe`). It does **not**
> support VLC, MPC-HC/BE, mpv, browser players or streaming services, and it
> cannot track playback in any other player. PotPlayer is not bundled. The
> Movies page is a manual watchlist, not playback tracking.

A Windows tray app that tracks TV episode progress while you watch in
PotPlayer, plus a movie watchlist you can tick off as you go. Version 1.1.1.

## Download and install (Windows 10/11 only)

Before downloading, make sure you use **Windows 10 or 11 (64-bit)** and have
**PotPlayer** installed for TV episode tracking. The installer shows the same
requirement notice before installing.

Grab the latest installer from **[GitHub Releases](https://github.com/tajtaha/EpisodeTracker/releases/latest)**:

1. Download `EpisodeTracker-Setup-1.1.1.exe`.
2. Run it and follow the wizard. No admin rights are needed; the app installs
   for your user account and creates Start Menu (and optional Desktop)
   shortcuts.
3. Optional tasks during setup: create a Desktop shortcut and/or start
   EpisodeTracker when you sign in to Windows.

What the installer does:

- Installs the self-contained app under `%LOCALAPPDATA%\Programs\EpisodeTracker`
  (no Python needed).
- Adds an uninstaller in Windows Settings > Apps.
- Keeps your watch history, artwork cache and logs in a `data\` folder next
  to the installed app, so reinstalling or updating keeps your progress.
  It does not touch your video files.
- The installer is unsigned, so Windows SmartScreen may show
  "Windows protected your PC" the first time. Choose **More info > Run anyway**.

## Requirements
- **Windows 10 or 11 (64-bit) only.**
- **PotPlayer** (Daum PotPlayer) installed and used for TV playback. This is
  required for tracking; no other player (VLC, MPC-HC/BE, mpv, browser,
  streaming service) is supported. PotPlayer is not bundled with EpisodeTracker.
- Python 3.10 or newer for running from source (developed and tested on
  Python 3.15) with PySide6 6.8 or newer.
- `ffmpeg` on `PATH` is optional: it is only used to extract episode
  thumbnails from your own video files.

## Install dependencies

Open PowerShell in this folder and run:

```powershell
C:/Python315/python.exe -m pip install -r requirements.txt
```

## Run

```powershell
C:/Python315/python.exe main_qt.py
```

`main_qt.py` is the current Qt interface. `main.py` is the original
CustomTkinter interface and is kept only as a fallback.

Add `--background` to start silently in the tray (this is what the Windows
startup entry uses):

```powershell
C:/Python315/python.exe main_qt.py --background
```

## Build the standalone app and installer

`EpisodeTracker.spec` builds a self-contained, windowed (no console) folder
with the app icon, fonts and starter movie watchlist included. Inno Setup then
wraps that folder into a single installer exe.

1. Install PyInstaller and build the app folder:
   ```powershell
   C:/Python315/python.exe -m pip install pyinstaller
   C:/Python315/python.exe -m PyInstaller EpisodeTracker.spec --noconfirm
   ```
2. Install [Inno Setup 6](https://jrsoftware.org/isdl.php) (once), then compile
   the installer:
   ```powershell
   & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\EpisodeTracker.iss
   ```
3. Upload `installer-out\EpisodeTracker-Setup-1.1.1.exe` to a GitHub Release.
   Share that single file with users. (You can also share the whole
   `dist\EpisodeTracker\` folder and run `EpisodeTracker.exe` from inside it.)

Build notes:

- The build is an `onedir` folder on purpose: it starts faster than a
  one-file exe and is friendlier to antivirus tools.
- Writable data (database, artwork cache, logs) lives in `data\` beside the
  exe. If that folder is read-only (for example under `Program Files`), the
  app falls back to `%LOCALAPPDATA%\EpisodeTracker`.
- A brand-new database is seeded with the bundled `watchlist.txt`
  (97 titles), so a fresh install opens with the full Movies page.
- The installer is per-user and installs to
  `%LOCALAPPDATA%\Programs\EpisodeTracker`. Uninstalling removes the program
  files and the startup entry, but leaves your `data\` folder with your watch
  history intact; delete that folder manually if you want a clean slate.
- `ffmpeg` is not bundled. Posters and the rest of the app work without it;
  episode thumbnails simply show gradient placeholders until `ffmpeg` is on
  `PATH`.
- The unsigned exe may trigger a Windows SmartScreen prompt. For a wider
  release, sign `EpisodeTracker.exe` with a code-signing certificate.
- The app never checks for updates and sends no telemetry; it only contacts
  TVmaze and Wikipedia for artwork.
- Set `EPISODETRACKER_DATA_DIR` to run a build against a custom data folder.

### Automatic builds with GitHub Actions

`.github/workflows/build-installer.yml` builds the app and the installer on
every `v*` tag (and on manual "Run workflow" from the Actions tab). Tagged
builds attach `EpisodeTracker-Setup-*.exe` to the matching GitHub Release.
To cut a release from this repo:

```powershell
git tag v1.1.1
git push origin v1.1.1
```

## Interface

The app uses a dark, ReelMark-inspired layout with bundled fonts and icons
(`assets/fonts/`):

- **Dashboard** — a "Jump back in" hero for the series you are watching (or
  the next one to start), a filterable series shelf (**All**, **Watching**,
  **Not watched**, **Watched**), and a **Seasons of …** strip for the featured
  series.
- **Libraries** — a searchable series list on the left and a detail panel on
  the right with season cards showing real stills. Select a season card (or
  open a series from the shelf) to see its episodes.
- **Movies** — your 97-film watchlist (a manual checklist, not tied to
  playback) as a poster grid with **All**, **To watch** and **Watched** filters
  and instant search. Click a poster (or press **Space** on a focused poster)
  to toggle watched.
- **Season page** — a compact hero that follows the selected episode (its
  still, watched / watching state and resume time) with **Play / Resume**,
  **Mark watched** and **Mark unwatched**, above the full episode list.
- **Profile** — viewing statistics, per-series progress, a monthly watch
  rhythm chart, shelf status and the furthest-along series.

All actions from the earlier interface remain available: the dashboard hero
and the Profile **Resume** button continue playback, season cards open their
season page, episode rows play on double-click, and the gear menu in the
header holds **Choose media folder…**, **Start with Windows**, **Rescan
library**, an **Accent color** picker and **Exit EpisodeTracker**. The slim
footer shows the current status and the watched media folder.

### Accent colors

Pick from eight accents in the gear menu: **Crimson** (default), **Rose**,
**Violet**, **Indigo**, **Sky**, **Teal**, **Emerald** and **Amber**. The
choice changes buttons, selected pills, progress bars, cards and highlights
live, and is remembered across restarts in the database (`settings.accent`).
An unknown or missing value safely falls back to Crimson.

### Motion

- Page changes cross-fade with a short slide; the new page is interactive
  immediately.
- Buttons and pills ease hover, press and selected states; this includes
  Resume, Mark as watched, Resume watching, Back to series, the settings
  gear and text links, whose hover and press colours blend smoothly.
  Cards lift and brighten on hover; marked movie posters pulse briefly.
- Progress bars, the status bar, the monthly chart and the hero bar ease to
  their values (the hero's stored `.value()` is always exact).
- Animations are short (120–180 ms, 340 ms for progress fills) and
  automatically turn off when Windows animations are disabled, or when
  `EPISODETRACKER_DISABLE_ANIMATIONS=1` / `EPISODETRACKER_REDUCE_MOTION=1` is
  set.

## Background and tray behavior

- Closing the window hides EpisodeTracker to the Windows system tray and
  remembers the window size, position and maximized state across reopen
  and app restarts.
- Reopening it — from the tray icon, the close notification, the Start Menu
  or a second launch — always lands on the **Dashboard**, scrolled to the top.
- Choose **Exit** from the tray menu, or **Exit EpisodeTracker** in the gear
  menu, to fully close the app.
- When it starts automatically with Windows, it launches silently in the tray
  without showing a notification.
- Closing the window shows a one-time tray notification; clicking that
  notification (or the tray icon) reopens the window. Notifications show the
  EpisodeTracker icon next to the app name (the installer registers the Start
  Menu shortcut with the app identity Windows needs; source and portable runs
  create it on first launch).
- Enable **Start with Windows** from the gear menu in the header to launch
  EpisodeTracker when you sign in. Disable that checkbox to remove it from
  Windows startup.
- A second launch brings the running instance to the dashboard instead of
  starting a duplicate.

## Artwork and thumbnails

- Series posters, backdrops and episode stills come from the public TVmaze
  API (no account or API key). Only the series name is sent.
- Movie posters come from Wikipedia page images / image files (with curated
  language editions where English Wikipedia lacks a poster) and TVmaze for
  TV-series entries on the watchlist.
- Episode thumbnails are extracted from your own video files with `ffmpeg` and
  cached locally. Your video files are only read, never modified or moved.
  Near-black or blank frames (for example a fade-in at the start of a file)
  are skipped in favour of a representative frame.
- Everything is stored in the `artwork/` folder (`posters/`, `backdrops/`,
  `frames/`, `movie_posters/`, `meta/`, and `optimized/`). In a packaged build
  that folder is inside `data/`. The `optimized/` folder holds display-sized
  copies of oversized cached posters/backdrops; originals are kept untouched,
  and deleting `optimized/` lets the app rebuild it safely.
- The first time a series, movie or episode is shown, artwork loads in the
  background. Poster and card images are decoded and cropped on a background
  worker, and oversized source artwork is downscaled once into `optimized/`,
  so first paint and page changes do not wait on multi-megapixel JPEGs.
  Gradient placeholders appear until artwork is ready. Deleting the artwork
  folder safely rebuilds the cache.
- Without an internet connection, artwork falls back to the generated
  placeholders; local episode thumbnails still work.
- Artwork sources: [TVmaze](https://www.tvmaze.com/) and
  [Wikipedia / Wikimedia](https://www.wikipedia.org/).
- `ffmpeg` must be available on `PATH` for episode thumbnails. Posters and the
  rest of the app do not need it.

## How resume works

- **Dashboard → Jump back in → Resume watching** continues the in-progress
  episode from its saved position; **Mark as watched** marks it finished.
- **Libraries → series → season** shows each episode's status, with a hero
  that follows the selected episode. Choose **Play / Resume**, or double-click
  an episode row. Finished episodes play again from the start.
- Files without a season/episode number (such as a movie in its own folder)
  are grouped under **Unsorted** and listed by their cleaned title.
- Progress is saved every few seconds while PotPlayer plays and again when
  playback stops or PotPlayer closes.

## Performance and reliability

- Page changes paint a lightweight snapshot fade directly instead of running
  the whole window through a graphics effect, and cached page transitions are
  eased with short animations. Libraries, Movies and Profile are prebuilt in
  the background shortly after the window appears so first visits do not
  freeze the UI.
- Poster and card artwork is decoded/cropped off the UI thread, and oversized
  cached artwork (up to 2000x3000 originals) is automatically replaced on read
  by a display-sized copy in `artwork/optimized/` without touching originals.
- Database work is indexed and batched: library scans upsert files in chunks,
  and page refreshes are skipped when a cheap state fingerprint shows nothing
  changed (a typical cached dashboard refresh runs in under 1 ms).
- Artwork repaints are coalesced and the image cache is bounded (LRU), so
  long sessions stay fast and memory use stays flat.
- Uncaught errors and key startup/exit events are written to
  `logs/episodetracker.log` (with the log truncated by rotation), and an
  unexpected error shows a short dialog instead of failing silently.

## Files

In a source checkout everything lives beside the app. In a packaged build the
read-only program files are in the app folder and writable data is in `data/`
(or `%LOCALAPPDATA%\EpisodeTracker`).

- `main_qt.py` — Qt (PySide6) application and visual interface.
- `artwork.py` — poster/backdrop downloads and ffmpeg thumbnail cache.
- `core.py` — database, filename parsing, PotPlayer integration, startup helpers.
- `episodetracker.ico` — app and tray icon.
- `watchlist.txt` — starter movie watchlist imported into a fresh database.
- `episodetracker.db` — library and watch progress. Keep it beside the app.
- `artwork/` — generated artwork cache (safe to delete).
- `assets/fonts/` — bundled interface fonts and their license notes.
- `EpisodeTracker.spec` — PyInstaller recipe for a standalone Windows build.
- `installer/EpisodeTracker.iss` and `installer/before-install.txt` — Inno
  Setup recipe and the PotPlayer-only requirement notice shown by the setup
  wizard; creates the download-and-run installer in `installer-out/`.
- `.github/workflows/build-installer.yml` and `.github/RELEASE_NOTES.md` —
  GitHub Actions workflow that builds the installer and attaches it to tagged
  releases, with the release notes highlighting the Windows + PotPlayer-only
  requirement.
- `main.py` — legacy CustomTkinter version.

## Fonts and licenses

The interface bundles these fonts in `assets/fonts/` (see
`assets/fonts/LICENSES.md` for attribution):

- **Material Symbols Outlined** — Google LLC, Apache License 2.0 (icons)
- **Wix Madefor Display** — The Wix Madefor Project Authors, SIL Open Font
  License 1.1 (headings)
- **Radio Canada Big** — The Radio Canada Big Project Authors, SIL Open Font
  License 1.1 (body text)
- **Spline Sans Mono** — The Spline Sans Mono Project Authors, SIL Open Font
  License 1.1 (timestamps and counts)
