"""Ô trình phát ở góc màn hình: hình chữ nhật 2 hàng, hàng trên là bài hát, hàng dưới là 3 dòng lời.

Giao diện nằm ở ui/corner.ui (Qt Designer) và ui/corner.qss, file này chỉ nạp giao diện rồi đổ dữ liệu
vào các widget theo tên. Tên widget cần giữ nguyên, widget nào xóa khỏi .ui thì bỏ qua:

    cover       QLabel   ảnh bìa nhỏ
    title       QLabel   tên bài
    artist      QLabel   ca sĩ
    time        QLabel   "2:09 / 2:51"
    eq          QLabel   equalizer (nhảy khi đang phát)
    progress    QSlider  thanh tiến trình
    lyr1        QLabel   câu đang hát (chữ sáng dần + neon)
    lyr2, lyr3  QLabel   hai câu sắp tới
    topCard, lyricCard   QFrame, hai thẻ nền (lyricCard ẩn được trong Cài đặt)

Ô này luôn click xuyên. Chiều rộng, góc, độ mờ... chỉnh trong Cài đặt > Display, kéo vị trí bằng F6.
"""
import html
import math
import os
import time

from PySide6.QtCore import (QDir, QEasingCurve, QFile, QIODevice, QObject, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QLabel, QVBoxLayout, QWidget

import neon
import winutil

HERE = os.path.dirname(os.path.abspath(__file__))
UI_FILE = os.path.join(HERE, "ui", "corner.ui")
QSS_FILE = os.path.join(HERE, "ui", "corner.qss")

LYRIC_SUNG_COLOR = "#ffffff"       # chữ đã hát
LYRIC_DIM_COLOR = "#8f8fb4"        # chữ chưa hát / các câu sau
COVER_RADIUS = 10                  # bo góc ảnh bìa (px)
EDIT_QSS = "QFrame#topCard, QFrame#lyricCard { border: 1px dashed rgba(255,255,255,230); }"
CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")
NAMES = ("topCard", "lyricCard", "cover", "title", "artist", "time", "eq", "progress", "lyr1", "lyr2", "lyr3")


class _Missing:
    """Đại diện cho widget không có trong file .ui: mọi lời gọi đều bị bỏ qua."""

    def __getattr__(self, name):
        return self

    def __call__(self, *a, **k):
        return self

    def __bool__(self):
        return False

    def width(self):
        return 120

    def text(self):
        return ""


MISSING = _Missing()


def fmt_time(sec):
    sec = int(max(sec, 0))
    return f"{sec // 60}:{sec % 60:02d}"


def rounded_pixmap(pm, w, h, radius):
    """Cắt ảnh vừa khung w x h (giữ tỉ lệ, cắt phần thừa) và bo góc."""
    dpr = 2.0
    out = QPixmap(int(w * dpr), int(h * dpr))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(clip)
    scaled = pm.scaled(int(w * dpr), int(h * dpr), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    p.drawPixmap((w - scaled.width() / dpr) / 2, (h - scaled.height() / dpr) / 2, scaled)
    p.end()
    return out


class CornerPlayer(QWidget):
    edit_finished = Signal()

    def __init__(self, cfg, state, offsets, controls=None):
        super().__init__()
        self.cfg, self.state, self.offsets, self.controls = cfg, state, offsets, controls
        self._edit = False
        self._drag = None
        self._applied_mode = None
        self._paused_at = None
        self._key = None
        self._idx = None
        self._t_change = time.monotonic()
        self._cover_ver, self._cover_src = -1, None
        self._texts = {}
        self._pulse = 0.0
        self._last_op = None
        self._eq_t = 0.0
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._load_ui()
        self._init_fx()
        self.reposition()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)
        self.top_timer = QTimer(self)
        self.top_timer.timeout.connect(lambda: winutil.force_topmost(self))
        self.top_timer.start(1500)
        self.apply_config()

    # --- nạp giao diện ---
    def _load_ui(self):
        loader = QUiLoader()
        loader.setWorkingDirectory(QDir(os.path.dirname(UI_FILE)))
        ui, err = None, ""
        f = QFile(UI_FILE)
        if f.open(QIODevice.ReadOnly):
            try:
                ui = loader.load(f, self)
            except RuntimeError as e:          # .ui lỗi thì hiện thông báo thay vì crash
                err = str(e)
            f.close()
            if ui is None:
                err = (loader.errorString() or err or "file .ui không hợp lệ").strip()
        else:
            err = "không mở được file " + UI_FILE
        if ui is None:
            ui = QLabel(f"Không nạp được giao diện ui/corner.ui:\n{err}")
            ui.setWordWrap(True)
            ui.setStyleSheet("background: rgba(60,20,20,230); color: white; padding: 8px; border-radius: 8px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(ui)
        self.ui = ui
        try:
            with open(QSS_FILE, "r", encoding="utf-8") as fh:
                self._qss = fh.read()
        except OSError:
            self._qss = ""
        ui.setStyleSheet(self._qss)
        ui.setFont(QFont(self.cfg.font_family))
        self.w = {n: (ui.findChild(QObject, n) or MISSING) for n in NAMES}
        for c in ui.findChildren(QWidget):        # để cửa sổ nhận chuột khi kéo thả
            c.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            c.setFocusPolicy(Qt.NoFocus)

    def _init_fx(self):
        self._fx = None
        lyr1 = self.w["lyr1"]
        if lyr1 is not MISSING and hasattr(lyr1, "setGraphicsEffect"):
            self._fx = QGraphicsDropShadowEffect(lyr1)
            self._fx.setOffset(0, 0)
            lyr1.setGraphicsEffect(self._fx)
        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setDuration(700)
        self._pulse_anim.setStartValue(1.0)
        self._pulse_anim.setEndValue(0.0)
        self._pulse_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._pulse_anim.valueChanged.connect(lambda v: setattr(self, "_pulse", float(v)))

    # --- cửa sổ ---
    def _flags(self):
        through = not self._edit
        # đặt attribute chuột trước, không thì Qt giữ lại cờ TransparentForInput (xem winutil.set_input_mode)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, through)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | ((Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput) if through else Qt.Widget))

    def _fit(self):
        """Đặt chiều rộng theo cấu hình; chiều cao do layout trong file .ui quyết định."""
        w = max(200, int(self.cfg.cp_width))
        ui = self.ui
        if isinstance(ui, QLabel):
            ui.setFixedWidth(w)
            ui.adjustSize()
            self.setFixedSize(ui.size())
            return
        lc, pr = self.w["lyricCard"], self.w["progress"]
        if lc is not MISSING:
            lc.setVisible(bool(self.cfg.cp_show_lyric))
        if pr is not MISSING:
            pr.setVisible(bool(self.cfg.cp_show_progress))
        ui.setFixedWidth(w)
        ui.layout().invalidate()
        ui.layout().activate()
        h = ui.layout().sizeHint().height()
        ui.setFixedHeight(h)
        ui.setGeometry(0, 0, w, h)
        ui.layout().activate()
        self.setFixedSize(w, h)

    def reposition(self):
        c = self.cfg
        self._fit()
        screens = QGuiApplication.screens()
        g = screens[min(max(c.screen, 0), len(screens) - 1)].geometry()
        w, h, m = self.width(), self.height(), int(c.cp_margin)
        corner = c.cp_corner if c.cp_corner in CORNERS else "bottom_left"
        x = g.x() + m if corner.endswith("left") else g.x() + g.width() - w - m
        y = g.y() + m if corner.startswith("top") else g.y() + g.height() - h - m
        x = max(g.x(), min(x + c.cp_dx, g.x() + g.width() - w))
        y = max(g.y(), min(y + c.cp_dy, g.y() + g.height() - h))
        self.setGeometry(x, y, w, h)

    def apply_config(self):
        want = (self.cfg.enabled and self.cfg.corner_player) or self._edit
        mode = "edit" if self._edit else "through"
        changed = mode != self._applied_mode
        if changed:
            self._flags()
            self._applied_mode = mode
            self.ui.setStyleSheet(self._qss + (EDIT_QSS if self._edit else ""))
        self.ui.setFont(QFont(self.cfg.font_family))
        self._texts.clear()
        self.reposition()
        if want:
            if changed or not self.isVisible():
                self.show()
                winutil.apply_native(self, self._edit, False)
        elif self.isVisible():
            self.hide()
        self._last_op = None

    def set_edit(self, on):
        if on == self._edit:
            return
        self._edit = on
        self.apply_config()
        if on:
            self.activateWindow()
            self.setFocus()

    # --- dữ liệu ---
    def _offset_s(self):
        return (self.cfg.offset_ms + self.offsets.get(self.state.song_key())) / 1000.0

    @staticmethod
    def _demo():
        return {"title": "Tên bài hát", "artist": "Ca sĩ", "app": "spotify", "playing": True, "key": "demo",
                "position": 129.0, "duration": 171.0, "cover": None, "cover_ver": 0, "status": "found",
                "idx": 0, "line_t": 1.5, "line_dur": 4.0,
                "lines": ["Đây là câu lời đang hát", "Câu lời sắp tới thứ nhất", "Câu lời sắp tới thứ hai"]}

    def _set(self, name, text):
        """Đổi chữ của QLabel, bỏ qua nếu không đổi."""
        lab = self.w[name]
        if lab is MISSING:
            return
        if self._texts.get(name) != text:
            self._texts[name] = text
            lab.setText(text)

    def _elide(self, name, text):
        """Cắt chữ thêm "…" cho vừa chiều rộng của nhãn."""
        lab = self.w[name]
        if lab is MISSING:
            return text
        avail = max(20, lab.width() - 4)
        return lab.fontMetrics().elidedText(text, Qt.ElideRight, avail)

    def _eq_pixmap(self, playing, color):
        lab = self.w["eq"]
        if lab is MISSING:
            return
        size = QSize(max(10, lab.width()), max(10, lab.height()))
        dpr = 2.0
        pm = QPixmap(int(size.width() * dpr), int(size.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        n, gap = 3, 3.0
        bw = (size.width() - gap * (n - 1)) / n
        t = self._eq_t
        for i in range(n):
            frac = (0.35 + 0.65 * abs(math.sin(t * (4.0 + 1.7 * i) + i * 1.9))) if playing else (0.45, 0.85, 0.6)[i]
            bh = size.height() * frac
            p.drawRoundedRect(QRectF(i * (bw + gap), size.height() - bh, bw, bh), bw / 2, bw / 2)
        p.end()
        lab.setPixmap(pm)

    def _render_cover(self):
        lab = self.w["cover"]
        if lab is MISSING:
            return
        if self._cover_src is None:
            lab.setPixmap(QPixmap())
            lab.setText("♪")
            return
        w, h = max(16, lab.width()), max(16, lab.height())
        lab.setText("")
        lab.setPixmap(rounded_pixmap(self._cover_src, w, h, COVER_RADIUS))

    @staticmethod
    def _karaoke(text, pos):
        """Chữ đã hát tới `pos` sáng trắng, phần còn lại mờ."""
        n = max(0, min(len(text), int(round(pos))))
        sp = lambda s: html.escape(s).replace(" ", "&nbsp;")
        return (f'<span style="color:{LYRIC_SUNG_COLOR}">{sp(text[:n])}</span>'
                f'<span style="color:{LYRIC_DIM_COLOR}">{sp(text[n:])}</span>')

    def _fx_apply(self, level):
        fx = self._fx
        if fx is None:
            return
        on = bool(self.cfg.neon_player)
        fx.setEnabled(on)
        if on:
            c = QColor(neon.current_color(self.cfg, self.state))
            level = max(0.0, min(1.0, level))
            c.setAlpha(int(min(255, (60 + 190 * level) * self.cfg.neon_strength)))
            fx.setColor(c)
            fx.setBlurRadius(10 + 16 * level)

    # --- cập nhật định kỳ ---
    def tick(self):
        if not self.isVisible():
            return
        c, now = self.cfg, time.monotonic()
        v = self.state.view()                                   # vị trí thật, để hiện thời gian
        vl = self.state.view(self._offset_s())                  # vị trí đã cộng lệch, để chọn câu lời
        if v is None and self._edit:
            v = vl = self._demo()
        if v is None:
            self.ui.setVisible(False)
            return
        if v["playing"]:
            self._paused_at = None
        else:
            self._paused_at = self._paused_at or now
        hide = (not self._edit and c.cp_hide_paused and self._paused_at is not None and now - self._paused_at > 4.0)
        self.ui.setVisible(not hide)
        if hide:
            return
        if v["key"] != self._key:                              # đổi bài thì fade in
            self._key, self._t_change, self._idx = v["key"], now, None
        fade = min(1.0, (now - self._t_change) / 0.45)
        op = round(c.cp_opacity * (1 - (1 - fade) ** 3), 2)
        if op != self._last_op:
            self._last_op = op
            self.setWindowOpacity(max(0.05, op))
        # hàng trên
        self._set("title", self._elide("title", v["title"]))
        self._set("artist", self._elide("artist", v["artist"]))
        self._set("time", f"{fmt_time(v['position'])} / {fmt_time(v['duration'])}")
        pr = self.w["progress"]
        if pr is not MISSING:
            pr.setMaximum(1000)
            pr.setValue(int(1000 * min(1.0, v["position"] / v["duration"])) if v["duration"] > 0 else 0)
        if v["cover_ver"] != self._cover_ver:
            self._cover_ver = v["cover_ver"]
            img = QImage()
            self._cover_src = QPixmap.fromImage(img) if (v["cover"] and img.loadFromData(v["cover"])) else None
            self._render_cover()
        self._eq_t = now
        mode = "play" if v["playing"] else "static"
        if v["playing"] or self._texts.get("_eqp") != mode:
            self._texts["_eqp"] = mode
            self._eq_pixmap(v["playing"], QColor(neon.current_color(c, self.state)) if c.neon_player else QColor("white"))
        # hàng dưới
        frac = self._lyrics(vl) if c.cp_show_lyric else 0.0
        if vl["idx"] != self._idx:                              # sang câu mới thì glow lóe lên
            self._idx = vl["idx"]
            self._pulse_anim.stop()
            self._pulse_anim.start()
        self._fx_apply(max(self._pulse, 0.35 + 0.45 * frac))

    def _lyrics(self, v):
        """Đổ 3 dòng lời vào lyr1..lyr3. Trả về tiến độ (0..1) của câu đang hát."""
        c = self.cfg
        lines, idx, status = v["lines"], v["idx"], v["status"]
        fix = (lambda s: s.upper()) if c.cp_caps else (lambda s: s)
        if not lines:
            msg = {"loading": "Đang tìm lời…", "none": "Không có lời cho bài này", "error": "Lỗi tải lời"}.get(status, "")
            self._set("lyr1", self._karaoke(self._elide("lyr1", msg), 0) if msg else "")
            self._set("lyr2", "")
            self._set("lyr3", "")
            return 0.0
        base = max(idx, 0)
        texts = []
        for i in range(3):
            j = base + i
            t = lines[j].strip() if j < len(lines) else ""
            texts.append(fix(t if t else ("♪" if j < len(lines) else "")))
        frac, t1 = 0.0, texts[0]
        if idx >= 0 and t1 and t1 != "♪":
            pos = neon.sung_chars(t1, v["line_t"], v["line_dur"])
            frac = min(1.0, pos / max(1, len(t1)))
            shown = self._elide("lyr1", t1)
            self._set("lyr1", self._karaoke(shown, frac * len(shown)))   # câu bị cắt thì quét hết phần hiển thị đúng lúc hết câu
        else:
            self._set("lyr1", self._karaoke(self._elide("lyr1", t1), 0))
        self._set("lyr2", self._elide("lyr2", texts[1]))
        self._set("lyr3", self._elide("lyr3", texts[2]))
        return frac

    # --- chuột (chỉ dùng khi chỉnh vị trí) ---
    def mousePressEvent(self, ev):
        if self._edit and ev.button() == Qt.LeftButton:
            self._drag = ev.globalPosition().toPoint()

    def mouseMoveEvent(self, ev):
        if self._edit and self._drag is not None:
            pos = ev.globalPosition().toPoint()
            self.cfg.cp_dx += pos.x() - self._drag.x()
            self.cfg.cp_dy += pos.y() - self._drag.y()
            self._drag = pos
            self.reposition()

    def mouseReleaseEvent(self, ev):
        self._drag = None
        if self._edit:
            self.cfg.save()

    def wheelEvent(self, ev):
        if self._edit:
            step = 16 if ev.angleDelta().y() > 0 else -16
            self.cfg.cp_width = max(240, min(640, self.cfg.cp_width + step))
            self._texts.clear()
            self.reposition()
            self.cfg.save()

    def keyPressEvent(self, ev):
        if self._edit and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self.edit_finished.emit()
