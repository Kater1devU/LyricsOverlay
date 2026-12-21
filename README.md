<div align="center">

# LyricsOverlay

**Real-time synchronized lyrics overlay for Windows**, rendered around your crosshair in fullscreen-windowed games.

![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)
![python](https://img.shields.io/badge/python-3.12-3776AB)
![framework](https://img.shields.io/badge/UI-PySide6%20(Qt)-41CD52)
![license](https://img.shields.io/badge/license-unlicensed-lightgrey)

</div>

---

LyricsOverlay reads the track currently playing on Windows (Spotify, or anything that exposes
[SMTC](https://learn.microsoft.com/en-us/uwp/api/windows.media.control) — browser-based YouTube included),
fetches time-synced lyrics, and renders them on a transparent, click-through, always-on-top window.
It runs as a completely separate process: no DLL injection, no process hooking, no memory reading.

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage with games](#usage-with-games)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Configuration](#configuration)
- [Lyrics sources](#lyrics-sources)
- [Spotify Web API (optional)](#spotify-web-api-optional)
- [Customizing the UI](#customizing-the-ui)
- [Project layout](#project-layout)
- [Network calls](#network-calls)
- [Building a standalone .exe](#building-a-standalone-exe)
- [Known limitations](#known-limitations)
- [Disclaimer](#disclaimer)

## Features

- **Lyrics overlay** — words reveal in sync with playback, scattered around the crosshair or docked as a
  single line. Configurable enter/exit animations, glow, neon outline, and 16 built-in color themes.
- **Player window** (`F5`) — scrolling lyrics view, seek bar, volume, repeat, and per-track timing offset.
- **Corner widget** (`F4`) — compact now-playing card (cover art, title, 3-line lyrics) docked to a
  screen corner.
- **Top bar** and **key/mouse input indicator** (`F3`) — optional heads-up widgets.
- **Per-track lyric offset**, remembered across sessions; quick profile switching (`Chill` / `PvP`,
  or your own, shareable as a copy-pasteable code).
- **Adaptive performance** — automatically dials back effects when the overlay is costing too many ms/frame.
- **Lyrics fallback chain** — local `.lrc` files → cache → [LRCLIB](https://lrclib.net) → NetEase →
  lyrics.ovh (plain-text, time-estimated).
- Optional **Spotify Web API** integration for accurate seek position, repeat, and volume control.

## Requirements

- Windows 10 or 11
- Python **3.12** (the `winsdk` dependency does not yet support 3.13+)

## Installation

```bat
pip install -r requirements.txt
python main.py
```

Or use the bundled scripts:

| Script | Purpose |
|---|---|
| `cai_dat.bat` | Install dependencies |
| `chay_debug.bat` | Run with console output (for troubleshooting) |
| `chay.bat` | Run detached, no console window |

The app lives in the system tray; right-click the icon to open **Settings**.

## Usage with games

Set the game's display mode to **Fullscreen Windowed / Borderless**. Exclusive fullscreen bypasses the
desktop compositor, so the overlay window will not be drawn on top.

## Keyboard shortcuts

All bindings are rebindable in **Settings → Controls**.

| Key | Action |
|---|---|
| `F8` | Toggle overlay on/off |
| `F9` / `F10` | Shift current track's lyrics 100 ms later / earlier |
| `F7` | Switch between `Chill` and `PvP` profiles |
| `F6` | Enter layout edit mode — drag widgets, scroll to resize, `Enter`/`Esc`/`F6` to exit |
| `F5` | Open / close the player window |
| `F4` | Toggle the corner widget |
| `F3` | Toggle the key/mouse input widget |

Play/pause, next, and previous can additionally be bound to global media keys.

## Configuration

Settings are organized into 9 tabs: **Playing, Lyrics, Style, Effects, Themes, Display, Source, Controls,
Advanced.** All state is stored under `%APPDATA%\LyricsOverlay\`:

| Path | Contents |
|---|---|
| `config.json` | Main configuration and saved profiles |
| `song_offsets.json` | Per-track lyric timing offsets |
| `cache/` | Cached lyrics |
| `lyrics/` | User-supplied `.lrc` files, named `Artist - Title.lrc` |
| `fonts/` | User-supplied `.ttf` / `.otf` fonts |
| `spotify_token.json` | Spotify OAuth token (only if connected) |

## Lyrics sources

Resolution order: local `.lrc` → cache → LRCLIB → NetEase → lyrics.ovh. The last source has no timing
metadata, so lines are spread evenly across the track duration and flagged as *estimated* — expect drift.
Both NetEase and lyrics.ovh can be disabled in **Settings → Source**. Use **"Re-fetch lyrics"** (Playing tab)
to clear the cache for the current track and retry.

## Spotify Web API (optional)

Enables accurate playback position plus seek / repeat / volume control when SMTC alone can't. Configured
in **Settings → Source**:

1. Create an app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard).
2. Add `http://127.0.0.1:8789/callback` as a Redirect URI.
3. Paste the Client ID into Settings and connect.

Authentication uses OAuth 2.0 PKCE, so no client secret is required. Seek, repeat, and volume control
require **Spotify Premium**.

## Customizing the UI

Three of the app's windows are backed by editable `.ui` / `.qss` files rather than hardcoded layouts:

| Window | Layout | Stylesheet | Guide |
|---|---|---|---|
| Player (`F5`) | `ui/player.ui` | `ui/player.qss` + `ui/icons/` | `ui/HUONG_DAN_UI.md` |
| Corner widget (`F4`) | `ui/corner.ui` | `ui/corner.qss` | `ui/HUONG_DAN_GOC.md` |
| Settings | — | `ui/settings.qss` + `ui/settings_assets/` | `ui/HUONG_DAN_CAIDAT.md` |

Open `.ui` files with Qt Designer via `mo_designer.bat` / `mo_designer_goc.bat`. `xem_thu_ui.bat`,
`xem_thu_goc.bat`, and `xem_thu_caidat.bat` launch each window standalone with mock data and auto-reload
on save, so changes can be previewed without a live playback session.

## Project layout

```
main.py            entry point, tray icon, hotkey wiring
overlay.py          crosshair lyrics overlay (QWidget, click-through)
player.py            player window logic (UI loaded from ui/player.ui)
corner.py             corner widget logic (UI loaded from ui/corner.ui)
topbar.py              now-playing top bar
inputhud.py              key / mouse indicator widget
settings.py               settings window
media.py                   Windows SMTC integration
lyrics.py                   lyrics fetching / caching / fallback chain
spotify_api.py                Spotify Web API (OAuth PKCE)
audio.py                        per-app volume control (pycaw)
controls.py                      routes playback commands (SMTC vs. Spotify API)
neon.py                           shared neon color / karaoke-timing helpers
state.py                           shared playback state
config.py, profiles.py, themes.py    configuration, profiles, color themes
hotkeys.py, winutil.py                 global hotkeys, window-flag helpers
ui/                                      .ui / .qss assets and editing guides
```

## Network calls

| Destination | Data sent | When |
|---|---|---|
| `lrclib.net`, `music.163.com`, `api.lyrics.ovh` | Track title, artist, duration | Looking up lyrics |
| `api.spotify.com` | OAuth token | Only if Spotify Web API is connected |
| User-specified host | ICMP ping | Only if the ping indicator is enabled |

The key/mouse widget never leaves the process — it only tracks a transient "pressed / not pressed" state
in memory to drive the glow animation.

## Building a standalone .exe

```bat
pip install pyinstaller
pyinstaller --noconsole --onefile --add-data "ui;ui" --name LyricsOverlay main.py
```

The `ui/` directory must ship alongside the executable since the UI is loaded from it at runtime.

## Known limitations

- SMTC playback position can drift from actual audio; use `F9`/`F10` to compensate per track.
- Spotify frequently rejects seek/repeat commands over SMTC — connect the Spotify Web API for those.
- The NetEase lyrics source uses an undocumented endpoint and may stop working without notice.
- The corner widget's equalizer animation is decorative and not driven by real audio analysis.

## Disclaimer

This project does not inject into, hook, or read the memory of any game process. That said, no claim is
made about how any particular anti-cheat or tournament ruleset treats third-party overlays — check the
rules of whatever you're playing before using this in a competitive setting.
