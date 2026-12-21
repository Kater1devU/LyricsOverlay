"""Chọn đường điều khiển nhạc: SMTC (nếu app nguồn cho phép) hoặc Spotify Web API."""
from PySide6.QtCore import QObject, Signal

import media

ACTIONS = ("play_pause", "next", "prev", "seek", "repeat")
NEXT_REPEAT = {"off": "all", "all": "one", "one": "off", None: "all"}


class Controls(QObject):
    message = Signal(str)

    def __init__(self, state, cfg, spotify):
        super().__init__()
        self.state, self.cfg, self.spotify = state, cfg, spotify
        self._pending = {}
        media.on_result = self._from_worker        # gọi từ thread SMTC

    def _is_spotify(self):
        return "spotify" in (self.state.caps_snapshot()[2] or "").lower()

    def _smtc_ok(self, action):
        caps, _, _ = self.state.caps_snapshot()
        return bool(caps.get(action))

    def _api_ok(self, action):
        return self.spotify is not None and self.spotify.usable() and self._is_spotify()

    def can(self, action):
        """(bật được?, lý do nếu không)."""
        if self.state.view() is None:
            return False, "Chưa có nhạc đang phát."
        if self._smtc_ok(action) or self._api_ok(action):
            return True, ""
        if self._is_spotify():
            return False, ("Spotify không nhận lệnh này qua Windows. Kết nối Spotify API "
                           "(Cài đặt > Source) để dùng nút này.")
        return False, "Ứng dụng đang phát không hỗ trợ lệnh này."

    def repeat_mode(self):
        return self.state.caps_snapshot()[1]

    def do(self, action, arg=None):
        ok, why = self.can(action)
        if not ok:
            self.message.emit(why)
            return
        if self._smtc_ok(action):
            self._pending[action] = arg
            media.send(action, arg)
        else:
            self.spotify.command(action, arg)

    def cycle_repeat(self):
        self.do("repeat", NEXT_REPEAT.get(self.repeat_mode(), "all"))

    def _from_worker(self, action, ok):
        arg = self._pending.pop(action, None)
        if ok:
            return
        if self._api_ok(action):                    # SMTC không nhận thì thử Spotify API
            self.spotify.command(action, arg)
        else:
            self.message.emit("Ứng dụng nguồn không chấp nhận lệnh này.")

    def volume_api(self, percent):
        if self.spotify is not None and self.spotify.usable():
            self.spotify.command("volume", percent)
            return True
        return False
