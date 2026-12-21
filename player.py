"""Cửa sổ trình phát (F5), chỉ chứa phần xử lý. Giao diện nằm ở:
  ui/player.ui    bố cục (mở bằng Qt Designer, chạy mo_designer.bat)
  ui/player.qss   màu, cỡ chữ, bo góc
  ui/icons/       icon các nút

Code tìm widget trong player.ui theo objectName nên đừng đổi tên các widget bên dưới.
Widget nào bị xóa khỏi .ui thì tính năng đó tự bỏ qua.

  cover         QLabel        ảnh bìa
  title         QLabel        tên bài
  artist        QLabel        ca sĩ
  seek          QSlider       thanh tua
  time_current  QPushButton   thời gian hiện tại (bấm để nhảy tới)
  time_total    QLabel        tổng thời gian
  btn_prev, btn_next          bài trước / bài sau
  btn_back10, btn_fwd10       lùi / tiến 10 giây
  btn_play      QPushButton   phát / tạm dừng
  btn_repeat    QPushButton   lặp
  btn_mute      QPushButton   tắt tiếng
  vol           QSlider       âm lượng
  msg           QLabel        thông báo
  lyrics        QListWidget   lời (dòng đang hát là dòng được chọn)
  btn_offset_minus, btn_offset_plus, lbl_offset   chỉnh lệch lời của bài đang phát
"""
import os
import re
import sys
import ctypes
import ctypes

from PySide6.QtGui import QRegion, QPainterPath
from PySide6.QtCore import QDir, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPalette, QPixmap, QPen
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import (
    QInputDialog, QLabel, QListWidgetItem,
    QVBoxLayout, QWidget, QSplitter
)
from PySide6.QtSvg import QSvgRenderer

# neon
import math
import time
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QVariantAnimation
from PySide6.QtGui import QTextLayout, QTextOption

import neon
from PySide6.QtWidgets import (QApplication, QGraphicsDropShadowEffect, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem)

import audio

# --- cấu hình ---
HERE = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(HERE, "ui")
UI_FILE = os.path.join(UI_DIR, "player.ui")
QSS_FILE = os.path.join(UI_DIR, "player.qss")
ICON_DIR = os.path.join(UI_DIR, "icons")

DYNAMIC_BACKGROUND = True      # True: nền đổi theo màu ảnh bìa, False: dùng nền trong Designer/QSS
COVER_RADIUS = 18              # bo góc ảnh bìa, 0 = vuông
ESTIMATED_NOTE = "Lời ước lượng, có thể lệch nhịp — bấm vào dòng để tua"
CURRENT_LINE_SCALE = 1.4       # dòng đang hát to gấp mấy lần (1.0 = bằng dòng thường)
CURRENT_LINE_BOLD = True       # in đậm dòng đang hát

# --- hiệu ứng NEON ---
# bật/tắt, màu, độ mạnh... chỉnh trong Cài đặt > Effects
NEON_TEXT_COLOR = "#ffffff"    # màu chữ khi sáng
NEON_COVER_PULSE_MS = 800      # ảnh bìa lóe sáng khi sang câu mới
NEON_RINGS = ((10, 12, 14), (7, 12, 26), (4.5, 10, 46), (2.4, 8, 90), (1.3, 8, 210))

# trạng thái -> tên file icon trong ui/icons
ICONS = {"play": "play", "pause": "pause", "prev": "prev", "next": "next", "back10": "back10",
         "fwd10": "fwd10", "repeat_off": "repeat_off", "repeat_all": "repeat_all",
         "repeat_one": "repeat_one", "vol": "vol", "mute": "mute"}
FALLBACK_TEXT = {"play": "▶", "pause": "⏸", "prev": "⏮", "next": "⏭", "back10": "−10", "fwd10": "+10",
                 "repeat_off": "Lặp", "repeat_all": "Lặp ∞", "repeat_one": "Lặp 1", "vol": "Vol", "mute": "Mute"}
NAMES = ["cover", "title", "artist", "seek", "time_current", "time_total", "btn_prev", "btn_back10",
         "btn_play", "btn_fwd10", "btn_next", "btn_repeat", "btn_mute", "btn_offset_minus", "btn_offset_plus", "lbl_offset", "vol", "msg", "lyrics"]


# --- tiện ích ---
def dominant_color(img):
    """Màu chủ đạo (ưu tiên pixel rực), làm tối để làm nền."""
    small = img.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
    r = g = b = w = 0.0
    for y in range(small.height()):
        for x in range(small.width()):
            c = QColor(small.pixel(x, y))
            wt = 0.15 + c.hsvSaturationF() * c.valueF()
            r, g, b, w = r + c.red() * wt, g + c.green() * wt, b + c.blue() * wt, w + wt
    base = QColor(int(r / w), int(g / w), int(b / w))
    h, s, v, _ = base.getHsv()
    return QColor.fromHsv(max(h, 0), min(s, 210), min(max(v, 60), 115))


def fmt_time(sec):
    sec = int(max(sec, 0))
    return f"{sec // 60}:{sec % 60:02d}"


def parse_time(text):
    """'1:23' -> 83, '83' -> 83, '1:02:03' -> 3723; sai định dạng -> None."""
    text = (text or "").strip()
    if not re.fullmatch(r"\d+(:\d{1,2}){0,2}(\.\d+)?", text):
        return None
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def rounded_pixmap(pm, w, h, radius, outline=None):
    """Cắt ảnh bìa vừa khung w x h và bo góc. outline: mã màu viền neon (None = không viền)."""
    pm = pm.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(0, 0, w, h, radius, radius)
    p.setClipPath(path)
    p.drawPixmap((w - pm.width()) // 2, (h - pm.height()) // 2, pm)
    if outline:                                   # viền neon sát mép ảnh
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        rim = QColor(outline)
        rim.setAlpha(235)
        p.setPen(QPen(rim, 2.4))
        p.drawRoundedRect(QRectF(1.2, 1.2, w - 2.4, h - 2.4), max(radius - 1, 0), max(radius - 1, 0))
    p.end()
    return out


class NeonLyricDelegate(QStyledItemDelegate):
    """Vẽ dòng đang hát (và dòng vừa hát xong, đang tắt dần) với viền neon.
    Karaoke: phần đã hát sáng, phần chưa hát mờ. Các dòng khác do Qt + QSS vẽ.
    """

    PAD = 8                    # chừa chỗ cho glow

    def __init__(self, win):
        super().__init__(win.lyrics)
        self.win = win
        self.levels = {}       # row -> độ sáng 0..1
        self.sung = {}         # row -> vị trí ký tự đã hát (không có thì sáng cả dòng)

    @staticmethod
    def _layout(text, font, width):
        lay = QTextLayout(text, font)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        lay.setTextOption(opt)
        lay.beginLayout()
        y = 0.0
        while True:
            ln = lay.createLine()
            if not ln.isValid():
                break
            ln.setLineWidth(width)
            ln.setPosition(QPointF(0, y))
            y += ln.height()
        lay.endLayout()
        return lay, y

    @staticmethod
    def _x(ln, pos):
        r = ln.cursorToX(pos)
        return r[0] if isinstance(r, tuple) else r

    def _lit_path(self, lay, origin, pos, width):
        """Vùng chữ đã hát tới ký tự pos (toạ độ cửa sổ)."""
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)     # WindingFill để các hình chữ nhật chồng nhau gộp lại, mặc định OddEven bị thủng chỗ chồng
        pad = self.PAD
        for i in range(lay.lineCount()):
            ln = lay.lineAt(i)
            start, length = ln.textStart(), ln.textLength()
            top, h = origin.y() + ln.y() - pad, ln.height() + 2 * pad
            if pos >= start + length:
                path.addRect(QRectF(origin.x() - pad, top, width + 2 * pad, h))
            elif pos > start:
                j = int(pos)
                x0 = self._x(ln, j)
                x1 = self._x(ln, min(j + 1, start + length))
                x = x0 + (x1 - x0) * (pos - j)
                path.addRect(QRectF(origin.x() - pad, top, x + pad * 1.2, h))
        return path

    def paint(self, painter, option, index):
        cfg = self.win.cfg
        level = self.levels.get(index.row(), 0.0)
        if not cfg.neon_player or level <= 0.01 or not (index.flags() & Qt.ItemIsEnabled):
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        text = opt.text
        rect = QRectF(style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget))   # vùng chữ, đã trừ padding của QSS
        opt.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)               # nền và hover do QSS vẽ
        lay, height = self._layout(text, opt.font, rect.width())
        origin = QPointF(rect.x(), rect.y() + max(0.0, (rect.height() - height) / 2.0))
        breath = 1.0 - cfg.neon_breath * 0.5 * (1.0 + math.sin(time.monotonic() * 2 * math.pi * 0.9))
        k = level * breath * cfg.neon_strength
        neon_c = QColor(self.win.neon_hex())
        painter.save()
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setClipping(False)
        painter.setFont(opt.font)
        pos = self.sung.get(index.row()) if cfg.neon_karaoke else None
        if pos is not None:
            dim = QColor(NEON_TEXT_COLOR)
            dim.setAlphaF(0.34)
            painter.setPen(dim)                              # chữ chưa hát: mờ, không glow
            lay.draw(painter, origin)
            painter.setClipPath(self._lit_path(lay, origin, pos, rect.width()))
        for radius, n, alpha in NEON_RINGS:
            c = QColor(neon_c)
            c.setAlphaF(min(1.0, alpha / 255.0 * k))
            painter.setPen(c)
            for i in range(n):
                a = 2 * math.pi * i / n
                lay.draw(painter, origin + QPointF(radius * math.cos(a), radius * math.sin(a)))
        core = QColor(NEON_TEXT_COLOR)
        core.setAlphaF(0.5 + 0.5 * min(1.0, level))        # lõi chữ mờ dần khi đang tắt
        painter.setPen(core)
        lay.draw(painter, origin)
        painter.restore()


class _MemOffsets:
    """Thay SongOffsets khi chạy xem thử, chỉ lưu trong bộ nhớ."""

    def __init__(self):
        self.d = {}

    def get(self, key):
        return self.d.get(key, 0) if key else 0

    def set(self, key, ms):
        self.d[key] = int(ms)


class _Missing:
    """Thay cho widget không có trong player.ui, mọi lời gọi đều bỏ qua."""

    def __getattr__(self, name):
        return _Missing()

    def __call__(self, *a, **k):
        return _Missing()

    def value(self):
        return 0

    def text(self):
        return ""

    def count(self):
        return 0

    def isEnabled(self):
        return False

    def size(self):
        from PySide6.QtCore import QSize
        return QSize(0, 0)


MISSING = _Missing()


# --- cửa sổ ---
class PlayerWindow(QWidget):
    def __init__(self, cfg, state, controls, offsets=None):
        super().__init__()
        self.cfg, self.state, self.controls = cfg, state, controls
        self.offsets = offsets if offsets is not None else _MemOffsets()   # lệch thời gian riêng từng bài
        self._seeking = False
        self._lyr_sig = None
        self._lyr_times = []
        self._lyr_offset = 0          # số dòng ghi chú nằm trước lời
        self._last_idx = -2
        self._cover_ver = -1
        self._vol_dragging = False
        self._vol_silent = False
        self._icon_cache = {}
        self.ui = None
        self.setWindowTitle("LyricsOverlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
        )

        self.setFixedSize(1040, 700)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        # Nạp giao diện trước
        self.ui = self._load_ui()
        lay.addWidget(self.ui)

        # --- Bố cục Player / Lyrics ---
        self.mainSplitter = self.ui.findChild(QSplitter, "mainSplitter")

        if self.mainSplitter is not None:
            self.mainSplitter.setOrientation(Qt.Orientation.Horizontal)
            self.mainSplitter.setChildrenCollapsible(False)

            # Player 37% - Lyrics 63%
            self.mainSplitter.setStretchFactor(0, 37)
            self.mainSplitter.setStretchFactor(1, 63)

            # Thiết lập tỷ lệ ban đầu
            QTimer.singleShot(
                100,
                lambda: self.mainSplitter.setSizes([370, 630])
            )

            # Ẩn thanh kéo
            self.mainSplitter.setHandleWidth(0)

        if self.ui.minimumSize().width() > 0:
            self.setMinimumSize(self.ui.minimumSize())
        try:
            with open(QSS_FILE, "r", encoding="utf-8") as f:
                self.setStyleSheet(f.read())
        except OSError:
            pass

        for n in NAMES:                     # tìm widget theo tên; thiếu thì dùng MISSING
            w = self.ui.findChild(QObject, n)
            setattr(self, n, w if w is not None else MISSING)
        for c in self.ui.findChildren(QWidget):
            c.setFocusPolicy(Qt.NoFocus)    # để phím Space, ←, ->, ↑, ↓ hoạt động trên cả cửa sổ

        self._wire()
        self._set_icon(self.btn_prev, "prev")
        self._set_icon(self.btn_back10, "back10")
        self._set_icon(self.btn_play, "play")
        self._set_icon(self.btn_fwd10, "fwd10")
        self._set_icon(self.btn_next, "next")
        self._set_icon(self.btn_repeat, "repeat_off")
        self._set_icon(self.btn_mute, "vol")
        self._init_neon()

        self._msg_timer = QTimer(self)
        self._msg_timer.setSingleShot(True)
        self._msg_timer.timeout.connect(lambda: self.msg.setText(""))
        controls.message.connect(self.show_msg)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(150)
        self._vol_timer = QTimer(self)
        self._vol_timer.timeout.connect(self._poll_volume)
        self._vol_timer.start(1000)

    # --- nạp giao diện ---
    def _load_ui(self):
        loader = QUiLoader()
        loader.setWorkingDirectory(QDir(UI_DIR))      # để tìm đúng đường dẫn icon trong .ui
        from PySide6.QtCore import QFile, QIODevice
        f = QFile(UI_FILE)
        if f.open(QIODevice.ReadOnly):
            ui, err = None, ""
            try:
                ui = loader.load(f, self)
            except RuntimeError as e:            # QUiLoader ném lỗi khi file .ui hỏng (không trả về None)
                err = str(e)
            f.close()
            if ui is not None:
                return ui
            err = (loader.errorString() or err or "file .ui không hợp lệ").strip()
        else:
            err = f"không mở được {UI_FILE}"
        box = QLabel(f"Không nạp được giao diện ui/player.ui:\n{err}\n\nHãy kiểm tra file bằng Qt Designer.")
        box.setWordWrap(True)
        box.setAlignment(Qt.AlignCenter)
        return box

    def _on(self, widget, signal, fn):
        sig = getattr(widget, signal, None)
        if sig is not None and hasattr(sig, "connect"):
            sig.connect(fn)

    def _wire(self):
        self._on(self.btn_prev, "clicked", lambda: self.controls.do("prev"))
        self._on(self.btn_back10, "clicked", lambda: self._rel(-10))
        self._on(self.btn_play, "clicked", lambda: self.controls.do("play_pause"))
        self._on(self.btn_fwd10, "clicked", lambda: self._rel(+10))
        self._on(self.btn_next, "clicked", lambda: self.controls.do("next"))
        self._on(self.btn_repeat, "clicked", lambda: self.controls.cycle_repeat())
        self._on(self.btn_mute, "clicked", lambda: self._toggle_mute())
        self._on(self.time_current, "clicked", lambda: self._jump_dialog())
        self._on(self.seek, "sliderPressed", lambda: setattr(self, "_seeking", True))
        self._on(self.seek, "sliderReleased", self._seek_released)
        self._on(self.vol, "sliderPressed", lambda: setattr(self, "_vol_dragging", True))
        self._on(self.vol, "sliderReleased", lambda: setattr(self, "_vol_dragging", False))
        self._on(self.vol, "valueChanged", self._vol_changed)
        self._on(self.lyrics, "itemClicked", self._lyric_clicked)
        self._on(self.btn_offset_minus, "clicked", lambda: self._shift_offset(-100))   # lời muộn hơn
        self._on(self.btn_offset_plus, "clicked", lambda: self._shift_offset(+100))    # lời sớm hơn

    # --- icon ---
    def _icon(self, key):
        if key not in self._icon_cache:
            path = os.path.join(
                ICON_DIR,
                ICONS.get(key, key) + ".svg"
            )

            icon = QIcon()

            if os.path.isfile(path):
                renderer = QSvgRenderer(path)

                if renderer.isValid():
                    pixmap = QPixmap(96, 96)
                    pixmap.fill(Qt.GlobalColor.transparent)

                    painter = QPainter(pixmap)
                    renderer.render(painter)
                    painter.end()

                    icon = QIcon(pixmap)

            print(f"[ICON] {key} | Null: {icon.isNull()}")

            self._icon_cache[key] = icon

        return self._icon_cache[key]

    def _set_icon(self, button, key):
        """Đặt icon theo trạng thái; thiếu file icon thì dùng chữ thay thế."""
        if not hasattr(button, "setIcon") or button is MISSING:
            return
        if button.property("_icon_key") == key:
            return
        button.setProperty("_icon_key", key)
        ic = self._icon(key)
        if ic.isNull():
            button.setIcon(QIcon())
            button.setText(FALLBACK_TEXT.get(key, key))
        else:
            button.setIcon(ic)
            button.setText("")

    def show_msg(self, text):
        self.msg.setText(text)
        self._msg_timer.start(7000)

    # --- nền theo ảnh bìa ---
    def _apply_bg(self, img):
        if not DYNAMIC_BACKGROUND or self.ui is None:
            return
        c = dominant_color(img) if img is not None and not img.isNull() else QColor(32, 32, 44)
        self.ui.setAutoFillBackground(True)
        pal = self.ui.palette()
        pal.setColor(QPalette.Window, c)
        self.ui.setPalette(pal)

    def showEvent(self, ev):
        super().showEvent(ev)
        if sys.platform == "win32":      # title bar tối (Windows 10/11)
            try:
                import ctypes
                ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()), 20, ctypes.byref(ctypes.c_int(1)), 4)
            except Exception:
                pass

    # --- hiệu ứng neon ---
    def neon_hex(self):
        """Màu neon đang dùng (cố định, hoặc màu rực nhất của ảnh bìa)."""
        return neon.current_color(self.cfg, self.state)

    def _init_neon(self):
        self._neon = None
        self._neon_anim = None
        self._cover_fx = None
        self._cover_src = None
        self._cover_base = 0.45
        self._neon_sig = None
        self._neon_from, self._neon_to = {}, -1
        lw = self.lyrics
        if lw is not MISSING and hasattr(lw, "setItemDelegate"):
            self._neon = NeonLyricDelegate(self)
            lw.setItemDelegate(self._neon)
            self._neon_anim = QVariantAnimation(self)
            self._neon_anim.setStartValue(0.0)
            self._neon_anim.setEndValue(1.0)
            self._neon_anim.setEasingCurve(QEasingCurve.OutCubic)
            self._neon_anim.valueChanged.connect(self._neon_step)
        if self.cover is not MISSING and hasattr(self.cover, "setGraphicsEffect"):
            self._cover_fx = QGraphicsDropShadowEffect(self.cover)
            self._cover_fx.setOffset(0, 0)
            self.cover.setGraphicsEffect(self._cover_fx)
            self._cover_anim = QVariantAnimation(self)
            self._cover_anim.setDuration(NEON_COVER_PULSE_MS)
            self._cover_anim.setEasingCurve(QEasingCurve.OutCubic)
            self._cover_anim.valueChanged.connect(self._cover_apply)
        if self._neon is not None or self._cover_fx is not None:
            self._neon_timer = QTimer(self)               # timer cho chữ quét sáng, đèn thở và đồng bộ cấu hình
            self._neon_timer.timeout.connect(self._neon_tick)
            self._neon_timer.start(33)
            self._neon_sync(force=True)

    def _neon_sync(self, force=False):
        """Áp lại cấu hình neon khi có thay đổi."""
        c = self.cfg
        sig = (c.neon_player, c.neon_cover, round(c.neon_strength, 2), self.neon_hex())
        if sig == self._neon_sig and not force:
            return
        old = self._neon_sig
        self._neon_sig = sig
        if self._cover_fx is not None:
            self._cover_fx.setEnabled(c.neon_player and c.neon_cover)
            self._cover_apply(self._cover_base)
            if old is None or (old[1], old[3], old[0]) != (sig[1], sig[3], sig[0]):
                self._render_cover()
        if self._neon is not None:
            self.lyrics.viewport().update()

    def _render_cover(self):
        """Vẽ lại ảnh bìa bo góc (kèm viền neon nếu đang bật)."""
        if self._cover_src is None or self.cover is MISSING:
            return
        sz = self.cover.size()
        w, h = (sz.width() or 320), (sz.height() or 320)
        outline = self.neon_hex() if (self.cfg.neon_player and self.cfg.neon_cover) else None
        self.cover.setPixmap(rounded_pixmap(self._cover_src, w, h, COVER_RADIUS, outline))

    def _neon_reset(self):
        """Tắt hết các dòng đang sáng (đổi bài hoặc xóa danh sách lời)."""
        if self._neon is not None:
            self._neon_anim.stop()
            self._neon.levels.clear()
            self._neon.sung.clear()
            self._neon_from, self._neon_to = {}, -1

    def _neon_switch(self, row):
        """Dòng `row` bắt đầu được hát: nó sáng dần lên, dòng trước đó tắt dần."""
        if self._neon is None:
            return
        self._neon_anim.stop()
        self._neon_anim.setDuration(max(60, int(self.cfg.neon_fade_ms)))
        self._neon_from = {r: l for r, l in self._neon.levels.items() if l > 0.01}
        self._neon_to = row
        self._neon_anim.start()
        self._cover_pulse()

    def _neon_step(self, t):
        d, new = self._neon, self._neon_to
        levels = {}
        for r, l in self._neon_from.items():
            if r != new:
                levels[r] = l * (1.0 - t)
        if new >= 0:
            start = self._neon_from.get(new, 0.0)
            levels[new] = start + (1.0 - start) * t
        d.levels = {r: l for r, l in levels.items() if l > 0.005}
        self.lyrics.viewport().update()

    def _neon_tick(self):
        """Mỗi ~33ms: đồng bộ cấu hình, cập nhật vị trí chữ đã hát, vẽ lại đúng các dòng đang sáng."""
        self._neon_sync()
        d = self._neon
        if d is None:
            return
        c = self.cfg
        d.sung = {}
        playing = False
        if c.neon_player and c.neon_karaoke and self._last_idx >= 0:
            v = self.state.view(self._offset_s())
            if v and v["idx"] >= 0 and v["idx"] < len(v["lines"]):
                playing = v["playing"]
                d.sung[v["idx"] + self._lyr_offset] = neon.sung_chars(v["lines"][v["idx"]], v["line_t"], v["line_dur"])
        if not (c.neon_player and d.levels and self.isVisible()):
            return
        anim = self._neon_anim.state() == QVariantAnimation.Running
        if c.neon_breath > 0 or playing or anim:
            vp = self.lyrics.viewport()
            for r in list(d.levels):
                it = self.lyrics.item(r)
                if it is not None:
                    vp.update(self.lyrics.visualItemRect(it).adjusted(-14, -14, 14, 14))

    def _cover_apply(self, level):
        fx = self._cover_fx
        if fx is None:
            return
        level = max(0.0, min(1.0, float(level)))
        c = QColor(self.neon_hex())
        c.setAlpha(int(min(255, (70 + 185 * level) * self.cfg.neon_strength)))
        fx.setColor(c)
        fx.setBlurRadius(26 + 34 * level)

    def _cover_pulse(self):
        if self._cover_fx is None:
            return
        self._cover_anim.stop()
        self._cover_anim.setStartValue(1.0)
        self._cover_anim.setEndValue(self._cover_base)
        self._cover_anim.start()

    def _neon_idle(self, playing):
        """Ảnh bìa sáng vừa khi đang phát, tối khi tạm dừng."""
        base = 0.45 if playing else 0.15
        if self._cover_fx is not None and base != self._cover_base:
            self._cover_base = base
            if self._cover_anim.state() != QVariantAnimation.Running:
                self._cover_apply(base)

    # --- lệch thời gian lời (bài đang phát) ---
    def _offset_s(self):
        """Lệch tổng (giây): lệch chung trong Cài đặt + lệch riêng bài đang phát. Dương = lời hiện sớm hơn."""
        return (self.cfg.offset_ms + self.offsets.get(self.state.song_key())) / 1000.0

    def _shift_offset(self, ms):
        key = self.state.song_key()
        if not key:
            self.show_msg("Chưa có bài đang phát.")
            return
        cur = self.offsets.get(key) + ms
        self.offsets.set(key, cur)
        self._show_offset()
        self.show_msg(f"Lệch bài này: {cur:+d} ms (đã nhớ)")

    def _show_offset(self):
        key = self.state.song_key()
        v = self.offsets.get(key) if key else None
        self.lbl_offset.setText("Lệch lời: —" if v is None else (f"Lệch lời: {v:+d} ms" if v else "Lệch lời: 0 ms"))

    # --- xử lý nhạc ---
    def _pos(self):
        v = self.state.view()
        return (v["position"], v["duration"]) if v else (0.0, 0.0)

    def _rel(self, d):
        pos, dur = self._pos()
        self.controls.do("seek", min(max(pos + d, 0.0), dur or pos + d))

    def _seek_released(self):
        self._seeking = False
        self.controls.do("seek", self.seek.value() / 10.0)

    def _jump_dialog(self):
        text, ok = QInputDialog.getText(self, "Nhảy tới", "Thời điểm (phút:giây, ví dụ 1:23):")
        if ok:
            t = parse_time(text)
            if t is None:
                self.show_msg("Định dạng không đúng. Nhập dạng 1:23 hoặc số giây.")
            else:
                self.controls.do("seek", t)

    def _lyric_clicked(self, item):
        row = self.lyrics.row(item) - self._lyr_offset
        if 0 <= row < len(self._lyr_times):
            self.controls.do("seek", self._lyr_times[row] + 0.05)

    def _app(self):
        v = self.state.view()
        return v["app"] if v else ""

    def _vol_changed(self, val):
        if self._vol_silent:
            return
        if not audio.set_volume(self._app(), val / 100.0):
            if not self.controls.volume_api(val):
                self.show_msg("Không chỉnh được âm lượng. Cài pycaw (đã có trong requirements) "
                              "hoặc kết nối Spotify API (cần Premium).")

    def _toggle_mute(self):
        cur = audio.get_volume(self._app())
        if cur is None or not audio.set_mute(self._app(), not cur[1]):
            self.show_msg("Không tắt tiếng được (không tìm thấy phiên âm thanh của ứng dụng này).")

    def _poll_volume(self):
        if not self.isVisible() or self._vol_dragging:
            return
        cur = audio.get_volume(self._app())
        if cur is None:
            self.vol.setToolTip("Chưa đọc được âm lượng của ứng dụng này; kéo thanh vẫn thử chỉnh.")
            return
        self._vol_silent = True
        self.vol.setValue(int(round(cur[0] * 100)))
        self._vol_silent = False
        self._set_icon(self.btn_mute, "mute" if cur[1] else "vol")

    # --- cập nhật định kỳ ---
    def _tick(self):
        if not self.isVisible():
            return
        v = self.state.view()
        for btn, act in ((self.btn_prev, "prev"), (self.btn_next, "next"), (self.btn_play, "play_pause"),
                         (self.btn_back10, "seek"), (self.btn_fwd10, "seek"), (self.btn_repeat, "repeat")):
            ok, why = self.controls.can(act)
            btn.setEnabled(ok)
            btn.setToolTip(why)
        ok_seek, why = self.controls.can("seek")
        self.seek.setEnabled(ok_seek)
        self.seek.setToolTip(why)
        self.time_current.setEnabled(ok_seek)
        if v is None:
            self.title.setText("Chưa có nhạc đang phát")
            self.artist.setText("")
            return
        self.title.setText(v["title"])
        self.artist.setText(v["artist"])
        self._set_icon(self.btn_play, "pause" if v["playing"] else "play")
        self._set_icon(self.btn_repeat, {"all": "repeat_all", "one": "repeat_one"}.get(
            self.controls.repeat_mode(), "repeat_off"))
        pos, dur = v["position"], v["duration"]
        self.time_current.setText(fmt_time(pos))
        self.time_total.setText(fmt_time(dur))
        self.seek.setMaximum(max(1, int(dur * 10)))
        if not self._seeking:
            self.seek.blockSignals(True)
            self.seek.setValue(int(pos * 10))
            self.seek.blockSignals(False)
        if v["cover_ver"] != self._cover_ver:
            self._cover_ver = v["cover_ver"]
            img = QImage()
            if v["cover"] and img.loadFromData(v["cover"]):
                self._cover_src = QPixmap.fromImage(img)
                self._neon_sync()
                self._render_cover()
                self._apply_bg(img)
            else:
                self._cover_src = None
                self.cover.setPixmap(QPixmap())
                self.cover.setText("♪")
                self._apply_bg(None)
        self._neon_idle(v["playing"])
        self._show_offset()
        self._sync_lyrics(v)

    def _sync_lyrics(self, v):
        key, status, lines = self.state.lyrics_snapshot()
        sig = (key, status, len(lines))
        if sig != self._lyr_sig:
            self._lyr_sig = sig
            self._last_idx = -2
            self._big_item = None
            self._neon_reset()
            self.lyrics.clear()
            self._lyr_times, self._lyr_offset = [t for t, _ in lines], 0
            if not lines:
                msg = {"loading": "Đang tìm lời…", "none": "Không tìm thấy lời cho bài này.",
                       "error": "Lỗi tải lời (kiểm tra mạng)."}.get(status, "")
                if msg:
                    self._add_note(msg)
            else:
                if status == "estimated":
                    self._add_note(ESTIMATED_NOTE)
                    self._lyr_offset = 1
                for _, text in lines:
                    self.lyrics.addItem(QListWidgetItem(text if text.strip() else "♪"))
        idx = self.state.view(self._offset_s())["idx"]          # chỉ số dòng đang hát (đã cộng lệch)
        row = idx + self._lyr_offset if idx >= 0 else -1
        if row != self._last_idx and self.lyrics.count():
            self._last_idx = row
            if 0 <= row < self.lyrics.count():
                self.lyrics.setCurrentRow(row)               # dòng đang hát là dòng được chọn, màu set trong QSS (::item:selected)
                self._style_current(row)
                self._neon_switch(row)
                self.lyrics.scrollToItem(self.lyrics.item(row), self.lyrics.ScrollHint.PositionAtCenter)
            else:
                self.lyrics.setCurrentRow(-1)
                self._style_current(-1)
                self._neon_switch(-1)

    def _style_current(self, row):
        """QSS không đổi được cỡ chữ từng dòng nên phóng to dòng đang hát ở đây."""
        prev = getattr(self, "_big_item", None)
        if prev is not None:
            prev.setData(Qt.FontRole, None)
            self._big_item = None
        if row < 0 or self.lyrics.item(row) is None or (self.lyrics.item(row).flags() == Qt.NoItemFlags):
            return
        it = self.lyrics.item(row)
        f = QFont(self.lyrics.font())
        if f.pixelSize() > 0:
            f.setPixelSize(max(6, int(round(f.pixelSize() * CURRENT_LINE_SCALE))))
        else:
            f.setPointSizeF(f.pointSizeF() * CURRENT_LINE_SCALE)
        f.setBold(CURRENT_LINE_BOLD)
        it.setFont(f)
        self._big_item = it

    def _add_note(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.NoItemFlags)
        self.lyrics.addItem(it)
        self._lyr_offset = 0

    # --- phím trong cửa sổ ---
    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key_Space:
            self.controls.do("play_pause")
        elif k == Qt.Key_Left:
            self.controls.do("prev")
        elif k == Qt.Key_Right:
            self.controls.do("next")
        elif k in (Qt.Key_Up, Qt.Key_Down):
            self.vol.setValue(max(0, min(100, self.vol.value() + (5 if k == Qt.Key_Up else -5))))
        elif k == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(ev)
