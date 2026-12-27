## Requires Windows 10/11 (64-bit) + PotPlayer - please read

**EpisodeTracker is not a video player and does not bundle PotPlayer.** It is a
companion tracker for **Daum PotPlayer only** (`PotPlayerMini64.exe` or
`PotPlayerMini.exe`). TV episode progress is tracked only when you watch in
PotPlayer. It does **not** support VLC, MPC-HC/BE, mpv, browser players,
streaming services or any other player. The **Movies** page is a manual
watchlist and is not linked to PotPlayer playback.

## Download

`EpisodeTracker-Setup-1.1.2.exe` (per-user install, no admin rights needed,
Windows 10/11 64-bit). The installer is unsigned, so SmartScreen may show
"Windows protected your PC" - choose **More info > Run anyway**.

Setup never modifies, moves or deletes your video files. Uninstalling keeps
your watch history, artwork cache and logs in the `data\` folder next to the
app, so updating or reinstalling preserves progress.

## What's new in 1.1.2

- **Start with Windows preserved** - the uninstaller now removes only the
  startup entry that belongs to the installed copy it is uninstalling. It no
  longer deletes a startup entry pointing at another copy (such as running from
  source or a portable folder), which could stop EpisodeTracker from launching
  at sign-in.

## Also included from 1.1.1

- **Notification icon fixed** - Windows notifications show the EpisodeTracker
  app icon next to the app name in the notification header. The installer
  registers the Start Menu and Desktop shortcuts with the app's AppUserModelID
  and icon, and the app repairs/creates that shortcut on startup so existing
  installs, portable builds and source runs also get the icon.

## Also included from 1.1.0

- **Faster, smoother page changes** - transitions now paint a lightweight
  snapshot fade instead of running the whole window through a graphics effect,
  removing the big frame stalls when switching pages.
- **Faster first visits to Libraries, Movies and Profile** - the other tabs are
  prebuilt shortly after the window appears (and after the startup scan), so
  the first click is much more responsive.
- **Faster artwork** - posters and card images are decoded and cropped on a
  background worker. Oversized cached artwork (such as 2000x3000 source
  posters) is automatically downscaled to display size in
  `artwork\optimized\`; originals are kept untouched and sharpness at 125%
  scaling is preserved.
- **Clearer requirements** - README, installer, GitHub About/topics and these
  release notes state that EpisodeTracker is Windows + PotPlayer only.
- All existing behaviour is preserved: resume/watched state, tray and
  single-instance behaviour, remembered window size/position/maximized state,
  97-movie watchlist, accent themes, motion effects and Start with Windows.

## Requirements

- Windows 10 or 11 (64-bit)
- PotPlayer (Daum PotPlayer) for TV episode tracking - not bundled, no other
  player is supported
- `ffmpeg` on `PATH` is optional (episode thumbnails only; posters and the
  rest of the app work without it)
