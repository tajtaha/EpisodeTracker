"""Artwork cache for EpisodeTracker.

- Show posters and backdrops come from the TVmaze API (no API key required).
- Movie watchlist posters come from Wikipedia (page images and image files,
  with a few curated language editions for posters English Wikipedia lacks).
  Lookups are paced and retried so the free API is treated gently.
- Episode thumbnails are extracted from the local video files with ffmpeg.
- Everything is cached on disk beside the app. Poster downloads and local
  thumbnail extraction run on separate background workers, so slow network
  calls can never hold up the local thumbnails (and vice versa).
- Missing artwork falls back to generated gradient placeholders in the UI.
"""

import hashlib
import json
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap

import core

ARTWORK_DIR = core.app_data_dir() / "artwork"
POSTER_DIR = ARTWORK_DIR / "posters"
BACKDROP_DIR = ARTWORK_DIR / "backdrops"
FRAME_DIR = ARTWORK_DIR / "frames"
MOVIE_POSTER_DIR = ARTWORK_DIR / "movie_posters"
META_DIR = ARTWORK_DIR / "meta"
# Display-sized copies of oversized source artwork (Wikimedia originals can
# be 2000x3000 or larger). Cards only need ~250-400 px, so decoding the huge
# source on every first paint is wasted work. Originals stay untouched.
OPTIMIZED_DIR = ARTWORK_DIR / "optimized"
OPTIMIZED_MAX_WIDTH = {"movie": 720, "poster": 720, "backdrop": 1920}
OPTIMIZED_QUALITY = 88
USER_AGENT = "EpisodeTracker/1.1 (personal local media tracker)"

NETWORK_RETRY_SECONDS = 300
WIKI_RETRY_SECONDS = 120
WIKI_API = "/w/api.php"
WIKI_PAGE_SIZE = 600
WIKI_MIN_INTERVAL = 1.0
WIKI_IMAGE_INTERVAL = 1.2
WIKI_MAX_ATTEMPTS = 5
WIKI_RETRY_SLEEPS = (4.0, 8.0, 14.0, 22.0)
WIKI_LANGS = {"fa", "ar", "id", "tr"}
WIKI_SKIP_QUALIFIERS = {
    "soundtrack", "album", "song", "single", "novel", "book", "video game",
    "character", "comics", "comic", "manga", "franchise", "disambiguation",
    "film series", "awards", "list", "list of",
}


class TransientArtworkError(Exception):
    """A throttled or unreachable server; the same request may work later."""


def _digest(value):
    return hashlib.sha1(str(value).casefold().encode("utf-8")).hexdigest()


def _is_wikimedia(url):
    host = (urllib.parse.urlparse(url).hostname or "").casefold()
    return host.endswith("wikimedia.org") or host.endswith("wikipedia.org")


def _retry_delay(error, attempt):
    """Seconds to wait before retrying a throttled request."""
    retry_after = None
    headers = getattr(error, "headers", None)
    if headers is not None:
        try:
            retry_after = float(headers.get("Retry-After"))
        except (TypeError, ValueError):
            retry_after = None
    base = WIKI_RETRY_SLEEPS[min(attempt, len(WIKI_RETRY_SLEEPS) - 1)]
    return max(base, retry_after) if retry_after else base


def _system_proxy():
    """Return the Windows Internet Settings proxy, if one is configured.

    Many Windows machines run a local proxy (for example 127.0.0.1:10808).
    PowerShell uses it automatically, but Python's urllib does not, so read
    the setting and apply it explicitly.
    """
    try:
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            enabled = winreg.QueryValueEx(key, "ProxyEnable")[0]
            server = winreg.QueryValueEx(key, "ProxyServer")[0]
    except (OSError, ImportError):
        return None
    if not enabled or not server:
        return None
    server = str(server).strip()
    if "=" in server:
        parts = {}
        for item in server.split(";"):
            if "=" in item:
                name, value = item.split("=", 1)
                parts[name.strip().lower()] = value.strip()
        server = parts.get("https") or parts.get("http") or ""
    if not server:
        return None
    if not server.startswith(("http://", "https://")):
        server = "http://" + server
    return server


class ArtworkService:
    """Background loader for posters, backdrops and episode frames."""

    def __init__(self, notify):
        for folder in (POSTER_DIR, BACKDROP_DIR, FRAME_DIR, MOVIE_POSTER_DIR,
                       META_DIR, OPTIMIZED_DIR):
            folder.mkdir(parents=True, exist_ok=True)
        self.notify = notify
        self.ffmpeg = shutil.which("ffmpeg")
        self._frame_queue = queue.Queue()
        self._net_queue = queue.Queue()
        self._scale_queue = queue.Queue()
        self._pending = set()
        self._done = set()
        self._lock = threading.Lock()
        self._pixmaps = OrderedDict()
        self._scaled = OrderedDict()
        self._scale_lock = threading.Lock()
        self._scale_pending = set()
        self._scale_failed = set()
        self._scale_ready = OrderedDict()
        self._optimize_lock = threading.Lock()
        self._network_down_until = 0.0
        self._wiki_down_until = 0.0
        self._wiki_next_at = 0.0
        self._image_next_at = 0.0

        proxy = _system_proxy()
        if proxy:
            self._opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        else:
            self._opener = urllib.request.build_opener()

        self._frame_worker = threading.Thread(
            target=self._run, args=(self._frame_queue,), daemon=True)
        self._net_worker = threading.Thread(
            target=self._run, args=(self._net_queue,), daemon=True)
        self._scale_worker = threading.Thread(
            target=self._run_scales, daemon=True)
        self._optimizer_worker = threading.Thread(
            target=self._optimize_existing, daemon=True)
        self._frame_worker.start()
        self._net_worker.start()
        self._scale_worker.start()
        self._optimizer_worker.start()

    # ---------- cache keys ----------

    @staticmethod
    def poster_key(series):
        return "poster:" + _digest(series)

    @staticmethod
    def backdrop_key(series):
        return "backdrop:" + _digest(series)

    @staticmethod
    def frame_key(path):
        return "frame:" + _digest(Path(path))

    @staticmethod
    def movie_key(title):
        return "movie:" + _digest(title)

    @staticmethod
    def _path_for(key):
        kind, digest = key.split(":", 1)
        folder = {"poster": POSTER_DIR, "backdrop": BACKDROP_DIR,
                  "frame": FRAME_DIR, "movie": MOVIE_POSTER_DIR}.get(kind)
        if folder is None:
            return None
        return folder / f"{digest}.jpg"

    @staticmethod
    def _optimized_path_for(key):
        kind, digest = key.split(":", 1)
        if kind not in OPTIMIZED_MAX_WIDTH:
            return None
        return OPTIMIZED_DIR / f"{kind}-{digest}.jpg"

    def _available(self, key):
        path = self._path_for(key)
        try:
            return bool(path and path.is_file() and path.stat().st_size >= 1000)
        except OSError:
            return False

    # ---------- disk optimization ----------

    def _ensure_optimized(self, key):
        """Create (or reuse) a display-sized copy of oversized cache art."""
        limit = OPTIMIZED_MAX_WIDTH.get(key.split(":", 1)[0])
        if not limit:
            return None
        source = self._path_for(key)
        optimized = self._optimized_path_for(key)
        if source is None or optimized is None or not source.is_file():
            return None
        try:
            if source.stat().st_size < 1000:
                return None
            if (optimized.is_file() and optimized.stat().st_size >= 1000
                    and optimized.stat().st_mtime >= source.stat().st_mtime):
                return optimized
        except OSError:
            return None
        with self._optimize_lock:
            try:
                if (optimized.is_file() and optimized.stat().st_size >= 1000
                        and optimized.stat().st_mtime >= source.stat().st_mtime):
                    return optimized
            except OSError:
                pass
            max_height = int(limit * 1.7)
            reader = QImageReader(str(source))
            reader.setAutoTransform(True)
            size = reader.size()
            if not size.isValid() or size.width() < 1 or size.height() < 1:
                return None
            if size.width() <= limit and size.height() <= max_height:
                return None
            scale = min(limit / size.width(), max_height / size.height(), 1.0)
            target = QSize(
                max(1, int(round(size.width() * scale))),
                max(1, int(round(size.height() * scale))),
            )
            reader.setScaledSize(target)
            image = reader.read()
            if image.isNull():
                return None
            if image.width() > limit or image.height() > max_height:
                image = image.scaled(
                    limit, max_height, Qt.KeepAspectRatio,
                    Qt.SmoothTransformation)
            temporary = optimized.with_name(
                f"{optimized.stem}.{threading.get_ident()}.tmp.jpg")
            try:
                if not image.save(str(temporary), "JPG", OPTIMIZED_QUALITY):
                    temporary.unlink(missing_ok=True)
                    return None
                temporary.replace(optimized)
            except OSError:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
                return None
            return optimized

    def _optimize_existing(self):
        """One-time background pass for artwork cached by older versions."""
        for kind, folder in (("movie", MOVIE_POSTER_DIR),
                             ("poster", POSTER_DIR),
                             ("backdrop", BACKDROP_DIR)):
            try:
                paths = sorted(folder.glob("*.jpg"))
            except OSError:
                continue
            for path in paths:
                if not path.is_file():
                    continue
                try:
                    self._ensure_optimized(f"{kind}:{path.stem}")
                except Exception:  # noqa: BLE001
                    continue

    def _best_read_path(self, key):
        optimized = self._optimized_path_for(key)
        if optimized is not None:
            try:
                source = self._path_for(key)
                if (optimized.is_file() and source is not None
                        and optimized.stat().st_size >= 1000
                        and optimized.stat().st_mtime >= source.stat().st_mtime):
                    return optimized
            except OSError:
                pass
        return self._path_for(key)

    # ---------- scaled images ----------

    SOURCE_CACHE_LIMIT = 32
    SCALED_CACHE_LIMIT = 512
    READY_SCALE_LIMIT = 64

    def pixmap(self, key):
        """Return the decoded source image for ``key`` (small LRU cache)."""
        if not key:
            return None
        cached = self._pixmaps.get(key)
        if cached is not None:
            self._pixmaps.move_to_end(key)
            return cached
        path = self._path_for(key)
        if path is None or not path.is_file() or path.stat().st_size < 1000:
            return None
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            return None
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            return None
        self._pixmaps[key] = pixmap
        while len(self._pixmaps) > self.SOURCE_CACHE_LIMIT:
            self._pixmaps.popitem(last=False)
        return pixmap

    @staticmethod
    def _cover_image(image, pixel_w, pixel_h):
        scaled = image.scaled(
            pixel_w, pixel_h, Qt.KeepAspectRatioByExpanding,
            Qt.SmoothTransformation)
        if scaled.isNull():
            return None
        if scaled.width() > pixel_w or scaled.height() > pixel_h:
            x = max(0, (scaled.width() - pixel_w) // 2)
            y = max(0, (scaled.height() - pixel_h) // 2)
            scaled = scaled.copy(x, y, pixel_w, pixel_h)
        return scaled

    def _render_scaled_image(self, key, pixel_w, pixel_h):
        """Decode and crop a card image; runs on the background worker."""
        path = self._best_read_path(key)
        if path is None or not path.is_file():
            return None
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if not size.isValid() or size.width() < 1 or size.height() < 1:
            return None
        factor = max(pixel_w / size.width(), pixel_h / size.height())
        if factor < 1.0:
            decode_w = min(size.width(),
                           max(pixel_w, int(round(size.width() * factor))))
            decode_h = min(size.height(),
                           max(pixel_h, int(round(size.height() * factor))))
            reader.setScaledSize(QSize(decode_w, decode_h))
        image = reader.read()
        if image.isNull():
            return None
        return self._cover_image(image, pixel_w, pixel_h)

    def _queue_scale(self, key, cache_key, pixel_w, pixel_h):
        """Ask the decode worker for a card image without blocking the UI."""
        if not self._available(key):
            return
        with self._scale_lock:
            if (cache_key in self._scale_pending
                    or cache_key in self._scale_failed):
                return
            self._scale_pending.add(cache_key)
        self._scale_queue.put((cache_key, key, pixel_w, pixel_h))

    def _run_scales(self):
        while True:
            cache_key, key, pixel_w, pixel_h = self._scale_queue.get()
            image = None
            try:
                image = self._render_scaled_image(key, pixel_w, pixel_h)
            except Exception:  # noqa: BLE001
                image = None
            with self._scale_lock:
                self._scale_pending.discard(cache_key)
                if image is None or image.isNull():
                    self._scale_failed.add(cache_key)
                else:
                    self._scale_ready[cache_key] = image
                    self._scale_ready.move_to_end(cache_key)
                    while len(self._scale_ready) > self.READY_SCALE_LIMIT:
                        self._scale_ready.popitem(last=False)
            if image is not None and not image.isNull():
                try:
                    self.notify(key)
                except Exception:  # noqa: BLE001
                    pass
            self._scale_queue.task_done()

    def _clear_scale_state(self, key):
        with self._scale_lock:
            self._scale_failed = {
                item for item in self._scale_failed if item[0] != key}
            self._scale_ready = OrderedDict(
                (item, value) for item, value in self._scale_ready.items()
                if item[0] != key)

    def scaled(self, key, width, height, dpr=1.0):
        """Return a smooth, cropped pixmap for the requested size.

        Decoding and resizing happen on a background worker, so the first
        paint of a poster grid never freezes the window. While a size is being
        prepared the caller gets ``None`` (and draws its placeholder); when the
        worker finishes it notifies the UI, which repaints from cache.
        """
        if not key or width < 1 or height < 1:
            return None
        try:
            dpr = float(dpr or 1.0)
        except (TypeError, ValueError):
            dpr = 1.0
        dpr = max(1.0, min(dpr, 4.0))
        pixel_w = max(1, int(round(float(width) * dpr)))
        pixel_h = max(1, int(round(float(height) * dpr)))
        cache_key = (key, pixel_w, pixel_h, round(dpr, 4))
        cached = self._scaled.get(cache_key)
        if cached is not None:
            self._scaled.move_to_end(cache_key)
            return cached
        with self._scale_lock:
            image = self._scale_ready.pop(cache_key, None)
        if image is not None:
            if image.isNull():
                return None
            pixmap = QPixmap.fromImage(image)
            if pixmap.isNull():
                return None
            pixmap.setDevicePixelRatio(dpr)
            self._scaled[cache_key] = pixmap
            while len(self._scaled) > self.SCALED_CACHE_LIMIT:
                self._scaled.popitem(last=False)
            return pixmap
        self._queue_scale(key, cache_key, pixel_w, pixel_h)
        return None

    # ---------- requests ----------

    def request_poster(self, series):
        key = self.poster_key(series)
        self._request("poster", key, series)
        return key

    def request_backdrop(self, series):
        key = self.backdrop_key(series)
        self._request("backdrop", key, series)
        return key

    def request_frame(self, path):
        key = self.frame_key(path)
        self._request("frame", key, str(path))
        return key

    def request_movie_poster(self, title, query=None, year=None):
        """Queue a watchlist poster lookup for ``title``; returns its cache key."""
        key = self.movie_key(title)
        payload = (
            str(title),
            str(query or title),
            int(year) if str(year or "").isdigit() else None,
        )
        self._request("movie", key, payload)
        return key

    def _request(self, kind, key, payload):
        with self._lock:
            if key in self._pending or key in self._done or self._available(key):
                return
            self._pending.add(key)
        if kind == "frame":
            self._frame_queue.put((kind, key, payload))
        else:
            self._net_queue.put((kind, key, payload))

    # ---------- workers ----------

    def _run(self, work_queue):
        while True:
            kind, key, payload = work_queue.get()
            definitive = True
            try:
                path = self._path_for(key)
                if not self._available(key):
                    if kind == "poster":
                        self._fetch_poster(payload, path)
                    elif kind == "backdrop":
                        self._fetch_backdrop(payload, path)
                    elif kind == "movie":
                        definitive = self._fetch_movie_poster(payload, path)
                    elif kind == "frame":
                        self._fetch_frame(payload, path)
                if self._available(key):
                    self._ensure_optimized(key)
                    self._clear_scale_state(key)
                    self.notify(key)
            except Exception:  # noqa: BLE001
                if kind == "movie":
                    definitive = False
            finally:
                with self._lock:
                    self._pending.discard(key)
                    # A throttled download is not a permanent miss: leave it
                    # out of _done so a later repaint can request it again.
                    if definitive or self._available(key):
                        self._done.add(key)
                work_queue.task_done()

    def _meta(self, series):
        meta_path = META_DIR / f"{_digest(series)}.json"
        if meta_path.is_file():
            try:
                return json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return {"poster": None, "backdrop": None}

        if time.monotonic() < self._network_down_until:
            return None

        meta = {"poster": None, "backdrop": None}
        try:
            query = urllib.parse.quote(series)
            request = urllib.request.Request(
                f"https://api.tvmaze.com/singlesearch/shows?q={query}",
                headers={"User-Agent": USER_AGENT},
            )
            with self._opener.open(request, timeout=10) as response:
                show = json.loads(response.read().decode("utf-8"))
            image = show.get("image") or {}
            meta["poster"] = image.get("original")

            show_id = show.get("id")
            if show_id:
                request = urllib.request.Request(
                    f"https://api.tvmaze.com/shows/{show_id}/images",
                    headers={"User-Agent": USER_AGENT},
                )
                with self._opener.open(request, timeout=10) as response:
                    images = json.loads(response.read().decode("utf-8"))
                backgrounds = [
                    entry for entry in images
                    if entry.get("type") == "background"
                    and (entry.get("resolutions") or {}).get("original")
                ]
                if backgrounds:
                    meta["backdrop"] = backgrounds[0]["resolutions"]["original"]["url"]
        except urllib.error.HTTPError:
            # A missing/ambiguous show is not a network outage; don't block
            # artwork for the other series in the library.
            return None
        except Exception:  # noqa: BLE001
            # Network/API failure: back off briefly instead of retrying every
            # refresh, and do not cache a permanent miss.
            self._network_down_until = time.monotonic() + NETWORK_RETRY_SECONDS
            return meta if meta["poster"] or meta["backdrop"] else None

        try:
            meta_path.write_text(
                json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return meta

    def _fetch_poster(self, series, destination):
        meta = self._meta(series)
        if meta and meta.get("poster"):
            self._download(meta["poster"], destination)

    def _fetch_backdrop(self, series, destination):
        meta = self._meta(series)
        if meta and meta.get("backdrop"):
            self._download(meta["backdrop"], destination)

    # ---------- movie posters (Wikipedia) ----------

    def _wiki_get(self, host, params):
        """GET a Wikipedia API query, paced and retried on 429/503 responses."""
        url = f"https://{host}{WIKI_API}?" + urllib.parse.urlencode(params)
        for attempt in range(WIKI_MAX_ATTEMPTS):
            wait = self._wiki_next_at - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._wiki_next_at = time.monotonic() + WIKI_MIN_INTERVAL
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": USER_AGENT})
                with self._opener.open(request, timeout=15) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                if error.code in (429, 503) and attempt < WIKI_MAX_ATTEMPTS - 1:
                    delay = _retry_delay(error, attempt)
                    self._wiki_next_at = time.monotonic() + delay
                    time.sleep(delay)
                    continue
                raise
        return {}

    def _wiki_thumb(self, spec):
        """Resolve a curated page spec to an image URL.

        ``spec`` is an English Wikipedia page title, ``file:<name>`` for a
        specific image file, or ``<lang>:<page>`` for another language edition.
        """
        host = "en.wikipedia.org"
        page = spec
        if ":" in spec:
            prefix, rest = spec.split(":", 1)
            if prefix in WIKI_LANGS:
                host = f"{prefix}.wikipedia.org"
                page = rest
        if page.casefold().startswith("file:"):
            data = self._wiki_get(host, {
                "action": "query", "titles": page, "prop": "imageinfo",
                "iiprop": "url|size", "iiurlwidth": WIKI_PAGE_SIZE,
                "format": "json",
            })
            for item in (data.get("query") or {}).get("pages", {}).values():
                infos = item.get("imageinfo") or []
                if infos:
                    return infos[0].get("url") or infos[0].get("thumburl")
            return None
        data = self._wiki_get(host, {
            "action": "query", "titles": page, "redirects": 1,
            "prop": "pageimages", "piprop": "original|thumbnail",
            "pithumbsize": WIKI_PAGE_SIZE, "pilicense": "any", "format": "json",
        })
        for item in (data.get("query") or {}).get("pages", {}).values():
            if "missing" in item:
                continue
            thumb = item.get("thumbnail") or {}
            if thumb.get("source"):
                return thumb["source"]
            original = item.get("original") or {}
            if original.get("source"):
                return original["source"]
        return None

    def _tvmaze_poster(self, show_name):
        """Return the TVmaze poster URL for a show, or None if unknown."""
        request = urllib.request.Request(
            "https://api.tvmaze.com/singlesearch/shows?q="
            + urllib.parse.quote(show_name),
            headers={"User-Agent": USER_AGENT})
        try:
            with self._opener.open(request, timeout=10) as response:
                show = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError:
            return None
        return (show.get("image") or {}).get("original")

    @staticmethod
    def _score_wiki_page(title, query, year):
        """Rank a Wikipedia search hit for use as a movie poster."""
        base, _, qualifier = str(title).partition(" (")
        qualifier = qualifier.rstrip(")").casefold()
        wanted = core.normalize_title(query)
        name = core.normalize_title(base)
        score = 0
        if name == wanted:
            score += 6
        elif name.startswith(wanted + " ") or wanted.startswith(name + " "):
            score += 3
        elif wanted in name or (len(name) > 3 and name in wanted):
            score += 1
        else:
            score -= 6
        lower = str(title).casefold()
        if lower.startswith("list of ") or qualifier in WIKI_SKIP_QUALIFIERS:
            score -= 5
        if "film" in qualifier or "movie" in qualifier:
            score += 2
        elif any(word in qualifier for word in (
                "tv series", "television series", "anime", "miniseries",
                "web series", "sitcom")):
            score += 1
        if year:
            years = [int(value) for value in re.findall(
                r"\b(19\d{2}|20\d{2})\b", qualifier)]
            if year in years:
                score += 3
            elif years:
                score -= 3
        return score

    def _search_movie_poster(self, query, year):
        """Find a well-matched Wikipedia page with a poster image."""
        terms = []
        if year:
            terms.append(f"{query} {year}")
        terms.extend([f"{query} film", query])
        seen = set()
        best = None
        for term in terms:
            data = self._wiki_get("en.wikipedia.org", {
                "action": "query", "generator": "search", "gsrsearch": term,
                "gsrlimit": 6, "prop": "pageimages", "piprop": "thumbnail",
                "pithumbsize": WIKI_PAGE_SIZE, "pilicense": "any",
                "format": "json",
            })
            pages = sorted(
                ((data.get("query") or {}).get("pages") or {}).values(),
                key=lambda page: page.get("index", 0))
            for page in pages:
                title = page.get("title") or ""
                thumb = (page.get("thumbnail") or {}).get("source")
                if not thumb or title in seen:
                    continue
                seen.add(title)
                score = self._score_wiki_page(title, query, year)
                if best is None or score > best[0]:
                    best = (score, thumb)
            if best is not None and best[0] >= 8:
                break
        if best is None or best[0] < 6:
            return None
        return best[1]

    def _movie_meta(self, title, query, year):
        meta_path = META_DIR / f"movie-{_digest(title)}.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(meta, dict) and "poster" in meta:
                    return meta
            except (OSError, ValueError):
                pass
        # Only the network worker calls this; wait out a short cooldown so
        # queued posters are not all dropped during one throttled spell.
        while True:
            remaining = self._wiki_down_until - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(5.0, remaining))
        search_query, hint_year, page_spec, direct_url = core.movie_lookup(
            title, year)
        search_query = search_query or query
        try:
            poster = direct_url
            if not poster and page_spec:
                if page_spec.startswith("tv:"):
                    # TV series on the watchlist use the TVmaze poster.
                    poster = self._tvmaze_poster(page_spec.split(":", 1)[1].strip())
                else:
                    poster = self._wiki_thumb(page_spec)
            if not poster:
                poster = self._search_movie_poster(search_query, hint_year)
        except Exception:  # noqa: BLE001 - outage: back off, don't cache a miss
            self._wiki_down_until = time.monotonic() + WIKI_RETRY_SECONDS
            return None
        meta = {"poster": poster}
        try:
            meta_path.write_text(
                json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        return meta

    def _fetch_movie_poster(self, payload, destination):
        """Fetch one watchlist poster.

        Returns True when the outcome is final (downloaded, or the title has
        no poster anywhere) and False when a throttled/offline network should
        be retried later.
        """
        title, query, year = payload
        meta = self._movie_meta(title, query, year)
        if meta is None:
            return False
        url = meta.get("poster")
        if not url:
            return True
        try:
            self._download(url, destination, pace=True)
        except TransientArtworkError:
            return False
        return self._available(self.movie_key(title))

    def _download(self, url, destination, pace=False):
        """Save ``url`` to ``destination``.

        Wikimedia image servers throttle bursts, so watchlist posters are
        requested one at a time with retries.  Raises TransientArtworkError
        when the server stays busy; other failures simply skip the file.
        """
        temporary = destination.with_suffix(".part.jpg")
        throttle_retry = pace or _is_wikimedia(url)
        attempts = WIKI_MAX_ATTEMPTS if throttle_retry else 1
        for attempt in range(attempts):
            if pace:
                wait = self._image_next_at - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._image_next_at = time.monotonic() + WIKI_IMAGE_INTERVAL
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": USER_AGENT})
                with self._opener.open(request, timeout=20) as response:
                    data = response.read()
                if len(data) < 1000:
                    return
                temporary.write_bytes(data)
                temporary.replace(destination)
                return
            except urllib.error.HTTPError as error:
                if error.code in (429, 503) and attempt < attempts - 1:
                    delay = _retry_delay(error, attempt)
                    if pace:
                        self._image_next_at = time.monotonic() + delay
                    time.sleep(delay)
                    continue
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
                if error.code in (429, 503) and throttle_retry:
                    raise TransientArtworkError(str(error)) from error
                return
            except Exception as error:  # noqa: BLE001
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
                if throttle_retry and attempt < attempts - 1:
                    delay = _retry_delay(error, attempt)
                    if pace:
                        self._image_next_at = time.monotonic() + delay
                    time.sleep(delay)
                    continue
                if throttle_retry:
                    raise TransientArtworkError(str(error)) from error
                return

    @staticmethod
    def _frame_quality(path):
        """Return (mean luma, luma spread, dark-pixel fraction) of a frame."""
        image = QImage(str(path))
        if image.isNull():
            return None
        image = image.scaled(48, 27)
        total = total_sq = 0.0
        dark = count = 0
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                luma = (0.2126 * color.red() + 0.7152 * color.green()
                        + 0.0722 * color.blue())
                total += luma
                total_sq += luma * luma
                if luma < 18:
                    dark += 1
                count += 1
        mean = total / count
        spread = max(0.0, total_sq / count - mean * mean) ** 0.5
        return mean, spread, dark / count

    @classmethod
    def _usable_frame(cls, path):
        """Reject fade-from-black / blank frames as episode thumbnails."""
        stats = cls._frame_quality(path)
        if stats is None:
            return False
        mean, spread, dark = stats
        if spread < 4.0:
            return False
        return not (mean < 14 and dark > 0.90)

    def _fetch_frame(self, media_path, destination):
        if not self.ffmpeg:
            return
        media_path = Path(media_path)
        if not media_path.is_file():
            return
        temporary = destination.with_suffix(".part.jpg")
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        for seek in ("00:04:00", "00:08:00", "00:01:30", "00:00:20", "00:00:02"):
            try:
                temporary.unlink(missing_ok=True)
                result = subprocess.run(
                    [
                        self.ffmpeg,
                        "-nostdin",
                        "-loglevel", "error",
                        "-ss", seek,
                        "-i", str(media_path),
                        "-frames:v", "1",
                        "-vf", "scale=640:-2",
                        "-q:v", "3",
                        "-y",
                        str(temporary),
                    ],
                    capture_output=True,
                    timeout=30,
                    creationflags=creation_flags,
                )
                if (result.returncode == 0 and temporary.is_file()
                        and temporary.stat().st_size >= 1000
                        and self._usable_frame(temporary)):
                    temporary.replace(destination)
                    return
            except Exception:  # noqa: BLE001
                continue
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
