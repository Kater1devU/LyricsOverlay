import bisect
import threading
import time


class PlayerState:
    """Trạng thái phát nhạc dùng chung giữa các thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.has_track = False
        self.title = ""
        self.artist = ""
        self.album = ""
        self.app = ""
        self.duration = 0.0
        self.position = 0.0
        self.pos_time = time.monotonic()
        self.playing = False
        self.track_key = None
        self.track_changed_at = time.monotonic()
        self.lyrics = None           # list[(giây, text)]
        self.lyrics_times = []
        self.lyrics_status = "idle"  # idle | loading | found | estimated | none | error
        self.lyrics_source = ""
        self.cover = None
        self.cover_ver = 0
        self.caps = {}               # các lệnh SMTC cho phép: play_pause, next, prev, seek, repeat
        self.repeat_mode = None      # 'off' | 'all' | 'one' | None
        self.precise_until = 0.0     # còn dùng vị trí từ Spotify API tới thời điểm này

    def clear(self):
        with self.lock:
            self.has_track = False
            self.playing = False
            self.track_key = None
            self.lyrics = None
            self.lyrics_times = []
            self.lyrics_status = "idle"
            self.cover = None

    def song_key(self):
        with self.lock:
            return f"{self.artist} - {self.title}".lower() if self.track_key else ""

    def update(self, title, artist, album, duration, position, playing, app=""):
        """Cập nhật từ SMTC. Trả về True nếu đổi bài."""
        now = time.monotonic()
        key = (title, artist)
        with self.lock:
            changed = key != self.track_key
            if changed:
                self.track_key = key
                self.track_changed_at = now
                self.lyrics = None
                self.lyrics_times = []
                self.lyrics_status = "loading"
                self.lyrics_source = ""
                self.cover = None
                self.cover_ver += 1
                self.position = position
                self.pos_time = now
            else:
                extrapolated = self._pos_locked(now)
                precise = now < self.precise_until
                if (abs(position - extrapolated) > 0.15 and not precise) or playing != self.playing:
                    self.position = position
                    self.pos_time = now
            self.has_track = True
            self.title, self.artist, self.album, self.app = title, artist, album, app
            self.duration = duration
            self.playing = playing
        return changed

    def _pos_locked(self, now):
        p = self.position
        if self.playing:
            p += now - self.pos_time
        if self.duration > 0:
            p = min(p, self.duration)
        return max(p, 0.0)

    def set_lyrics(self, key, lines, status, source=""):
        with self.lock:
            if key != self.track_key:
                return
            self.lyrics = lines
            self.lyrics_times = [t for t, _ in lines] if lines else []
            self.lyrics_status = status
            self.lyrics_source = source

    def mark_loading(self, key):
        with self.lock:
            if key == self.track_key:
                self.lyrics = None
                self.lyrics_times = []
                self.lyrics_status = "loading"

    def set_cover(self, key, data):
        with self.lock:
            if key == self.track_key:
                self.cover = data
                self.cover_ver += 1

    def set_caps(self, caps, repeat_mode):
        with self.lock:
            self.caps = dict(caps)
            self.repeat_mode = repeat_mode

    def caps_snapshot(self):
        with self.lock:
            return dict(self.caps), self.repeat_mode, self.app

    def lyrics_snapshot(self):
        """(khóa bài, trạng thái, [(giây, text)]), dùng cho danh sách lời trong trình phát."""
        with self.lock:
            return self.track_key, self.lyrics_status, list(self.lyrics or [])

    @staticmethod
    def _same_title(a, b):
        a, b = (a or "").strip().lower(), (b or "").strip().lower()
        return bool(a) and bool(b) and (a == b or a in b or b in a)

    def apply_precise(self, title, pos, playing, duration=None, repeat=None):
        """Vị trí chính xác từ Spotify API. Trả về False nếu không đúng bài đang theo dõi."""
        now = time.monotonic()
        with self.lock:
            if not self.track_key or not self._same_title(title, self.title):
                return False
            self.position, self.pos_time, self.playing = max(pos, 0.0), now, playing
            if duration:
                self.duration = duration
            if repeat:
                self.repeat_mode = repeat
            self.precise_until = now + 4.0
            return True

    def view(self, offset_s=0.0):
        """Ảnh chụp nhanh để vẽ."""
        now = time.monotonic()
        with self.lock:
            if not self.has_track:
                return None
            pos = self._pos_locked(now) + offset_s
            idx, line_t, line_dur = -1, 0.0, 4.0
            lines = self.lyrics
            if lines:
                idx = bisect.bisect_right(self.lyrics_times, pos) - 1
                if idx >= 0:
                    t0 = self.lyrics_times[idx]
                    line_t = pos - t0
                    if idx + 1 < len(self.lyrics_times):
                        line_dur = self.lyrics_times[idx + 1] - t0
                    elif self.duration > t0:
                        line_dur = min(self.duration - t0, 6.0)
            return {
                "title": self.title, "artist": self.artist, "app": self.app,
                "playing": self.playing, "key": self.track_key,
                "song": f"{self.artist} - {self.title}".lower(),
                "status": self.lyrics_status, "source": self.lyrics_source,
                "since": now - self.track_changed_at, "idx": idx,
                "line_t": line_t, "line_dur": max(line_dur, 0.2),
                "lines": [t for _, t in lines] if lines else [],
                "cover": self.cover, "cover_ver": self.cover_ver,
                "position": pos, "duration": self.duration,
            }
