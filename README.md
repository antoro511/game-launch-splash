# Game Launch Splash

A console-style launch cover for PC games on Windows.

When a configured game starts, this resident program instantly covers
the screen with fullscreen artwork — hiding the black screen, window
flicker, shader-compilation stalls and publisher logos — then fades
out once the title screen is up, like launching a game on a console.

It is a **standalone program, not a launcher extension**: it watches
for game processes directly, so it works no matter how the game was
started (store client, desktop shortcut, another launcher, ...).

## Features

- **Multiple games** — configure as many as you like in `config.json`,
  each with its own process name, artwork and cover duration.
- **Artwork your way** — supply your own image file per game, or give
  a store app id (`steam_app_id`) and the library hero artwork is
  downloaded at runtime and cached locally in `cache/`.
- **Pop-in intro animation** — artwork scales up from 88% while
  fading in (ease-out, ~0.8 s), over a black backdrop that covers the
  launch garbage from the first frame.
- **Pure artwork by default** — no text overlays unless you opt in.
- **Manual dismiss** — Esc or click fades the cover out immediately;
  the same game instance is never re-covered.
- **Hot-reloaded config** — edits to `config.json` apply to the next
  launch without restarting the resident program.
- **Lightweight** — Python standard library only (tkinter + ctypes).
  Pillow is optional and only improves JPEG scaling. Single-instance
  guard, per-monitor DPI awareness, ~0.25 s process polling.
- **Privacy** — only enumerates process names and window sizes.
  No memory reading, no injection, no screenshots, no telemetry.

## How it differs from launcher splash extensions

Playnite has splash-screen extensions (e.g. the Splash Screen
extension and Aniki Helper) that show artwork when a game is launched
**from the Playnite library**. They are more feature-rich inside that
ecosystem (per-platform media, videos, logos), but they do nothing
when a game is started outside Playnite.

Game Launch Splash is for people who launch games directly: no
library manager required, one small resident program, artwork fetched
automatically by app id.

## Installation

Requirements: Windows 10/11 and Python 3 (from python.org), or package
a standalone exe (see below). Pillow is recommended for JPEG artwork:
`pip install pillow` (PNG artwork works without it).

1. Download/clone this repository.
2. Edit `config.json` (see Configuration).
3. Double-click `test_overlay.bat` to preview the cover for the first
   configured game.
4. Double-click `run.bat` to start the resident watcher, then launch
   your game as usual.
5. Optional: run `install_autostart.bat` to start it at logon
   (`uninstall_autostart.bat` removes that).

### Packaging an exe

Run `build_exe.bat` on Windows. It produces
`dist\GameLaunchSplash.exe`; copy the exe next to `config.json` and
run it there. The exe reads `config.json` and `cache/` from its own
folder, so artwork/config changes never need repackaging.

## Configuration

`config.json` holds global defaults plus a `games` list. Any global
option can be overridden per game.

```json
{
  "duration_seconds": 30,
  "intro_animation": true,
  "intro_seconds": 0.8,
  "intro_start_scale": 0.88,
  "fade_seconds": 1.2,
  "games": [
    {
      "name": "Example game",
      "process_name": "MonsterHunterWilds.exe",
      "steam_app_id": 2246340,
      "duration_seconds": 45
    },
    {
      "name": "Another game with local art",
      "process_name": "AnotherGame.exe",
      "image": "art/another-game.png",
      "duration_seconds": 20
    }
  ]
}
```

Per-game fields:

| Field | Meaning |
|---|---|
| `name` | Display name, used in logs |
| `process_name` | Executable name to watch (required), case-insensitive |
| `image` | Path to your own artwork (relative to the program folder) |
| `steam_app_id` | Store app id; hero artwork is fetched at runtime and cached |

Global / per-game options:

| Option | Default | Meaning |
|---|---|---|
| `duration_seconds` | 30 | How long the cover stays up |
| `min_seconds` | 10 | Minimum display before early close |
| `early_close_on_stable_window` | false | Fade once the game window is large and stable (a black loading window also counts as stable — fixed duration is more reliable) |
| `window_stable_seconds` | 8 | Stability time required for early close |
| `fade_seconds` | 1.2 | Fade-out duration |
| `poll_interval_seconds` | 0.25 | Process polling interval |
| `trigger_if_already_running` | false | Also cover games already running at program start |
| `intro_animation` | true | Pop-in animation on/off |
| `intro_seconds` | 0.8 | Pop-in duration |
| `intro_start_scale` | 0.88 | Pop-in starting size (smaller = stronger pop) |
| `show_title_text` / `title_text` | false / "" | Optional title text (both required) |
| `show_hint_text` / `hint_text` | false / "" | Optional hint text (both required) |
| `hide_cursor` | true | Hide the mouse cursor while covered |

Tips:

- Tune `duration_seconds` per game: measure how long the game takes
  to reach its title screen. Shader-compilation launches take much
  longer — Esc is your friend there.
- Run `python splash.py --check` to see resolved artwork paths and
  whether each game is currently detected.
- Run `python splash.py --fetch-artwork` to pre-download artwork.

## Known limitations

- Reveal timing is a fixed duration, not title-screen detection
  (the program cannot see the game's rendered content). The optional
  stable-window early close is experimental for the reason above.
- Exclusive-fullscreen games may render above the cover; borderless
  windowed mode works best.
- Only the primary monitor is covered.
- Polling every 0.25 s means up to ~0.25 s of launch garbage may be
  visible before the cover lands.
- If artwork has not been downloaded yet and there is no local image,
  the cover is plain black until the download finishes.

## Copyright / disclaimer

This is an unofficial, fan-made utility. It is not affiliated with or
endorsed by any game publisher, developer, or storefront.

No game artwork is bundled with or redistributed by this project.
Artwork shown by the program is either supplied by the user or
downloaded at runtime from a public content delivery network and
cached locally for personal display. Game artwork belongs to its
respective owners.

## License

MIT — see [LICENSE](LICENSE).
