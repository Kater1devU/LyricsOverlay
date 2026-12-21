"""Xem thử ô trình phát góc màn hình với dữ liệu giả.

  1. mo_designer_goc.bat: mở ui/corner.ui trong Qt Designer, sửa rồi Ctrl+S
  2. xem_thu_goc.bat: ô hiện ở góc trên trái, tự nạp lại khi lưu corner.ui hoặc corner.qss (Ctrl+C để đóng)
"""
import os
import sys
import time

from PySide6.QtCore import QBuffer, QFileSystemWatcher, QIODevice, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication

import corner
from config import Config
from state import PlayerState

LYRICS = [
    (4, "And what makes it worse I know that she's not the one for you"),
    (9, "I don't know what you're doin' when we're apart from each other"),
    (14, "It's drivin' me mad, 'cause I can't even stop thinking about you"),
    (19, "Gotta mention my name"), (24, "Một dòng lời tiếng Việt để thử font và dấu"),
    (29, "Only know you love her when you let her go"), (34, ""),
    (38, "Dòng cuối cùng của bài hát thử"),
]
DURATION = 45.0


class MemOffsets:
    def get(self, key):
        return 0

    def set(self, key, ms):
        pass


def fake_cover():
    img = QImage(400, 400, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 400, 400)
    g.setColorAt(0, QColor(70, 190, 200))
    g.setColorAt(1, QColor(24, 40, 90))
    p.fillRect(0, 0, 400, 400, g)
    p.fillRect(120, 60, 160, 300, QColor(235, 235, 235, 200))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def main():
    app = QApplication(sys.argv)
    cfg = Config()
    cfg.enabled, cfg.corner_player, cfg.cp_corner = True, True, "top_left"
    state = PlayerState()
    state.update("LET GO", "Central Cee", "", DURATION, 3.0, True, "Spotify.exe")
    state.set_lyrics(("LET GO", "Central Cee"), LYRICS, "found", "xem thử")
    state.cover, state.cover_ver = fake_cover(), 1
    holder = {"w": None}

    def open_window():
        if holder["w"] is not None:
            holder["w"].close()
            holder["w"].deleteLater()
        w = corner.CornerPlayer(cfg, state, MemOffsets())
        holder["w"] = w
        print(time.strftime("[%H:%M:%S]"), "đã nạp lại giao diện (ô hiện ở góc trên trái màn hình)")

    watch = QFileSystemWatcher()
    paths = [corner.UI_FILE, corner.QSS_FILE]
    debounce = QTimer()
    debounce.setSingleShot(True)

    def rearm():
        new = [p for p in paths if os.path.exists(p) and p not in watch.files()]
        if new:
            watch.addPaths(new)
        open_window()

    debounce.timeout.connect(rearm)
    watch.fileChanged.connect(lambda _p: debounce.start(350))     # Designer lưu file nhiều lần liền nhau nên chờ chút
    watch.addPaths([p for p in paths if os.path.exists(p)])

    def loop():                                                   # cho bài hát chạy liên tục
        v = state.view()
        if v and v["position"] >= DURATION - 0.3:
            state.update("LET GO", "Central Cee", "", DURATION, 0.0, True, "Spotify.exe")
    t = QTimer()
    t.timeout.connect(loop)
    t.start(500)
    open_window()
    print("Đang xem thử. Sửa ui/corner.ui (Qt Designer) hoặc ui/corner.qss rồi LƯU, ô sẽ tự cập nhật.")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
