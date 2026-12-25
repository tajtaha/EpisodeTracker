"""Shared data and Windows integration for EpisodeTracker.

Used by the Qt front end (main_qt.py). The original CustomTkinter app in
main.py remains untouched as a fallback.
"""

import ctypes
import logging
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
import winreg
from ctypes import wintypes
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "EpisodeTracker"
APP_VERSION = "1.0.0"
TITLE_ORDER = "COALESCE(season,0), COALESCE(episode,0), title COLLATE NOCASE"
VIDEO_EXTENSIONS = {
    ".mkv", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".webm",
    ".m4v", ".mpg", ".mpeg", ".ts",
}
EPISODE_RE = re.compile(
    r"(?:^|[._\s-])S(?P<season>\d{1,2})E(?P<episode>\d{1,3})"
    r"(?:(?:E|-E?)(?P<end>\d{1,3}))?(?=[._\s-]|$|E\d)",
    re.IGNORECASE,
)
SEASON_FOLDER_RE = re.compile(r"^S(?:eason)?\s*\d+$", re.IGNORECASE)

WM_USER = 0x0400
POT_GET_DURATION = 0x5002
POT_GET_POSITION = 0x5004
POT_GET_STATUS = 0x5006
SMTO_ABORTIFHUNG = 0x0002

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.MessageBoxW.restype = ctypes.c_int

ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
SHOW_EVENT_NAME = r"Local\EpisodeTracker.Show"
single_instance_mutex = None
show_event = None


def setup_single_instance(show_existing=True):
    """Return True when this is the first instance.

    When another instance exists, optionally signal it to show its window and
    return False so this process can exit.
    """
    global single_instance_mutex, show_event
    single_instance_mutex = kernel32.CreateMutexW(
        None, False, r"Local\EpisodeTracker.SingleInstance")
    if not single_instance_mutex:
        return True
    if ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
        show_event = kernel32.CreateEventW(None, False, False, SHOW_EVENT_NAME)
        return True

    for _ in range(10):
        event = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, SHOW_EVENT_NAME)
        if event:
            if show_existing:
                kernel32.SetEvent(event)
            kernel32.CloseHandle(event)
            return False
        time.sleep(0.1)
    if show_existing:
        user32.MessageBoxW(
            None,
            "EpisodeTracker is already running. Use its system tray icon to open it.",
            APP_NAME,
            0x40,
        )
    return False


def find_potplayer_executable():
    executable_names = ("PotPlayerMini64.exe", "PotPlayerMini.exe")
    app_paths = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
    registry_roots = [
        (winreg.HKEY_CURRENT_USER, app_paths),
        (winreg.HKEY_LOCAL_MACHINE, app_paths),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"),
    ]

    for executable_name in executable_names:
        for hive, key_root in registry_roots:
            try:
                with winreg.OpenKey(hive, f"{key_root}\\{executable_name}") as key:
                    executable = winreg.QueryValue(key, None)
                if executable and Path(executable).is_file():
                    return Path(executable)
            except OSError:
                pass

    program_dirs = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
    ]
    for program_dir in program_dirs:
        for folder in ("DAUM\\PotPlayer", "PotPlayer"):
            for executable_name in executable_names:
                candidate = program_dir / folder / executable_name
                if candidate.is_file():
                    return candidate
    return None


def get_player_window():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True

        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, len(class_name))

        if class_name.value != "PotPlayer64":
            return True

        title_length = user32.GetWindowTextLengthW(hwnd)
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))

        if title_buffer.value and title_buffer.value != "PotPlayer":
            found.append((hwnd, title_buffer.value))

        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else (None, None)


def send_player_message(hwnd, command):
    if not hwnd:
        return None

    result = ctypes.c_size_t()
    success = user32.SendMessageTimeoutW(
        hwnd,
        WM_USER,
        command,
        0,
        SMTO_ABORTIFHUNG,
        1000,
        ctypes.byref(result)
    )

    return result.value if success else None


def parse_episode_range(filename):
    match = EPISODE_RE.search(filename)
    if not match:
        return None
    end = match.group("end")
    return (
        int(match.group("season")),
        int(match.group("episode")),
        int(end) if end else None,
    )


def parse_episode(filename):
    parsed = parse_episode_range(filename)
    return parsed[:2] if parsed else None


def episode_text(season, episode, title, include_season=True):
    if episode is None:
        return title
    match = EPISODE_RE.search(title)
    end = int(match.group("end")) if match and match.group("end") else None
    episode_part = f"E{episode:02}-E{end:02}" if end else f"E{episode:02}"
    if include_season and season is not None:
        return f"S{season:02}{episode_part}"
    return episode_part


def get_series_name(path):
    parent = path.parent
    if SEASON_FOLDER_RE.match(parent.name):
        return parent.parent.name
    return parent.name


def format_time(milliseconds):
    seconds = max(0, int(milliseconds // 1000))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02}:{seconds:02}"
    return f"{minutes:02}:{seconds:02}"


def fold_path(path, max_chars=24, max_lines=4):
    """Wrap a long Windows path at folder separators instead of mid-word."""
    parts = [part for part in re.split(r"(?<=\\)", str(path)) if part]
    lines = []
    current = ""
    for part in parts:
        while len(part) > max_chars:
            if current:
                lines.append(current)
                current = ""
            lines.append(part[:max_chars])
            part = part[max_chars:]
        if current and len(current) + len(part) > max_chars:
            lines.append(current)
            current = ""
        current += part
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max_chars - 1] + "\u2026"
    return "\n".join(lines)


def folder_label_text(path):
    return f"Media folder\n{fold_path(path)}"


_DATA_DIR = None


def app_data_dir():
    """Folder for the database, artwork cache and logs.

    Source checkouts keep everything beside ``core.py`` (portable, exactly as
    before).  A frozen PyInstaller build keeps app resources in its temporary
    bundle, so user data lives in a writable ``data`` folder beside the exe or,
    if that location is read-only (for example Program Files), in
    ``%LOCALAPPDATA%\\EpisodeTracker``.
    """
    global _DATA_DIR
    if _DATA_DIR is not None:
        return _DATA_DIR
    override = os.environ.get("EPISODETRACKER_DATA_DIR", "").strip()
    if override:
        _DATA_DIR = Path(override).expanduser()
        return _DATA_DIR
    if not getattr(sys, "frozen", False):
        _DATA_DIR = Path(__file__).resolve().parent
        return _DATA_DIR
    candidate = Path(sys.executable).resolve().parent / "data"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        probe = candidate / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / ".episodetracker"
        candidate = root / APP_NAME
        try:
            candidate.mkdir(parents=True, exist_ok=True)
        except OSError:
            candidate = Path.home() / ".episodetracker"
    _DATA_DIR = candidate
    return _DATA_DIR


LOGGER = logging.getLogger(APP_NAME)


def setup_logging():
    """Write errors and key events to a small rotating log next to the data."""
    if LOGGER.handlers:
        return LOGGER
    try:
        log_dir = app_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "episodetracker.log", maxBytes=512_000, backupCount=2,
            encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(message)s"))
        LOGGER.addHandler(handler)
        LOGGER.setLevel(logging.INFO)
        LOGGER.propagate = False
    except OSError:
        pass
    return LOGGER


def startup_command(script_path):
    target = Path(script_path).resolve()
    if getattr(sys, "frozen", False):
        return f'"{target}" --background'
    executable = Path(sys.executable)
    pythonw = executable.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else executable
    return f'"{runner}" "{target}" --background'


def set_startup_enabled(script_path, enabled):
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, startup_command(script_path))
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def is_startup_enabled(script_path):
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
        return (
            "--background" in value
            and str(Path(script_path).resolve()).casefold() in value.casefold()
        )
    except OSError:
        return False


# ---------- movie watchlist ----------

MOVIE_YEAR_RE = re.compile(r"\s*[\(\[]\s*((?:19|20)\d{2})\s*[\)\]]\s*$")


def normalize_title(value):
    """Fold case, accents and punctuation for forgiving title matching."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"['\u2019`]", "", text)
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def parse_movie_entry(line):
    """Split a watchlist line such as 'American History X (1998)'.

    Returns ``(display_title, year)``.  The display title is kept exactly as
    written (apart from the trailing bracketed year); spelling fixes only go
    into the separate poster-search query.
    """
    raw = str(line or "").strip()
    match = MOVIE_YEAR_RE.search(raw)
    if not match:
        return raw, None
    title = raw[:match.start()].strip() or raw
    return title, int(match.group(1))


# Curated poster hints for titles that are misspelled, abbreviated, or too
# generic to find the right artwork from the line alone.  Keys are
# normalize_title() of the display title.  Values:
#   query - cleaned title used for poster lookup (and for search matching)
#   year  - release year hint (optional)
#   tv    - TVmaze show name; used for TV series on the watchlist (Wikipedia
#           often only has a landscape title card for these)
#   page  - exact Wikipedia page, optionally prefixed with a language code
#           such as "fa:" or "ar:", or "file:" for a specific image file
#   url   - direct artwork URL when no Wikipedia page carries the poster
# Titles without an entry are resolved by a scored Wikipedia search.
MOVIE_CATALOG = {
    "1917": {"query": "1917", "year": 2019, "page": "id:1917 (film)"},
    "a seperation": {"query": "A Separation", "page": "A Separation"},
    "arcane": {"query": "Arcane", "tv": "Arcane"},
    "ali g": {"query": "Ali G Indahouse", "page": "Ali G Indahouse"},
    "all quiet on the western front": {
        "query": "All Quiet on the Western Front", "year": 2022,
        "page": "All Quiet on the Western Front (2022 film)"},
    "american history x": {
        "query": "American History X", "year": 1998, "page": "American History X"},
    "batman": {"query": "Batman", "year": 1989, "page": "Batman (1989 film)"},
    "batman christopher nolan triology": {
        "query": "The Dark Knight Trilogy", "page": "The Dark Knight"},
    "berserk": {"query": "Berserk", "page": "Berserk (manga)"},
    "blade runner 2049": {"query": "Blade Runner 2049", "page": "Blade Runner 2049"},
    "dont hug me im scared": {
        "query": "Don't Hug Me I'm Scared", "page": "Don't Hug Me I'm Scared"},
    "drive": {"query": "Drive", "year": 2011, "page": "Drive (2011 film)"},
    "el camino a breaking bad movie": {
        "query": "El Camino: A Breaking Bad Movie", "year": 2019,
        "page": "El Camino: A Breaking Bad Movie"},
    "fantastic mr fox": {
        "query": "Fantastic Mr. Fox", "page": "Fantastic Mr. Fox (film)"},
    "fear 1996": {"query": "Fear", "year": 1996, "page": "Fear (1996 film)"},
    "fight club": {"query": "Fight Club", "page": "Fight Club (film)"},
    "furiosa a mad max saga": {
        "query": "Furiosa: A Mad Max Saga", "year": 2024, "page": "Furiosa: A Mad Max Saga"},
    "godfather": {"query": "The Godfather", "year": 1972, "page": "The Godfather"},
    "guardiansofthegalaxy": {
        "query": "Guardians of the Galaxy", "year": 2014,
        "page": "Guardians of the Galaxy (film)"},
    "hangover": {"query": "The Hangover", "year": 2009, "page": "The Hangover"},
    "hobbit": {
        "query": "The Hobbit: An Unexpected Journey", "year": 2012,
        "page": "The Hobbit: An Unexpected Journey"},
    "home alone 1": {"query": "Home Alone", "year": 1990, "page": "Home Alone"},
    "howls moving castle": {
        "query": "Howl's Moving Castle", "page": "Howl's Moving Castle (film)"},
    "inside out": {"query": "Inside Out", "year": 2015, "page": "Inside Out (2015 film)"},
    "inside out 2": {"query": "Inside Out 2", "page": "Inside Out 2"},
    "interstellar": {"query": "Interstellar", "page": "Interstellar (film)"},
    "invincible": {"query": "Invincible", "tv": "Invincible"},
    "joker": {"query": "Joker", "year": 2019, "page": "Joker (2019 film)"},
    "kikis delivery service": {
        "query": "Kiki's Delivery Service", "page": "Kiki's Delivery Service"},
    "klaus": {"query": "Klaus", "page": "Klaus (film)"},
    "la femme nikita": {"query": "La Femme Nikita", "page": "La Femme Nikita (film)"},
    "la la land": {"query": "La La Land", "page": "La La Land"},
    "late night with devil": {
        "query": "Late Night with the Devil", "year": 2023,
        "page": "Late Night with the Devil"},
    "leon the professional": {
        "query": "Léon: The Professional", "year": 1994,
        "page": "Léon: The Professional"},
    "lord of war": {"query": "Lord of War", "page": "Lord of War"},
    "lost in translation": {
        "query": "Lost in Translation", "page": "Lost in Translation (film)"},
    "love death robots": {
        "query": "Love, Death & Robots", "tv": "Love, Death & Robots"},
    "matrix": {"query": "The Matrix", "year": 1999, "page": "The Matrix"},
    "memoir of snail": {
        "query": "Memoir of a Snail", "year": 2024, "page": "Memoir of a Snail"},
    "michael": {"query": "Michael", "year": 2026, "page": "Michael (2026 film)"},
    "micky 17": {"query": "Mickey 17", "year": 2025, "page": "Mickey 17"},
    "money heist": {
        "query": "Money Heist",
        "url": "https://upload.wikimedia.org/wikipedia/ar/3/35/"
               "La_casa_de_papel_part_5_arabic_poster.jpg"},
    "money heist the phenomenon": {
        "query": "Money Heist: The Phenomenon",
        "page": "Money Heist: The Phenomenon"},
    "my favourite cake": {"query": "My Favourite Cake", "page": "My Favourite Cake"},
    "napoleon": {
        "query": "Napoleon", "year": 2023, "page": "Napoleon (2023 film)"},
    "nausicaa of the valley of the wind": {
        "query": "Nausicaä of the Valley of the Wind",
        "page": "Nausicaä of the Valley of the Wind (film)"},
    "nosferato": {
        "query": "Nosferatu", "year": 2024, "page": "Nosferatu (2024 film)"},
    "one hundred years of solitude": {
        "query": "One Hundred Years of Solitude",
        "page": "One Hundred Years of Solitude (TV series)"},
    "oppenheimer": {"query": "Oppenheimer", "page": "Oppenheimer (film)"},
    "paris texas": {"query": "Paris, Texas", "page": "Paris, Texas (film)"},
    "paterson": {"query": "Paterson", "page": "Paterson (film)"},
    "penguin": {"query": "The Penguin", "tv": "The Penguin"},
    "perfect days": {"query": "Perfect Days", "page": "Perfect Days"},
    "phantom of the paradise": {
        "query": "Phantom of the Paradise", "page": "Phantom of the Paradise"},
    "pluribus": {
        "query": "Pluribus", "page": "file:Pluribus (TV series).jpg"},
    "posutoman burusu": {
        "query": "Postman Blues", "year": 1997, "page": "Postman Blues"},
    "princess mononoke": {
        "query": "Princess Mononoke", "page": "Princess Mononoke"},
    "resident of the middle floor": {
        "query": "Resident of the Middle Floor", "year": 2014,
        "page": "fa:ساکن طبقه وسط"},
    "rick and morty": {"query": "Rick & Morty", "tv": "Rick and Morty"},
    "se7en": {"query": "Se7en", "page": "Seven (1995 film)"},
    "shawshank redemption": {
        "query": "The Shawshank Redemption", "year": 1994,
        "page": "The Shawshank Redemption"},
    "spirited away": {
        "query": "Spirited Away", "year": 2001, "page": "Spirited Away"},
    "taxi driver": {
        "query": "Taxi Driver", "year": 1976, "page": "Taxi Driver (1976 film)"},
    "the amazing digital circus": {
        "query": "The Amazing Digital Circus", "page": "ar:السيرك الرقمي المدهش"},
    "the cow": {"query": "The Cow", "year": 1969, "page": "The Cow (1969 film)"},
    "the fast and the furious tokyo drift": {
        "query": "The Fast and the Furious: Tokyo Drift", "year": 2006,
        "page": "The Fast and the Furious: Tokyo Drift"},
    "the good the bad and the ugly": {
        "query": "The Good, the Bad and the Ugly", "year": 1966,
        "page": "The Good, the Bad and the Ugly"},
    "the killing of a sacred deer": {
        "query": "The Killing of a Sacred Deer",
        "page": "The Killing of a Sacred Deer"},
    "the lord of the rings": {
        "query": "The Lord of the Rings: The Fellowship of the Ring", "year": 2001,
        "page": "The Lord of the Rings: The Fellowship of the Ring"},
    "the maze runner": {
        "query": "The Maze Runner", "page": "The Maze Runner (film)"},
    "vinland saga": {"query": "Vinland Saga", "page": "Vinland Saga (manga)"},
    "wall e": {"query": "WALL-E", "page": "WALL-E"},
    "whiplash": {"query": "Whiplash", "year": 2014, "page": "Whiplash (2014 film)"},
    "zodiac": {"query": "Zodiac", "year": 2007, "page": "Zodiac (film)"},
}


def movie_lookup(title, year=None):
    """Return ``(search_query, year_hint, wikipedia_page, direct_url)``."""
    raw = str(title or "").strip()
    entry = MOVIE_CATALOG.get(normalize_title(raw))
    if entry:
        page = entry.get("page")
        if not page and entry.get("tv"):
            page = "tv:" + entry["tv"]
        return (
            entry.get("query") or raw,
            entry.get("year") or year,
            page,
            entry.get("url"),
        )
    return raw, year, None, None


class Database:
    def __init__(self, path):
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        fresh_install = self.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='movies'"
        ).fetchone() is None
        with self.connection:
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS episodes (
                    path TEXT PRIMARY KEY,
                    series TEXT NOT NULL,
                    season INTEGER,
                    episode INTEGER,
                    title TEXT NOT NULL,
                    position_ms INTEGER NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    watched INTEGER NOT NULL DEFAULT 0,
                    last_watched TEXT
                )
            """)
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS movies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    query TEXT NOT NULL DEFAULT '',
                    year INTEGER,
                    position INTEGER NOT NULL DEFAULT 0,
                    watched INTEGER NOT NULL DEFAULT 0,
                    watched_at TEXT
                )
            """)
            self.connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS movies_title_nocase
                ON movies(title COLLATE NOCASE)
            """)
            # Keep shelf rebuilds and episode lookups fast on large libraries.
            self.connection.execute("""
                CREATE INDEX IF NOT EXISTS episodes_series_order
                ON episodes(series, season, episode)
            """)
            self.connection.execute("""
                CREATE INDEX IF NOT EXISTS movies_position
                ON movies(position, id)
            """)
        if fresh_install:
            self._seed_watchlist()

    def _seed_watchlist(self):
        """Populate a brand-new install with the bundled movie watchlist."""
        try:
            source = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "watchlist.txt"
            if not source.is_file():
                source = Path(__file__).resolve().parent / "watchlist.txt"
            if not source.is_file():
                return
            lines = [
                line.strip()
                for line in source.read_text(encoding="utf-8-sig").splitlines()
                if line.strip()
            ]
            if lines:
                self.import_movies(lines)
        except OSError:
            pass

    def setting(self, key, default=None):
        with self.lock:
            row = self.connection.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        with self.lock, self.connection:
            self.connection.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value))
            )

    def upsert_episode(self, path, series, season, episode, title):
        self.upsert_episodes([(str(path), series, season, episode, title)])

    def upsert_episodes(self, entries):
        """Insert or refresh many indexed files in one transaction."""
        rows = list(entries)
        if not rows:
            return 0
        with self.lock, self.connection:
            self.connection.executemany("""
                INSERT INTO episodes(path,series,season,episode,title)
                VALUES(?,?,?,?,?)
                ON CONFLICT(path) DO UPDATE SET
                    series=excluded.series, season=excluded.season,
                    episode=excluded.episode, title=excluded.title
            """, rows)
        return len(rows)

    def all_episode_rows(self):
        """Every episode ordered for shelf building, in a single query."""
        with self.lock:
            return self.connection.execute(f"""
                SELECT * FROM episodes
                ORDER BY series COLLATE NOCASE, {TITLE_ORDER}
            """).fetchall()

    def save_progress(self, path, position, duration):
        watched = int(duration > 0 and position / duration >= 0.90)
        with self.lock, self.connection:
            self.connection.execute("""
                UPDATE episodes
                SET position_ms=?, duration_ms=?, watched=MAX(watched, ?), last_watched=?
                WHERE path=?
            """, (position, duration, watched, datetime.now().isoformat(timespec="seconds"), str(path)))

    def series_rows(self):
        with self.lock:
            return self.connection.execute("""
                SELECT series, COUNT(*) AS total,
                       SUM(watched) AS watched,
                       MAX(last_watched) AS last_watched
                FROM episodes GROUP BY series ORDER BY series COLLATE NOCASE
            """).fetchall()

    def series_state_signature(self):
        """Cheap fingerprint of everything the shelf depends on.

        Lets the UI skip rebuilding pages when the database has not changed
        (for example a 5-second progress tick that moved nothing visible).
        """
        with self.lock:
            rows = self.connection.execute("""
                SELECT series, COUNT(*) AS total, SUM(watched) AS watched,
                       COALESCE(MAX(last_watched), '') AS newest,
                       COALESCE(SUM(position_ms), 0) AS pos,
                       COALESCE(SUM(duration_ms), 0) AS dur,
                       COALESCE(SUM(COALESCE(season, 0) * 1000 + COALESCE(episode, 0)), 0) AS nums,
                       COALESCE(SUM(LENGTH(title)), 0) AS title_len
                FROM episodes GROUP BY series ORDER BY series COLLATE NOCASE
            """).fetchall()
        return tuple(
            (row["series"], row["total"], row["watched"], row["newest"],
             row["pos"], row["dur"], row["nums"], row["title_len"])
            for row in rows)

    def series_bundles(self):
        """Every episode row grouped by series, fetched in one ordered query."""
        rows = self.all_episode_rows()
        grouped = {}
        order = []
        for row in rows:
            name = row["series"]
            bucket = grouped.get(name)
            if bucket is None:
                bucket = []
                grouped[name] = bucket
                order.append(name)
            bucket.append(row)
        return [(name, grouped[name]) for name in order]

    def episode_rows(self, series):
        with self.lock:
            return self.connection.execute("""
                SELECT * FROM episodes WHERE series=?
                ORDER BY COALESCE(season,0), COALESCE(episode,0), title COLLATE NOCASE
            """, (series,)).fetchall()

    def season_rows(self, series):
        with self.lock:
            return self.connection.execute("""
                SELECT season, COUNT(*) AS total, SUM(watched) AS watched
                FROM episodes WHERE series=?
                GROUP BY season ORDER BY CASE WHEN season IS NULL THEN -1 ELSE season END
            """, (series,)).fetchall()

    def episode_rows_for_season(self, series, season):
        with self.lock:
            if season is None:
                return self.connection.execute("""
                    SELECT * FROM episodes WHERE series=? AND season IS NULL
                    ORDER BY title COLLATE NOCASE
                """, (series,)).fetchall()
            return self.connection.execute("""
                SELECT * FROM episodes WHERE series=? AND season=?
                ORDER BY COALESCE(episode,0), title COLLATE NOCASE
            """, (series, season)).fetchall()

    def continue_rows(self):
        with self.lock:
            return self.connection.execute("""
                SELECT e.* FROM episodes e
                WHERE e.watched=0 AND e.position_ms>0
                  AND NOT EXISTS (
                    SELECT 1 FROM episodes newer
                    WHERE newer.series=e.series
                      AND newer.watched=0 AND newer.position_ms>0
                      AND (COALESCE(newer.last_watched,'') > COALESCE(e.last_watched,'')
                        OR (COALESCE(newer.last_watched,'') = COALESCE(e.last_watched,'')
                            AND newer.path > e.path))
                  )
                ORDER BY e.last_watched DESC LIMIT 8
            """).fetchall()

    # ---------- movie watchlist ----------

    def movie_rows(self):
        with self.lock:
            return self.connection.execute(
                "SELECT * FROM movies ORDER BY position, id").fetchall()

    def movie_count(self):
        with self.lock:
            row = self.connection.execute(
                "SELECT COUNT(*) AS n FROM movies").fetchone()
        return int(row["n"] or 0)

    def episode_count(self):
        with self.lock:
            row = self.connection.execute(
                "SELECT COUNT(*) AS n FROM episodes").fetchone()
        return int(row["n"] or 0)

    def import_movies(self, lines):
        """Add watchlist lines (one title per line) in order.

        Existing titles keep their watched state, so importing the same list
        again never duplicates or resets entries.  Returns the number added.
        """
        added = 0
        with self.lock, self.connection:
            row = self.connection.execute(
                "SELECT COALESCE(MAX(position), -1) AS p FROM movies").fetchone()
            position = int(row["p"])
            for line in lines:
                title, year = parse_movie_entry(line)
                if not title:
                    continue
                position += 1
                query, hint_year, _page, _url = movie_lookup(title, year)
                cursor = self.connection.execute(
                    "INSERT OR IGNORE INTO movies(title, query, year, position) "
                    "VALUES(?,?,?,?)", (title, query, hint_year, position))
                added += cursor.rowcount
        return added

    def set_movie_watched(self, movie_id, watched):
        stamp = (datetime.now().isoformat(timespec="seconds")
                 if watched else None)
        with self.lock, self.connection:
            self.connection.execute(
                "UPDATE movies SET watched=?, watched_at=? WHERE id=?",
                (1 if watched else 0, stamp, int(movie_id)))

    def close(self):
        self.connection.close()
