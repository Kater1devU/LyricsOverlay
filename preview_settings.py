"""Xem thử cửa sổ Cài đặt với dữ liệu giả, tự nạp lại khi sửa ui/settings.qss hoặc icon trong ui/settings_assets.
Không ghi đè config.json và không gọi mạng.
"""
import os
import sys
import time
import types

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

import settings
from config import Config
from state import PlayerState


class MemOffsets:
    def get(self, key):
        return 0

    def set(self, key, ms):
        pass


class FakeSpotify(QObject):
    status_changed = Signal(str)
    message = Signal(str)

    def status_text(self):
        return "Chưa kết nối (xem thử)"

    def start_auth(self):
        print("[xem thử] Kết nối Spotify")

    def disconnect(self):
        print("[xem thử] Ngắt kết nối Spotify")


def main():
    app = QApplication(sys.argv)
    cfg = Config()
    cfg.save = lambda: None                                   # không ghi đè config.json thật
    state = PlayerState()
    state.update("LET GO", "Central Cee", "", 171.0, 50.0, True, "Spotify.exe")
    state.set_lyrics(("LET GO", "Central Cee"), [(1.0, "xem thử")], "found", "xem thử")
    stub = types.SimpleNamespace(apply_config=lambda: None, paint_ms=1.2, ui_fps=60, degrade=0, demo=False,
                                 update=lambda: None, toast=lambda t: print("[xem thử]", t))
    ctl = types.SimpleNamespace(toggle_edit=lambda: print("[xem thử] chỉnh vị trí"), reload_hotkeys=lambda: [],
                                reload_fonts=lambda: 0, open_fonts_dir=lambda: None,
                                reconnect=lambda: print("[xem thử] kết nối lại"), spotify=FakeSpotify())
    settings.lyrics.refetch = lambda *a, **k: print("[xem thử] tìm lại lời")      # không gọi mạng
    holder = {"w": None}

    def open_window():
        w = settings.SettingsWindow(cfg, stub, stub, state, MemOffsets(), ctl)
        old = holder["w"]
        if old is not None:
            w.resize(old.size())
            w.move(old.pos())
            w.tabs.setCurrentRow(max(old.tabs.currentRow(), 0))
            old.close()
            old.deleteLater()
        w.show()
        holder["w"] = w
        print(time.strftime("[%H:%M:%S]"), "đã nạp lại giao diện Cài đặt")

    def watched():
        files = [settings.QSS_FILE]
        if os.path.isdir(settings.ASSETS_DIR):
            files += [os.path.join(settings.ASSETS_DIR, f) for f in os.listdir(settings.ASSETS_DIR)]
        return [p for p in files if os.path.exists(p)]

    watch = QFileSystemWatcher()
    debounce = QTimer()
    debounce.setSingleShot(True)

    def rearm():
        new = [p for p in watched() if p not in watch.files()]
        if new:
            watch.addPaths(new)
        open_window()

    debounce.timeout.connect(rearm)
    watch.fileChanged.connect(lambda _p: debounce.start(350))
    watch.addPaths(watched())
    open_window()
    print("Đang xem thử. Sửa ui/settings.qss hoặc icon rồi LƯU, cửa sổ sẽ tự cập nhật.")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
