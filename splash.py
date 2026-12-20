#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Game Launch Splash — a console-style launch cover for PC games.

Runs resident in the background, watches for configured game processes,
and the moment one starts, covers the screen with a fullscreen artwork
image (with a short pop-in animation), hiding black screens, window
flicker and publisher logos until the title screen appears, then fades
out. Press Esc or click to dismiss manually.

Unlike launcher-library splash extensions, this is a standalone program:
it works no matter how the game was started (store client, desktop
shortcut, another launcher...).

Artwork is never bundled. For each game you can either supply your own
image file, or give a store app id and the program downloads the
library hero artwork at runtime and caches it locally.

Only the Python standard library is required (tkinter + ctypes).
If Pillow is available it is used for exact cover-crop scaling of
JPEGs; without it, PNG artwork still works via tkinter.

Usage:
    python splash.py                 run resident, watch for games
    python splash.py --test          show the cover for 5 seconds now
    python splash.py --check         print config / detection state
    python splash.py --fetch-artwork download missing artwork, then exit
"""

import argparse
import ctypes
import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

# ------------------------------------------------------------------ config

# Global defaults; every game entry may override any of these.
DEFAULT_CONFIG = {
    # How long the cover stays up, in seconds. Tune per game: long
    # enough to reach the title screen, no longer.
    "duration_seconds": 30,
    # Minimum display time before an early close is allowed.
    "min_seconds": 10,
    # Fade out early once the game window is large and stable.
    # Note: a black loading window also counts as "stable", so this
    # is off by default; fixed duration is the reliable default.
    "early_close_on_stable_window": False,
    "window_stable_seconds": 8,
    "fade_seconds": 1.2,
    # Process polling interval in seconds (smaller = covers sooner).
    "poll_interval_seconds": 0.25,
    # Also cover a game that is already running when this program
    # starts (default off, so you are never covered mid-game).
    "trigger_if_already_running": False,
    # Pop-in intro animation: artwork scales up from intro_start_scale
    # while fading in, ease-out, over intro_seconds.
    "intro_animation": True,
    "intro_seconds": 0.8,
    "intro_start_scale": 0.88,
    # Optional text overlays. Default off: pure artwork, no text.
    # Both the switch and non-empty text are required to show anything.
    "show_title_text": False,
    "title_text": "",
    "show_hint_text": False,
    "hint_text": "",
    "hide_cursor": True,
}

# Per-game fields (in addition to any global default above):
#   name          display name, only used in logs
#   process_name  executable name to watch, e.g. "Game.exe" (required)
#   image         path to your own artwork file (optional)
#   steam_app_id  store app id; hero artwork is downloaded at runtime
#                 and cached under cache/ (optional)
GAME_FIELDS = ("name", "process_name", "image", "steam_app_id")

# Example entry used when config.json is missing or has no games.
# This is only an example configuration; no artwork is bundled.
DEFAULT_GAMES = [
    {
        "name": "Example game",
        "process_name": "MonsterHunterWilds.exe",
        "steam_app_id": 2246340,
        "duration_seconds": 45,
    }
]

# Public CDN locations for library hero artwork, tried in order.
ARTWORK_URL_TEMPLATES = (
    "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_hero_2x.jpg",
    "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/library_hero.jpg",
    "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/library_hero_2x.jpg",
    "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg",
)


def app_dir() -> Path:
    """Program directory (next to the .exe when packaged)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def cache_dir() -> Path:
    return app_dir() / "cache"


def normalize_games(raw: dict) -> list:
    """Merge global defaults into each game entry; validate basics."""
    games = []
    entries = raw.get("games")
    if not isinstance(entries, list) or not entries:
        # Backward compatibility: a flat single-game config.
        if raw.get("process_name"):
            entries = [{k: raw[k] for k in GAME_FIELDS if k in raw}]
        else:
            entries = DEFAULT_GAMES
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        proc = str(entry.get("process_name", "")).strip()
        if not proc or proc.lower() in seen:
            continue
        seen.add(proc.lower())
        game = dict(DEFAULT_CONFIG)
        for key, value in raw.items():
            if key in DEFAULT_CONFIG:
                game[key] = value
        for key, value in entry.items():
            if key in DEFAULT_CONFIG or key in GAME_FIELDS:
                game[key] = value
        game["process_name"] = proc
        game.setdefault("name", proc)
        games.append(game)
    return games or normalize_games({})


def load_config() -> dict:
    raw = {}
    path = app_dir() / "config.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                raw = data
        except Exception as exc:  # broken config must not stop the app
            log(f"config.json could not be parsed, using defaults: {exc}")
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in raw.items() if k in DEFAULT_CONFIG})
    cfg["games"] = normalize_games(raw)
    return cfg


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    try:
        with open(app_dir() / "splash.log", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass
    if sys.stdout is not None:
        try:
            print(line)
        except Exception:
            pass


def ease_out_cubic(p: float) -> float:
    """Ease-out curve: fast start, slow settle. p clamped to 0..1."""
    p = min(1.0, max(0.0, float(p)))
    return 1.0 - (1.0 - p) ** 3


def intro_scale(progress: float, start_scale: float) -> float:
    start = min(1.0, max(0.1, float(start_scale)))
    return start + (1.0 - start) * ease_out_cubic(progress)


def text_visible(cfg: dict, flag_key: str, text_key: str) -> bool:
    """Text shows only when its switch is on AND content is non-empty."""
    return bool(cfg.get(flag_key)) and bool(str(cfg.get(text_key, "")).strip())


# ------------------------------------------------------------------ artwork

def cached_artwork_path(app_id) -> Path:
    return cache_dir() / f"{int(app_id)}_library_hero.jpg"


def resolve_image_path(game: dict):
    """Local image if configured and present, else cached artwork."""
    image = str(game.get("image", "")).strip()
    if image:
        path = Path(image)
        if not path.is_absolute():
            path = app_dir() / path
        if path.exists():
            return path
    app_id = game.get("steam_app_id")
    if app_id:
        try:
            cached = cached_artwork_path(app_id)
        except (TypeError, ValueError):
            return None
        if cached.exists() and cached.stat().st_size > 0:
            return cached
    return None


def fetch_artwork(game: dict, timeout: float = 20.0) -> bool:
    """Download hero artwork for one game into cache/. Returns success.

    Artwork belongs to its respective owners; it is fetched at runtime
    for local display only and is never bundled or redistributed.
    """
    app_id = game.get("steam_app_id")
    if not app_id:
        return False
    try:
        dest = cached_artwork_path(app_id)
    except (TypeError, ValueError):
        return False
    if dest.exists() and dest.stat().st_size > 0:
        return True
    cache_dir().mkdir(parents=True, exist_ok=True)
    for template in ARTWORK_URL_TEMPLATES:
        url = template.format(appid=int(app_id))
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "game-launch-splash"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
            if len(data) < 1024:  # error page / placeholder, try next
                continue
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(dest)
            log(f"Artwork cached for {game.get('name')}: {dest.name} "
                f"({len(data)} bytes)")
            return True
        except Exception as exc:
            log(f"Artwork download failed ({url}): {exc}")
    return False


def fetch_missing_artwork(games: list) -> None:
    for game in games:
        if resolve_image_path(game) is None:
            fetch_artwork(game)


# ------------------------------------------------------------ process watch

def find_process_pids(process_name: str) -> set:
    """All pids with this executable name (case-insensitive)."""
    name = process_name.lower()
    if sys.platform == "win32":
        return _find_pids_windows(name)
    return _find_pids_posix(name)


def _find_pids_windows(name_lower: str) -> set:
    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.c_ulong),
            ("cntUsage", ctypes.c_ulong),
            ("th32ProcessID", ctypes.c_ulong),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", ctypes.c_ulong),
            ("cntThreads", ctypes.c_ulong),
            ("th32ParentProcessID", ctypes.c_ulong),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", ctypes.c_ulong),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return set()
    pids = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == name_lower:
                pids.add(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return pids


def _find_pids_posix(name_lower: str) -> set:
    """Linux/macOS fallback via /proc (mainly for testing)."""
    pids = set()
    proc = Path("/proc")
    if not proc.exists():
        return pids
    stem = name_lower[:-4] if name_lower.endswith(".exe") else name_lower
    for child in proc.iterdir():
        if not child.name.isdigit():
            continue
        try:
            comm = (child / "comm").read_text(
                encoding="utf-8", errors="ignore").strip().lower()
        except Exception:
            continue
        if comm == name_lower or comm == stem:
            pids.add(int(child.name))
    return pids


def game_window_is_large_and_visible(pids: set, screen_w: int,
                                     screen_h: int) -> bool:
    """Whether the game has a visible, near-fullscreen window (Windows)."""
    if sys.platform != "win32" or not pids:
        return False
    user32 = ctypes.windll.user32
    found = []

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                     ctypes.c_void_p)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) not in pids:
            return True
        rect = RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w >= screen_w * 0.9 and h >= screen_h * 0.9:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return bool(found)


# ------------------------------------------------------- trigger state machine

class SplashLogic:
    """Pure per-game state machine: when to show / hide. No GUI."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.known_pids = set()
        self.active_pid = None
        self.shown_at = None
        self.window_stable_since = None
        self.first_poll = True

    def poll(self, pids: set, now: float, window_large: bool = False) -> str:
        """Return 'show', 'hide' or 'none'."""
        if self.active_pid is not None:
            if self.active_pid not in pids:
                self._reset_active()
                return "hide"  # game exited: reveal immediately
            elapsed = now - self.shown_at
            if elapsed >= float(self.cfg["duration_seconds"]):
                self._reset_active()
                return "hide"
            if self.cfg.get("early_close_on_stable_window"):
                if window_large:
                    if self.window_stable_since is None:
                        self.window_stable_since = now
                    stable_for = now - self.window_stable_since
                    if (elapsed >= float(self.cfg["min_seconds"])
                            and stable_for >=
                            float(self.cfg["window_stable_seconds"])):
                        self._reset_active()
                        return "hide"
                else:
                    self.window_stable_since = None
            return "none"

        new_pids = pids - self.known_pids
        self.known_pids = set(pids)
        if self.first_poll:
            self.first_poll = False
            if new_pids and not self.cfg.get("trigger_if_already_running"):
                return "none"  # already running at startup: don't cover
        if new_pids:
            self.active_pid = sorted(new_pids)[0]
            self.shown_at = now
            self.window_stable_since = None
            return "show"
        return "none"

    def manual_close(self) -> None:
        """Esc / click: reveal, and never re-cover the same pid."""
        if self.active_pid is not None:
            self.known_pids.add(self.active_pid)
        self._reset_active()

    def _reset_active(self) -> None:
        self.active_pid = None
        self.shown_at = None
        self.window_stable_since = None


def enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:  # per-monitor DPI, avoids blurry/wrong-size cover on 4K
        ctypes.windll.user32.SetProcessDpiAwarenessContext(
            ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def acquire_single_instance() -> bool:
    """Named mutex so only one resident copy runs (Windows)."""
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False,
                                   "GameLaunchSplash_SingleInstance")
    if not handle:
        return True
    return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


# ------------------------------------------------------------------ overlay

class SplashApp:
    def __init__(self, cfg: dict, test_mode: bool = False):
        import tkinter as tk
        self.tk = tk
        self.cfg = cfg
        self.test_mode = test_mode
        self.logics = {}          # process_name.lower() -> SplashLogic
        self.current_game = None  # game dict whose cover is up
        self.overlay = None
        self.backdrop = None
        self.canvas = None
        self.photos = {}          # (path, mtime) -> PhotoImage
        self.fading = False
        self.intro_job = None
        self.current_alpha = 1.0

        self.root = tk.Tk()
        self.root.withdraw()
        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()
        self._sync_logics()
        for game in self.cfg["games"]:
            self._photo_for(game)  # preload so the cover is instant
        # Download any missing artwork in the background; the cover
        # falls back to plain black until it arrives.
        threading.Thread(target=self._fetch_and_preload,
                         daemon=True).start()

    # ---- config / games ----
    def _sync_logics(self) -> None:
        current = {}
        for game in self.cfg["games"]:
            key = game["process_name"].lower()
            logic = self.logics.get(key)
            if logic is None:
                logic = SplashLogic(game)
            else:
                logic.cfg = game
            current[key] = logic
        self.logics = current

    def _reload_config(self) -> None:
        """Hot-reload config.json before every show: edits apply to the
        next launch without restarting the resident program."""
        self.cfg = load_config()
        self._sync_logics()

    def _fetch_and_preload(self) -> None:
        fetch_missing_artwork(self.cfg["games"])
        for game in self.cfg["games"]:
            try:
                self.root.after(0, lambda g=game: self._photo_for(g))
            except Exception:
                pass

    # ---- artwork ----
    def _photo_for(self, game: dict):
        path = resolve_image_path(game)
        if path is None:
            return None
        try:
            stamp = (str(path), path.stat().st_mtime)
        except OSError:
            return None
        if stamp in self.photos:
            return self.photos[stamp]
        photo = None
        try:
            photo = self._load_with_pillow(path)
        except Exception:
            photo = None
        if photo is None and path.suffix.lower() in (".png", ".gif"):
            try:
                img = self.tk.PhotoImage(file=str(path))
                photo = self._scale_photoimage_cover(img)
            except Exception as exc:
                log(f"Artwork load failed ({path}): {exc}")
        if photo is not None:
            self.photos[stamp] = photo
            log(f"Artwork ready for {game.get('name')}: {path.name} "
                f"-> {photo.width()}x{photo.height()}")
        return photo

    def _load_with_pillow(self, path: Path):
        from PIL import Image, ImageTk  # ImportError -> caller falls back
        im = Image.open(path).convert("RGB")
        scale = max(self.screen_w / im.width, self.screen_h / im.height)
        new_w = int(im.width * scale + 0.5)
        new_h = int(im.height * scale + 0.5)
        im = im.resize((new_w, new_h), Image.LANCZOS)
        x = (new_w - self.screen_w) // 2
        y = (new_h - self.screen_h) // 2
        im = im.crop((x, y, x + self.screen_w, y + self.screen_h))
        return ImageTk.PhotoImage(im)

    def _scale_photoimage_cover(self, img):
        """Integer zoom/subsample approximation of cover scaling."""
        need = max(self.screen_w / img.width(), self.screen_h / img.height())
        if need <= 1.0:
            sub = 1
            while img.width() // (sub + 1) >= self.screen_w and \
                    img.height() // (sub + 1) >= self.screen_h:
                sub += 1
            return img.subsample(sub, sub) if sub > 1 else img
        best = None
        for zoom in range(1, 9):
            for sub in range(1, 9):
                ratio = zoom / sub
                if ratio >= need and (best is None or ratio < best[0]):
                    best = (ratio, zoom, sub)
        if best is None:
            return img.zoom(8, 8)
        _, zoom, sub = best
        out = img.zoom(zoom, zoom)
        return out.subsample(sub, sub) if sub > 1 else out

    # ---- show / intro / fade ----
    def _set_alpha(self, alpha: float) -> None:
        self.current_alpha = alpha
        if self.overlay is not None:
            try:
                self.overlay.attributes("-alpha", alpha)
            except Exception:
                pass

    def _place_overlay(self, scale: float) -> None:
        """Center the artwork window at `scale`; the canvas keeps
        fullscreen coordinates so the image expands from screen center."""
        w = max(1, int(self.screen_w * scale))
        h = max(1, int(self.screen_h * scale))
        x = (self.screen_w - w) // 2
        y = (self.screen_h - h) // 2
        self.overlay.geometry(f"{w}x{h}+{x}+{y}")
        if self.canvas is not None:
            self.canvas.place(x=-x, y=-y, width=self.screen_w,
                              height=self.screen_h)

    def _cancel_intro(self) -> None:
        if self.intro_job is not None:
            try:
                self.root.after_cancel(self.intro_job)
            except Exception:
                pass
            self.intro_job = None

    def _animate_intro(self, game: dict) -> None:
        duration = float(game.get("intro_seconds", 0.8))
        start_scale = float(game.get("intro_start_scale", 0.88))
        if not game.get("intro_animation", True) or duration <= 0:
            self._place_overlay(1.0)
            self._set_alpha(1.0)
            return
        started = time.monotonic()

        def step():
            if self.overlay is None or self.fading:
                self.intro_job = None
                return
            progress = min(1.0, (time.monotonic() - started) / duration)
            self._place_overlay(intro_scale(progress, start_scale))
            self._set_alpha(ease_out_cubic(min(1.0, progress * 1.3)))
            if progress < 1.0:
                self.intro_job = self.root.after(16, step)
            else:
                self._place_overlay(1.0)
                self._set_alpha(1.0)
                self.intro_job = None

        step()

    def show_overlay(self, game: dict) -> None:
        if self.overlay is not None:
            return
        self._reload_config()
        # Re-resolve the (possibly reloaded) entry for this game.
        for fresh in self.cfg["games"]:
            if fresh["process_name"].lower() == \
                    game["process_name"].lower():
                game = fresh
                break
        self.current_game = game
        tk = self.tk
        self.fading = False
        cursor = "none" if game.get("hide_cursor") else ""

        backdrop = tk.Toplevel(self.root)
        self.backdrop = backdrop
        backdrop.overrideredirect(True)
        backdrop.geometry(f"{self.screen_w}x{self.screen_h}+0+0")
        backdrop.attributes("-topmost", True)
        backdrop.configure(bg="black", cursor=cursor)
        backdrop.bind("<Escape>", lambda _e: self._manual_close())
        backdrop.bind("<Button-1>", lambda _e: self._manual_close())

        win = tk.Toplevel(self.root)
        self.overlay = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="black", cursor=cursor)

        canvas = tk.Canvas(win, width=self.screen_w, height=self.screen_h,
                           bg="black", highlightthickness=0, cursor=cursor)
        self.canvas = canvas
        photo = self._photo_for(game)
        if photo is not None:
            canvas.create_image(self.screen_w // 2, self.screen_h // 2,
                                image=photo, anchor="center")
        if text_visible(game, "show_title_text", "title_text"):
            canvas.create_text(64, self.screen_h - 72,
                               text=str(game["title_text"]).strip(),
                               anchor="sw", fill="white",
                               font=("Segoe UI", 40, "bold"))
        if text_visible(game, "show_hint_text", "hint_text"):
            canvas.create_text(self.screen_w - 48, self.screen_h - 48,
                               text=str(game["hint_text"]).strip(),
                               anchor="se", fill="#cccccc",
                               font=("Segoe UI", 14))

        win.bind("<Escape>", lambda _e: self._manual_close())
        win.bind("<Button-1>", lambda _e: self._manual_close())
        canvas.bind("<Button-1>", lambda _e: self._manual_close())

        if game.get("intro_animation", True):
            self._place_overlay(intro_scale(
                0.0, float(game.get("intro_start_scale", 0.88))))
            self._set_alpha(0.0)
        else:
            self._place_overlay(1.0)
            self._set_alpha(1.0)
        backdrop.lift()
        win.lift()
        win.focus_force()
        self._animate_intro(game)
        log(f"Cover shown for {game.get('name')}")

    def _manual_close(self) -> None:
        if self.test_mode:
            self.root.destroy()
            return
        if self.current_game is not None:
            logic = self.logics.get(
                self.current_game["process_name"].lower())
            if logic is not None:
                logic.manual_close()
        self.fade_out()

    def _destroy_overlay(self) -> None:
        self._cancel_intro()
        for win in (self.overlay, self.backdrop):
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass
        self.overlay = None
        self.backdrop = None
        self.canvas = None
        self.current_game = None
        self.fading = False
        self.current_alpha = 1.0

    def fade_out(self) -> None:
        if self.overlay is None or self.fading:
            return
        self._cancel_intro()
        self.fading = True
        game = self.current_game or self.cfg
        steps = 24
        interval_ms = max(10, int(float(game["fade_seconds"]) * 1000 / steps))
        start_alpha = self.current_alpha

        def step(i=steps):
            if self.overlay is None:
                return
            if i <= 0:
                self._destroy_overlay()
                log("Cover faded out")
                return
            self._set_alpha(start_alpha * i / steps)
            if self.backdrop is not None:
                try:
                    self.backdrop.attributes("-alpha", i / steps)
                except Exception:
                    pass
            self.root.after(interval_ms, lambda: step(i - 1))

        step()

    # ---- main loop ----
    def run(self) -> None:
        if self.test_mode:
            game = self.cfg["games"][0]
            fetch_artwork(game)  # make first --test run show artwork
            self.show_overlay(game)
            self.root.after(5000, self.fade_out)
            self.root.after(7000, self.root.destroy)
            self.root.mainloop()
            return
        names = ", ".join(g["process_name"] for g in self.cfg["games"])
        log(f"Watching for games: {names}")
        self._poll()
        self.root.mainloop()

    def _poll(self) -> None:
        try:
            now = time.monotonic()
            for game in list(self.cfg["games"]):
                key = game["process_name"].lower()
                logic = self.logics.get(key)
                if logic is None:
                    continue
                pids = find_process_pids(game["process_name"])
                window_large = False
                if logic.active_pid is not None and \
                        game.get("early_close_on_stable_window"):
                    window_large = game_window_is_large_and_visible(
                        pids, self.screen_w, self.screen_h)
                action = logic.poll(pids, now, window_large)
                if action == "show":
                    if self.overlay is None:
                        log(f"Game started: {game.get('name')} "
                            f"(pid={logic.active_pid})")
                        self.show_overlay(game)
                    else:
                        # Another cover is already up; don't stack.
                        logic.manual_close()
                elif action == "hide":
                    if self.current_game is not None and \
                            self.current_game["process_name"].lower() == key:
                        self.fade_out()
            if self.overlay is not None and not self.fading:
                if self.backdrop is not None:
                    self.backdrop.lift()
                    self.backdrop.attributes("-topmost", True)
                self.overlay.lift()
                self.overlay.attributes("-topmost", True)
        except Exception as exc:
            log(f"Poll error (ignored, continuing): {exc}")
        interval = float(self.cfg.get("poll_interval_seconds", 0.25))
        self.root.after(max(50, int(interval * 1000)), self._poll)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Game Launch Splash — console-style launch cover")
    parser.add_argument("--test", action="store_true",
                        help="show the cover for the first game, 5 seconds")
    parser.add_argument("--check", action="store_true",
                        help="print config and detection state, then exit")
    parser.add_argument("--fetch-artwork", action="store_true",
                        help="download missing artwork, then exit")
    args = parser.parse_args()

    cfg = load_config()

    if args.check:
        for game in cfg["games"]:
            pids = find_process_pids(game["process_name"])
            image = resolve_image_path(game)
            print(f"{game.get('name')}: process={game['process_name']} "
                  f"duration={game['duration_seconds']}s "
                  f"image={image if image else '(none yet)'} "
                  f"pids={sorted(pids) if pids else 'not running'}")
        return 0

    if args.fetch_artwork:
        fetch_missing_artwork(cfg["games"])
        for game in cfg["games"]:
            print(f"{game.get('name')}: {resolve_image_path(game)}")
        return 0

    if not args.test and not acquire_single_instance():
        log("Another copy is already resident; exiting")
        return 0

    enable_dpi_awareness()
    app = SplashApp(cfg, test_mode=args.test)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
