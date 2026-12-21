"""Xem thử cửa sổ trình phát với dữ liệu giả.

  1. mo_designer.bat: mở ui/player.ui trong Qt Designer, sửa rồi Ctrl+S
  2. xem_thu_ui.bat: tự nạp lại khi lưu player.ui, player.qss hoặc đổi icon
Các nút bấm trong cửa sổ chỉ in lệnh ra console, không điều khiển nhạc thật.
"""
import os
import sys
import time

from PySide6.QtCore import QBuffer, QFileSystemWatcher, QIODevice, QObject, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication

import player
from config import Config
from state import PlayerState

LYRICS = [
    (4, "Đây là dòng lời đầu tiên của bài hát"), (9, "Your new man ain't got nothin' on me"),
    (14, "Well, you only need the light when it's burning low"), (19, "Only miss the sun when it starts to snow"),
    (24, "Only know you love her when you let her go"), (29, "Only know you've been high when you're feeling low"),
    (34, "Only hate the roads when you're missing home"), (39, "Only know you love her when you let her go"),
    (44, "You said that she's mine, so why'd you let it go?"), (49, ""),
    (54, "Một dòng lời tiếng Việt để thử font và dấu"), (59, "Dòng cuối cùng của bài hát thử"),
]
DURATION = 64.0


class FakeControls(QObject):
    """Thay controls.py khi xem thử, chỉ in lệnh ra console."""
    message = Signal(str)

    def __init__(self, state):
        super().__init__()
        self.state, self.repeat = state, "off"

    def can(self, action):
        return True, ""

    def repeat_mode(self):
        return self.repeat

    def cycle_repeat(self):
        self.repeat = {"off": "all", "all": "one", "one": "off"}[self.repeat]
        print("[xem thử] lặp:", self.repeat)

    def volume_api(self, percent):
        print("[xem thử] âm lượng:", percent)
        return True

    def do(self, action, arg=None):
        print("[xem thử] lệnh:", action, arg if arg is not None else "")
        if action == "play_pause":
            pos = self.state.view()["position"]
            self.state.update("LET GO", "Central Cee", "", DURATION, pos, not self.state.playing, "Spotify.exe")
        elif action == "seek":
            self.state.update("LET GO", "Central Cee", "", DURATION, float(arg), self.state.playing, "Spotify.exe")
        elif action in ("next", "prev"):
            self.state.update("LET GO", "Central Cee", "", DURATION, 0.0, True, "Spotify.exe")


def fake_cover():
    img = QImage(400, 400, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 400, 400)
    g.setColorAt(0, QColor(226, 82, 140))
    g.setColorAt(1, QColor(52, 64, 190))
    p.fillRect(0, 0, 400, 400, g)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def main():
    app = QApplication(sys.argv)
    cfg = Config()
    state = PlayerState()
    state.update("LET GO", "Central Cee", "", DURATION, 12.0, True, "Spotify.exe")
    state.set_lyrics(("LET GO", "Central Cee"), LYRICS, "found", "xem thử")
    state.set_caps({"play_pause": True, "next": True, "prev": True, "seek": True, "repeat": True}, "off")
    state.cover, state.cover_ver = fake_cover(), 1
    controls = FakeControls(state)
    holder = {"w": None}

    def open_window():
        geo = holder["w"].geometry() if holder["w"] is not None else None
        if holder["w"] is not None:
            holder["w"].close()
            holder["w"].deleteLater()
        w = player.PlayerWindow(cfg, state, controls)
        w.setWindowTitle("XEM THỬ giao diện trình phát (tự nạp lại khi bạn lưu)")
        if geo is not None:
            w.setGeometry(geo)
        w.show()
        holder["w"] = w
        print(time.strftime("[%H:%M:%S]"), "đã nạp lại giao diện")

    # tự nạp lại khi file giao diện thay đổi
    watch = QFileSystemWatcher()
    paths = lambda: [player.UI_FILE, player.QSS_FILE] + [
        os.path.join(player.ICON_DIR, f) for f in os.listdir(player.ICON_DIR)] if os.path.isdir(player.ICON_DIR) else [
        player.UI_FILE, player.QSS_FILE]
    debounce = QTimer()
    debounce.setSingleShot(True)

    def rearm():
        new = [p for p in paths() if os.path.exists(p) and p not in watch.files()]
        if new:
            watch.addPaths(new)
        open_window()

    debounce.timeout.connect(rearm)
    watch.fileChanged.connect(lambda _p: debounce.start(350))   # Designer lưu file nhiều lần liền nhau nên chờ chút
    watch.addPaths([p for p in paths() if os.path.exists(p)])

    # cho bài hát chạy liên tục, hết bài thì quay lại đầu
    def loop():
        v = state.view()
        if v and v["position"] >= DURATION - 0.3:
            state.update("LET GO", "Central Cee", "", DURATION, 0.0, state.playing, "Spotify.exe")
    t = QTimer()
    t.timeout.connect(loop)
    t.start(500)
    open_window()
    print("Đang xem thử. Sửa player.ui (Qt Designer) / player.qss / icon rồi LƯU, cửa sổ sẽ tự cập nhật.")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
