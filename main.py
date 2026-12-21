import os
import sys
from types import SimpleNamespace

from PySide6.QtCore import QUrl
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QFontDatabase, QIcon,
                           QPainter, QPixmap)
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

import media
import profiles
from controls import Controls
from corner import CornerPlayer
from player import PlayerWindow
from spotify_api import SpotifyAPI
from config import FONT_DIR, Config, SongOffsets
from hotkeys import Hotkeys
from inputhud import InputHud
from overlay import Overlay
from settings import SettingsWindow
from state import PlayerState
from topbar import TopBar


def make_icon():
    pm = QPixmap(64, 64)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#8A5CFF"))
    p.setPen(QColor("#8A5CFF"))
    p.drawEllipse(2, 2, 60, 60)
    p.setPen(QColor("white"))
    f = QFont("Segoe UI", 30)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), 0x84, "♪")
    p.end()
    return QIcon(pm)


def load_fonts():
    """Nạp font .ttf/.otf trong thư mục fonts của app (APPDATA/LyricsOverlay/fonts)."""
    n = 0
    try:
        os.makedirs(FONT_DIR, exist_ok=True)
        for name in os.listdir(FONT_DIR):
            if name.lower().endswith((".ttf", ".otf")):
                if QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, name)) >= 0:
                    n += 1
    except OSError:
        pass
    return n


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    cfg = Config.load()
    offsets = SongOffsets()
    state = PlayerState()
    load_fonts()

    holder = {"stop": None, "settings": None, "editing": False, "player": None}
    try:
        holder["stop"] = media.start(state, cfg)
    except RuntimeError as e:
        QMessageBox.critical(None, "LyricsOverlay", str(e))
        return 1

    overlay = Overlay(cfg, state, offsets)
    topbar = TopBar(cfg, state, offsets)
    topbar.fps_source = lambda: overlay.ui_fps
    spotify = SpotifyAPI(cfg, state)
    controls = Controls(state, cfg, spotify)
    corner = CornerPlayer(cfg, state, offsets, controls)
    inputhud = InputHud(cfg)

    tray = QSystemTrayIcon(make_icon(), app)
    menu = QMenu()
    act_toggle = QAction("Bật overlay")
    act_toggle.setCheckable(True)
    act_toggle.setChecked(cfg.enabled)
    act_settings = QAction("Cài đặt…")
    act_player = QAction("Trình phát…")
    act_edit = QAction("Chỉnh vị trí bằng chuột")
    act_edit.setCheckable(True)
    act_quit = QAction("Thoát")
    for a in (act_toggle, act_player, act_settings, act_edit):
        menu.addAction(a)
    menu.addSeparator()
    menu.addAction(act_quit)
    tray.setContextMenu(menu)
    tray.setToolTip("LyricsOverlay")
    tray.show()

    def apply_all():
        overlay.apply_config()
        topbar.apply_config()
        corner.apply_config()
        inputhud.apply_config()
        cfg.save()
        if holder["settings"] is not None:
            holder["settings"].refresh_all()

    def set_enabled(v):
        cfg.enabled = bool(v)
        act_toggle.blockSignals(True)
        act_toggle.setChecked(cfg.enabled)
        act_toggle.blockSignals(False)
        apply_all()
        if cfg.enabled:
            overlay.toast("Lyrics: BẬT")

    def set_edit(on):
        holder["editing"] = bool(on)
        act_edit.blockSignals(True)
        act_edit.setChecked(bool(on))
        act_edit.blockSignals(False)
        overlay.set_edit(bool(on))
        topbar.set_edit(bool(on))
        corner.set_edit(bool(on))
        inputhud.set_edit(bool(on))
        hk.edit_keys(bool(on))
        if on:
            overlay.toast("Chỉnh vị trí: kéo bằng chuột, cuộn để đổi cỡ. Xong: Enter / Esc / F6")
        else:
            cfg.save()

    def shift(ms):
        key = state.song_key()
        if not key:
            overlay.toast("Chưa có bài đang phát")
            return
        cur = offsets.get(key) + ms
        offsets.set(key, cur)
        overlay.toast(f"Lệch bài này: {cur:+d} ms (đã nhớ)")

    def switch_profile():
        name = "Chill" if cfg.active_profile == "PvP" else "PvP"
        if profiles.apply_profile(cfg, name):
            apply_all()
            overlay.toast(f"Profile: {name}")

    def open_settings():
        if holder["settings"] is None:
            holder["settings"] = SettingsWindow(cfg, overlay, topbar, state, offsets, ctl)
        w = holder["settings"]
        w.show()
        w.raise_()
        w.activateWindow()

    def toggle_inputhud():
        cfg.input_hud = not cfg.input_hud
        apply_all()
        overlay.toast("Widget phím & chuột: " + ("BẬT" if cfg.input_hud else "TẮT"))

    def toggle_corner():
        cfg.corner_player = not cfg.corner_player
        apply_all()
        overlay.toast("Trình phát góc: " + ("BẬT" if cfg.corner_player else "TẮT"))

    def open_player():
        if holder["player"] is None:
            holder["player"] = PlayerWindow(cfg, state, controls, offsets)
        w = holder["player"]
        w.show()
        w.raise_()
        w.activateWindow()

    def toggle_player():
        """F5: đang mở thì đóng, đang đóng thì mở."""
        w = holder["player"]
        if w is not None and w.isVisible():
            w.hide()
        else:
            open_player()

    def reconnect():
        if holder["stop"] is not None:
            holder["stop"].set()
        try:
            holder["stop"] = media.start(state, cfg)
        except RuntimeError as e:
            QMessageBox.critical(None, "LyricsOverlay", str(e))

    def quit_app():
        if holder["stop"] is not None:
            holder["stop"].set()
        cfg.save()
        app.quit()

    hk = Hotkeys(cfg)
    ctl = SimpleNamespace(
        toggle_edit=lambda: set_edit(not holder["editing"]),
        reload_hotkeys=hk.reload,
        reload_fonts=load_fonts,
        open_fonts_dir=lambda: (os.makedirs(FONT_DIR, exist_ok=True),
                                QDesktopServices.openUrl(QUrl.fromLocalFile(FONT_DIR))),
        reconnect=reconnect,
        spotify=spotify,
        corner=corner,
        inputhud=inputhud,
    )

    act_toggle.toggled.connect(set_enabled)
    act_settings.triggered.connect(open_settings)
    act_player.triggered.connect(open_player)
    act_edit.toggled.connect(set_edit)
    act_quit.triggered.connect(quit_app)
    tray.activated.connect(lambda r: open_settings() if r == QSystemTrayIcon.DoubleClick else None)
    overlay.edit_finished.connect(lambda: set_edit(False))
    topbar.edit_finished.connect(lambda: set_edit(False))
    corner.edit_finished.connect(lambda: set_edit(False))
    inputhud.edit_finished.connect(lambda: set_edit(False))

    hk.toggle.connect(lambda: set_enabled(not cfg.enabled))
    hk.earlier.connect(lambda: shift(+100))
    hk.later.connect(lambda: shift(-100))
    hk.profile.connect(switch_profile)
    hk.edit.connect(lambda: set_edit(not holder["editing"]))
    hk.player.connect(toggle_player)
    hk.edit_done.connect(lambda: set_edit(False) if holder["editing"] else None)
    hk.corner.connect(toggle_corner)
    hk.inputhud.connect(toggle_inputhud)
    hk.playpause.connect(lambda: controls.do("play_pause"))
    hk.next_track.connect(lambda: controls.do("next"))
    hk.prev_track.connect(lambda: controls.do("prev"))
    controls.message.connect(lambda t: overlay.toast(t[:80]))
    errs = hk.reload()
    if errs:
        tray.showMessage("LyricsOverlay", "Không đăng ký được phím tắt:\n" + "\n".join(errs))
    else:
        tray.showMessage("LyricsOverlay", "Đang chạy. Chuột phải vào icon ♪ để mở Cài đặt.")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
