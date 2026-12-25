import ctypes
import os
import queue
import re
import sqlite3
import subprocess
import threading
import sys
import winreg
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from ctypes import wintypes
from tkinter import filedialog, messagebox

try:
    import pystray
    from PIL import Image, ImageDraw
except ImportError:
    raise SystemExit("Tray support is missing. Install dependencies with: python -m pip install -r requirements.txt")

try:
    import customtkinter as ctk
except ImportError:
    raise SystemExit("CustomTkinter is missing. Install it with: python -m pip install customtkinter")

APP_NAME = "EpisodeTracker"
VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg", ".ts"}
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


class Database:
    def __init__(self, path):
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.lock = threading.Lock()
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
        with self.lock, self.connection:
            self.connection.execute("""
                INSERT INTO episodes(path,series,season,episode,title)
                VALUES(?,?,?,?,?)
                ON CONFLICT(path) DO UPDATE SET
                    series=excluded.series, season=excluded.season,
                    episode=excluded.episode, title=excluded.title
            """, (str(path), series, season, episode, title))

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

    def close(self):
        self.connection.close()


def startup_command():
    executable = Path(sys.executable)
    pythonw = executable.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else executable
    return f'"{runner}" "{Path(__file__).resolve()}" --background'


def set_startup_enabled(enabled):
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass


def is_startup_enabled():
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
        return "--background" in value and str(Path(__file__).resolve()).casefold() in value.casefold()
    except OSError:
        return False


def make_tray_image():
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((5, 5, 59, 59), radius=12, fill=(31, 115, 178, 255))
    draw.rounded_rectangle((15, 13, 49, 51), radius=4, outline=(255, 255, 255, 255), width=3)
    draw.line((22, 23, 42, 23), fill=(255, 255, 255, 255), width=3)
    draw.line((22, 31, 42, 31), fill=(255, 255, 255, 255), width=3)
    draw.line((22, 39, 36, 39), fill=(255, 255, 255, 255), width=3)
    return image


class EpisodeTracker(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("EpisodeTracker")
        self.geometry("1050x700")
        self.minsize(850, 560)
        icon_path = Path(__file__).with_name("episodetracker.ico")
        if icon_path.is_file():
            try:
                self.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

        self.db = Database(Path(__file__).with_name("episodetracker.db"))
        self.root_folder = self.db.setting("media_root", r"C:\Users\tajpr\Downloads\Movie")
        self.current_path = None
        self.last_position = None
        self.last_duration = None
        self.last_saved_at = 0.0
        self.monitor_running = True
        self.selected_series = None
        self.view_scroll = None
        self.tray_icon = None
        self.tray_thread = None
        self.monitor_thread = None
        self.show_wait_thread = None
        self.ui_queue = queue.Queue()
        self.exiting = False
        self.startup_var = tk.BooleanVar(value=is_startup_enabled())

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(self.sidebar, text="EpisodeTracker", font=ctk.CTkFont(size=22, weight="bold")).grid(
            row=0, column=0, padx=20, pady=(26, 4), sticky="w")
        ctk.CTkLabel(self.sidebar, text="Your watch progress", text_color="gray").grid(
            row=1, column=0, padx=20, pady=(0, 24), sticky="w")
        ctk.CTkButton(self.sidebar, text="Dashboard", command=self.show_dashboard).grid(
            row=2, column=0, padx=16, pady=6, sticky="ew")
        ctk.CTkButton(self.sidebar, text="Library", command=self.show_library).grid(
            row=3, column=0, padx=16, pady=6, sticky="ew")
        ctk.CTkButton(self.sidebar, text="Choose media folder", command=self.choose_folder,
                      fg_color="transparent", border_width=1).grid(
            row=4, column=0, padx=16, pady=6, sticky="ew")
        ctk.CTkCheckBox(self.sidebar, text="Start with Windows",
                        variable=self.startup_var, command=self.toggle_startup).grid(
            row=5, column=0, padx=16, pady=(12, 6), sticky="w")
        self.folder_label = ctk.CTkLabel(self.sidebar, text=folder_label_text(self.root_folder),
                                         wraplength=176, justify="left", anchor="w",
                                         text_color="gray")
        self.folder_label.grid(row=6, column=0, padx=16, pady=18, sticky="sw")

        self.content = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=28, pady=24)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(1, weight=1)

        self.header = ctk.CTkLabel(self.content, text="Dashboard",
                                   font=ctk.CTkFont(size=30, weight="bold"))
        self.header.grid(row=0, column=0, sticky="w", pady=(0, 20))
        self.body = ctk.CTkFrame(self.content, fg_color="transparent")
        self.body.grid(row=1, column=0, sticky="nsew")
        self.body.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(self.content, text="Monitoring PotPlayer",
                                         text_color="gray")
        self.status_label.grid(row=3, column=0, sticky="w", pady=(16, 0))

        self.show_dashboard()
        self.scan_library()
        self.monitor_thread = threading.Thread(target=self.monitor_loop, daemon=True)
        self.monitor_thread.start()
        self.show_wait_thread = threading.Thread(target=self.wait_for_show_signal, daemon=True)
        self.show_wait_thread.start()
        self.after(200, self.process_events)
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.start_tray_icon()
        if "--background" in sys.argv:
            self.after(500, self.withdraw)

    def clear_body(self):
        for widget in self.body.winfo_children():
            widget.destroy()

    def begin_scroll_view(self):
        self.clear_body()
        for row in range(4):
            self.body.grid_rowconfigure(row, weight=0)
        scroll = ctk.CTkScrollableFrame(self.body, fg_color="transparent", corner_radius=0)
        scroll.grid(row=0, column=0, sticky="nsew")
        self.body.grid_rowconfigure(0, weight=1)
        scroll.grid_columnconfigure(0, weight=1)
        self.view_scroll = scroll
        return scroll

    def current_scroll(self):
        try:
            return self.view_scroll._parent_canvas.yview()[0]
        except Exception:
            return 0.0

    def restore_scroll(self, fraction):
        try:
            self.view_scroll._parent_canvas.yview_moveto(fraction)
        except Exception:
            pass

    def show_dashboard(self):
        self.selected_series = None
        self.header.configure(text="Dashboard")
        view = self.begin_scroll_view()
        ctk.CTkLabel(view, text="Continue watching",
                     font=ctk.CTkFont(size=20, weight="bold")).grid(row=0, column=0, sticky="w", pady=(0, 10))
        rows = self.db.continue_rows()
        next_row = 1
        if not rows:
            ctk.CTkLabel(view, text="Nothing in progress yet. Play an episode in PotPlayer.",
                         text_color="gray").grid(row=1, column=0, sticky="w", pady=(0, 24))
            next_row = 2
        else:
            for index, row in enumerate(rows, start=1):
                card = ctk.CTkFrame(view)
                card.grid(row=index, column=0, sticky="ew", pady=5)
                card.grid_columnconfigure(0, weight=1)
                ctk.CTkLabel(card, text=row["series"], font=ctk.CTkFont(size=16, weight="bold")).grid(
                    row=0, column=0, padx=14, pady=(10, 0), sticky="w")
                label = episode_text(row["season"], row["episode"], row["title"])
                ctk.CTkLabel(card, text=f"{label}  ·  {format_time(row['position_ms'])} / {format_time(row['duration_ms'])}",
                             text_color="gray").grid(row=1, column=0, padx=14, pady=(2, 10), sticky="w")
                ctk.CTkButton(card, text="Play / Resume", width=120,
                              command=lambda item=dict(row): self.play_episode(item)).grid(
                    row=0, column=1, padx=12, pady=(10, 3))
                ctk.CTkButton(card, text="Show series", width=120,
                              command=lambda name=row["series"]: self.show_series(name)).grid(
                    row=1, column=1, padx=12, pady=(3, 10))
            next_row = len(rows) + 1
        ctk.CTkLabel(view, text="Your library",
                     font=ctk.CTkFont(size=20, weight="bold")).grid(
            row=next_row, column=0, sticky="w", pady=(24, 10))
        series = self.db.series_rows()
        ctk.CTkLabel(view, text=f"{len(series)} series · {sum(r['total'] for r in series)} episodes indexed",
                     text_color="gray").grid(row=next_row + 1, column=0, sticky="w")

    def show_library(self):
        self.selected_series = None
        self.header.configure(text="Library")
        view = self.begin_scroll_view()
        rows = self.db.series_rows()
        if not rows:
            ctk.CTkLabel(view, text="No episodes found. Choose your media folder and scan again.",
                         text_color="gray").grid(row=0, column=0, sticky="w")
            ctk.CTkButton(view, text="Scan library", command=self.scan_library).grid(row=1, column=0, pady=12, sticky="w")
            return
        for index, row in enumerate(rows):
            card = ctk.CTkFrame(view)
            card.grid(row=index, column=0, sticky="ew", pady=5)
            card.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(card, text=row["series"], font=ctk.CTkFont(size=17, weight="bold")).grid(
                row=0, column=0, padx=14, pady=(10, 0), sticky="w")
            ctk.CTkLabel(card, text=f"{row['watched'] or 0} / {row['total']} episodes watched",
                         text_color="gray").grid(row=1, column=0, padx=14, pady=(2, 10), sticky="w")
            ctk.CTkButton(card, text="Open", width=90,
                          command=lambda name=row["series"]: self.show_series(name)).grid(
                row=0, column=1, rowspan=2, padx=12, pady=10)
        ctk.CTkButton(view, text="Rescan folder", command=self.scan_library).grid(
            row=len(rows), column=0, sticky="w", pady=14)

    def show_series(self, series):
        self.selected_series = series
        self.header.configure(text=series)
        view = self.begin_scroll_view()
        ctk.CTkButton(view, text="← Back to library", width=140,
                      command=self.show_library).grid(row=0, column=0, sticky="w", pady=(0, 12))
        seasons = self.db.season_rows(series)
        if not seasons:
            ctk.CTkLabel(view, text="No seasons found.", text_color="gray").grid(
                row=1, column=0, sticky="w")
            return
        ctk.CTkLabel(view, text="Seasons", font=ctk.CTkFont(size=20, weight="bold")).grid(
            row=1, column=0, sticky="w", pady=(4, 10))
        for index, row in enumerate(seasons, start=2):
            season = row["season"]
            season_name = f"Season {season}" if season is not None else "Specials / Unsorted"
            card = ctk.CTkFrame(view)
            card.grid(row=index, column=0, sticky="ew", pady=5)
            card.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(card, text=season_name, font=ctk.CTkFont(size=16, weight="bold")).grid(
                row=0, column=0, padx=14, pady=(10, 0), sticky="w")
            ctk.CTkLabel(card, text=f"{row['watched'] or 0} / {row['total']} episodes watched",
                         text_color="gray").grid(row=1, column=0, padx=14, pady=(2, 10), sticky="w")
            ctk.CTkButton(card, text="Open", width=90,
                          command=lambda value=season: self.show_season(series, value)).grid(
                row=0, column=1, rowspan=2, padx=12, pady=10)


    def show_season(self, series, season):
        self.selected_series = series
        season_name = f"Season {season}" if season is not None else "Specials / Unsorted"
        self.header.configure(text=f"{series} · {season_name}")
        self.clear_body()
        for row_index in range(4):
            self.body.grid_rowconfigure(row_index, weight=0)
        self.body.grid_rowconfigure(2, weight=1)
        ctk.CTkButton(self.body, text="← Back to seasons", width=140,
                      command=lambda: self.show_series(series)).grid(
            row=0, column=0, sticky="w", pady=(0, 12))
        rows = self.db.episode_rows_for_season(series, season)
        ctk.CTkLabel(self.body, text=f"{season_name} · {len(rows)} episodes",
                     font=ctk.CTkFont(size=19, weight="bold")).grid(
            row=1, column=0, sticky="w", pady=(0, 10))

        episode_list = ctk.CTkScrollableFrame(self.body, corner_radius=8)
        episode_list.grid(row=2, column=0, sticky="nsew")
        episode_list.grid_columnconfigure(0, weight=1)
        self.view_scroll = episode_list

        for index, row in enumerate(rows):
            card = ctk.CTkFrame(episode_list)
            card.grid(row=index, column=0, sticky="ew", pady=4, padx=2)
            card.grid_columnconfigure(0, weight=1)
            label = episode_text(None, row["episode"], row["title"], include_season=False)
            state = "Watched" if row["watched"] else (
                f"Resume at {format_time(row['position_ms'])}" if row["position_ms"] else "Not watched")
            ctk.CTkLabel(card, text=f"{label}  ·  {state}").grid(
                row=0, column=0, padx=12, pady=10, sticky="w")
            ctk.CTkButton(card, text="Play / Resume", width=125,
                          command=lambda item=dict(row): self.play_episode(item)).grid(
                row=0, column=1, padx=8, pady=8)
            if row["watched"]:
                ctk.CTkButton(card, text="Mark unwatched", width=125,
                              command=lambda p=row["path"], s=series, n=season: self.set_watched_in_season(p, False, s, n)).grid(
                    row=0, column=2, padx=8, pady=8)
            else:
                ctk.CTkButton(card, text="Mark watched", width=125,
                              command=lambda p=row["path"], s=series, n=season: self.set_watched_in_season(p, True, s, n)).grid(
                    row=0, column=2, padx=8, pady=8)

    def play_episode(self, episode):
        media_path = Path(episode["path"])
        if not media_path.is_file():
            messagebox.showerror("Episode not found", f"This video file could not be found:\n{media_path}")
            return

        executable = None
        saved_player = self.db.setting("potplayer_path")
        if saved_player and Path(saved_player).is_file():
            executable = Path(saved_player)
        if executable is None:
            executable = find_potplayer_executable()
        if executable is None:
            selected = filedialog.askopenfilename(
                title="Locate PotPlayer",
                filetypes=[("PotPlayer executable", "PotPlayerMini64.exe PotPlayerMini.exe"), ("Executable files", "*.exe")]
            )
            if not selected:
                return
            executable = Path(selected)
            if executable.name.casefold() not in {"potplayermini64.exe", "potplayermini.exe", "potplayermini32.exe"}:
                messagebox.showerror("Invalid player", "Please select PotPlayerMini64.exe or PotPlayerMini.exe.")
                return
            self.db.set_setting("potplayer_path", executable)

        position_ms = 0 if episode["watched"] else (episode["position_ms"] or 0)
        position_seconds = max(0, int(position_ms) // 1000)
        try:
            subprocess.Popen([
                str(executable),
                str(media_path),
                f"/seek={position_seconds}",
                "/current"
            ], close_fds=True)
        except OSError as error:
            messagebox.showerror("Could not launch PotPlayer", str(error))

    def set_watched_in_season(self, path, watched, series, season):
        offset = self.current_scroll()
        with self.db.lock, self.db.connection:
            if watched:
                self.db.connection.execute("UPDATE episodes SET watched=1 WHERE path=?", (path,))
            else:
                self.db.connection.execute("UPDATE episodes SET watched=0, position_ms=0 WHERE path=?", (path,))
        self.show_season(series, season)
        self.after_idle(lambda: self.restore_scroll(offset))

    def set_watched(self, path, watched):
        with self.db.lock, self.db.connection:
            self.db.connection.execute("UPDATE episodes SET watched=? WHERE path=?", (int(watched), path))
        if self.selected_series:
            self.show_series(self.selected_series)

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.root_folder)
        if folder:
            previous = self.root_folder
            self.root_folder = folder
            self.selected_series = None
            self.db.set_setting("media_root", folder)
            self.folder_label.configure(text=folder_label_text(folder))
            if os.path.normcase(folder) != os.path.normcase(previous):
                self.remove_episodes_outside(folder)
            self.scan_library()
            self.show_library()

    def remove_episodes_outside(self, root):
        root_prefix = os.path.normcase(os.path.abspath(root)).rstrip("\\/") + os.sep
        with self.db.lock, self.db.connection:
            rows = self.db.connection.execute("SELECT path FROM episodes").fetchall()
            stale = [
                row["path"] for row in rows
                if not os.path.normcase(os.path.abspath(row["path"])).startswith(root_prefix)
            ]
            if stale:
                self.db.connection.executemany(
                    "DELETE FROM episodes WHERE path=?", [(path,) for path in stale])

    def scan_library(self):
        root = Path(self.root_folder)
        if not root.exists():
            self.status_label.configure(text=f"Media folder not found: {root}")
            if "--background" not in sys.argv:
                messagebox.showwarning("Folder not found", f"The selected folder does not exist:\n{root}")
            return
        count = 0
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            parsed = parse_episode(path.name)
            season, episode = parsed if parsed else (None, None)
            self.db.upsert_episode(path, get_series_name(path), season, episode, path.stem)
            count += 1
        self.status_label.configure(text=f"Indexed {count} video files · PotPlayer monitoring is active")
        if self.selected_series:
            self.show_series(self.selected_series)
        elif self.header.cget("text") == "Library":
            self.show_library()
        else:
            self.show_dashboard()

    def wait_for_show_signal(self):
        while self.monitor_running and show_event:
            if kernel32.WaitForSingleObject(show_event, 500) == 0:
                self.ui_queue.put(("show", None))

    def process_events(self):
        while True:
            try:
                event, value = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            if event == "status":
                self.status_label.configure(text=value)
            elif event == "refresh":
                self.refresh_visible()
            elif event == "show":
                self.show_window()
            elif event == "exit":
                self.exit_application()
                return
        if self.monitor_running:
            self.after(200, self.process_events)

    def finalize_progress(self):
        if self.current_path and self.last_position is not None:
            self.db.save_progress(self.current_path, self.last_position, self.last_duration or 0)
            self.ui_queue.put(("refresh", None))
        self.current_path = None
        self.last_position = None
        self.last_duration = None

    def monitor_loop(self):
        while self.monitor_running:
            try:
                hwnd, title = get_player_window()

                if not hwnd or not title:
                    self.finalize_progress()
                    self.ui_queue.put(("status", "PotPlayer not detected · Open an episode to track progress"))
                    time.sleep(1)
                    continue

                title = re.sub(r"\s+-\s+PotPlayer.*$", "", title, flags=re.IGNORECASE).strip()
                path = self.find_path_by_title(title)

                status = send_player_message(hwnd, POT_GET_STATUS)
                position = send_player_message(hwnd, POT_GET_POSITION)
                duration = send_player_message(hwnd, POT_GET_DURATION)

                status_names = {0: "Stopped", -1: "Stopped", 1: "Paused", 2: "Playing"}
                status_text = status_names.get(status, f"Unknown status ({status})")

                if not path:
                    self.ui_queue.put(("status", f"PotPlayer detected · File not in library: {title}"))
                    time.sleep(1)
                    continue

                if status not in (1, 2) or position is None or duration is None:
                    if status in (0, -1):
                        self.finalize_progress()
                    self.ui_queue.put(("status", f"PotPlayer detected · {status_text}"))
                    time.sleep(1)
                    continue

                now = time.monotonic()
                changed_file = path != self.current_path
                if changed_file:
                    self.finalize_progress()
                    self.current_path = path
                    self.last_saved_at = 0.0
                self.last_position = position
                self.last_duration = duration

                self.ui_queue.put((
                    "status",
                    f"PotPlayer · {status_text} · {Path(path).name} · "
                    f"{format_time(position)} / {format_time(duration)}",
                ))

                if changed_file or now - self.last_saved_at >= 5:
                    self.db.save_progress(path, position, duration)
                    self.last_saved_at = now
                    self.ui_queue.put(("refresh", None))

                time.sleep(1)

            except Exception as error:
                self.ui_queue.put(("status", f"Monitor error: {error}"))
                time.sleep(2)

    def find_path_by_title(self, title):
        with self.db.lock:
            rows = self.db.connection.execute("SELECT path,title FROM episodes").fetchall()
        wanted = Path(title).name.casefold()
        for row in rows:
            if Path(row["path"]).name.casefold() == wanted or (row["title"] + Path(row["path"]).suffix).casefold() == wanted:
                return row["path"]
        return None

    def refresh_visible(self):
        if self.state() == "withdrawn":
            return
        title = self.header.cget("text")
        if title == "Dashboard":
            offset = self.current_scroll()
            self.show_dashboard()
            self.after_idle(lambda: self.restore_scroll_if_view("Dashboard", offset))
        elif title == "Library":
            offset = self.current_scroll()
            self.show_library()
            self.after_idle(lambda: self.restore_scroll_if_view("Library", offset))

    def restore_scroll_if_view(self, title, fraction):
        if self.header.cget("text") == title:
            self.restore_scroll(fraction)

    def toggle_startup(self):
        try:
            set_startup_enabled(self.startup_var.get())
        except OSError as error:
            self.startup_var.set(not self.startup_var.get())
            messagebox.showerror("Startup setting", f"Could not update Windows startup setting:\n{error}")

    def start_tray_icon(self):
        menu = pystray.Menu(
            pystray.MenuItem("Open EpisodeTracker", self.tray_open, default=True),
            pystray.MenuItem("Exit", self.tray_exit)
        )
        self.tray_icon = pystray.Icon(
            APP_NAME,
            make_tray_image(),
            "EpisodeTracker - running in the background",
            menu,
            on_activate=self.tray_open
        )
        self.tray_thread = threading.Thread(target=self.tray_icon.run, daemon=True)
        self.tray_thread.start()
        if "--background" in sys.argv:
            self.after(2000, self.notify_tray_running)

    def notify_tray_running(self):
        if self.exiting:
            return
        try:
            self.tray_icon.notify(
                "EpisodeTracker is running in the system tray. Click its icon to open it.",
                APP_NAME,
            )
        except Exception:
            pass

    def tray_open(self, icon=None, item=None):
        if not self.exiting:
            self.ui_queue.put(("show", None))

    def show_window(self):
        self.deiconify()
        self.state("normal")
        self.lift()
        self.focus_force()
        self.refresh_visible()

    def hide_to_tray(self):
        self.withdraw()

    def tray_exit(self, icon=None, item=None):
        if self.exiting:
            return
        self.exiting = True
        self.ui_queue.put(("exit", None))

    def exit_application(self):
        self.monitor_running = False
        if self.monitor_thread and self.monitor_thread.is_alive():
            self.monitor_thread.join(timeout=2)
        if self.show_wait_thread and self.show_wait_thread.is_alive():
            self.show_wait_thread.join(timeout=1)
        if self.tray_icon:
            self.tray_icon.stop()
        self.db.close()
        self.destroy()


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("EpisodeTracker currently supports Windows only.")
    if not setup_single_instance(show_existing="--background" not in sys.argv):
        raise SystemExit(0)
    app = EpisodeTracker()
    app.mainloop()
