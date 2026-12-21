from PySide6.QtCore import QObject, Signal

ACTIONS = [("hk_toggle", "toggle"), ("hk_earlier", "earlier"), ("hk_later", "later"),
           ("hk_profile", "profile"), ("hk_edit", "edit"), ("hk_player", "player"), ("hk_corner", "corner"), ("hk_input", "inputhud"),
           ("hk_playpause", "playpause"), ("hk_next", "next_track"), ("hk_prev", "prev_track")]
MEDIA_KEYS = [("play/pause media", "playpause"), ("next track", "next_track"),
              ("previous track", "prev_track")]


class Hotkeys(QObject):
    toggle = Signal()
    earlier = Signal()
    later = Signal()
    profile = Signal()
    edit = Signal()
    player = Signal()
    corner = Signal()
    inputhud = Signal()
    edit_done = Signal()
    playpause = Signal()
    next_track = Signal()
    prev_track = Signal()

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._edit_handles = []

    def edit_keys(self, on):
        """Enter / Esc toàn cục để thoát chế độ chỉnh vị trí. Cửa sổ nền hay không nhận được phím trên Windows nên không chờ focus."""
        try:
            import keyboard
        except Exception:
            return
        for h in self._edit_handles:
            try:
                keyboard.remove_hotkey(h)
            except Exception:
                pass
        self._edit_handles = []
        if on:
            for k in ("enter", "esc"):
                try:
                    self._edit_handles.append(keyboard.add_hotkey(k, self.edit_done.emit))
                except Exception:
                    pass

    def reload(self):
        """Đăng ký lại phím tắt. Trả về danh sách lỗi (rỗng nếu ổn)."""
        errors = []
        try:
            import keyboard
        except Exception as e:
            return [f"Không nạp được thư viện keyboard: {e}"]
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        for attr, sig in ACTIONS:
            key = getattr(self.cfg, attr, "")
            if not key:
                continue
            try:
                keyboard.add_hotkey(key, getattr(self, sig).emit)
            except Exception as e:
                errors.append(f"{key}: {e}")
        if self.cfg.media_keys_global:
            for key, sig in MEDIA_KEYS:
                try:   # suppress=True để Spotify không nhận phím media lần nữa
                    keyboard.add_hotkey(key, getattr(self, sig).emit, suppress=True)
                except Exception as e:
                    errors.append(f"{key}: {e}")
        return errors
