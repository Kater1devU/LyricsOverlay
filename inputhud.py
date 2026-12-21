"""Widget hiện phím và chuột: icon bàn phím / chuột sáng lên khi bấm.

Chỉ giữ trạng thái "đang bấm hay không" trong bộ nhớ để vẽ độ sáng, không ghi lại hay gửi phím đi đâu.
Kiểu icons chỉ xem có phím nào đang bấm (không đọc là phím gì), kiểu detail chỉ kiểm tra các phím trong danh sách.
Lấy trạng thái qua GetAsyncKeyState nên không hook gì cả. Con lăn chuột đọc không được nên không hiện.
"""
import sys
import time

from PySide6.QtCore import QLineF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import winutil

CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")
KEYS = {"1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34, "5": 0x35,
        "Q": 0x51, "W": 0x57, "E": 0x45, "R": 0x52,
        "A": 0x41, "S": 0x53, "D": 0x44, "F": 0x46,
        "Shift": 0x10, "Ctrl": 0x11, "Space": 0x20}
MOUSE = {"mL": 0x01, "mR": 0x02, "mM": 0x04, "mM4": 0x05, "mM5": 0x06}   # tiền tố m để không trùng với phím R
# layout kiểu detail: (tên, x, y, w), chiều cao cố định 18
KEY_LAYOUT = ([(str(i + 1), 6 + i * 26, 6, 22) for i in range(5)]
              + [(k, 16 + i * 26, 28, 22) for i, k in enumerate("QWER")]
              + [(k, 22 + i * 26, 50, 22) for i, k in enumerate("ASDF")]
              + [("Shift", 6, 72, 34), ("Ctrl", 44, 72, 26), ("Space", 74, 72, 62)])
KEY_H = 18
CANVAS = {"icons": (150, 70), "detail": (222, 100)}
DECAY = 5.0          # tắt dần sau khi nhả phím (~0.2s)


class WinInput:
    """Hỏi Windows trạng thái phím/chuột hiện tại (không hook)."""

    def __init__(self):
        import ctypes
        self._f = ctypes.windll.user32.GetAsyncKeyState
        self._f.argtypes = [ctypes.c_int]
        self._f.restype = ctypes.c_short
        # tất cả phím trừ chuột, IME và packet
        self._all = [vk for vk in range(0x08, 0xFF) if vk not in (0xE5, 0xE7, 0xFF)]

    def is_down(self, vk):
        return bool(self._f(vk) & 0x8000)

    def any_key(self):
        f = self._f
        return any(f(vk) & 0x8000 for vk in self._all)


class NullInput:
    def is_down(self, vk):
        return False

    def any_key(self):
        return False


def make_source():
    if sys.platform == "win32":
        try:
            return WinInput()
        except Exception:
            pass
    return NullInput()


def _mix(a, b, t):
    return int(a + (b - a) * t)


class InputHud(QWidget):
    edit_finished = Signal()

    def __init__(self, cfg, source=None):
        super().__init__()
        self.cfg = cfg
        self.source = source or make_source()
        self.levels = {}
        self._last_t = time.monotonic()
        self._edit = False
        self._drag = None
        self._applied_mode = None
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.reposition()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.top_timer = QTimer(self)
        self.top_timer.timeout.connect(lambda: winutil.force_topmost(self))
        self.top_timer.start(1500)
        self.apply_config()

    # --- cửa sổ ---
    def _style(self):
        return self.cfg.ih_style if self.cfg.ih_style in CANVAS else "icons"

    def _scale(self):
        return self.cfg.ih_size / float(CANVAS[self._style()][1])

    def _flags(self):
        through = not self._edit
        # đặt attribute chuột trước, không thì Qt giữ lại cờ TransparentForInput (xem winutil.set_input_mode)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, through)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | ((Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput) if through else Qt.Widget))

    def reposition(self):
        c = self.cfg
        lw, lh = CANVAS[self._style()]
        s = self._scale()
        w, h = int(lw * s), int(lh * s)
        screens = QGuiApplication.screens()
        g = screens[min(max(c.screen, 0), len(screens) - 1)].geometry()
        m = int(c.ih_margin)
        corner = c.ih_corner if c.ih_corner in CORNERS else "bottom_right"
        x = g.x() + m if corner.endswith("left") else g.x() + g.width() - w - m
        y = g.y() + m if corner.startswith("top") else g.y() + g.height() - h - m
        x = max(g.x(), min(x + c.ih_dx, g.x() + g.width() - w))
        y = max(g.y(), min(y + c.ih_dy, g.y() + g.height() - h))
        self.setGeometry(x, y, w, h)

    def apply_config(self):
        want = (self.cfg.enabled and self.cfg.input_hud) or self._edit
        mode = "edit" if self._edit else "through"
        changed = mode != self._applied_mode
        if changed:
            self._flags()
            self._applied_mode = mode
        self.reposition()
        if want:
            if changed or not self.isVisible():
                self.show()
                winutil.apply_native(self, self._edit)
        elif self.isVisible():
            self.hide()
        self.update()

    def set_edit(self, on):
        if on == self._edit:
            return
        self._edit = on
        self.apply_config()
        if on:
            self.activateWindow()
            self.setFocus()

    # --- đọc phím / chuột ---
    def _update_levels(self, now):
        dt = min(0.1, now - self._last_t)
        self._last_t = now
        src, down = self.source, {}
        if self._style() == "icons":
            down["kbd"] = src.any_key()
            down["mouse"] = any(src.is_down(v) for v in MOUSE.values())
        else:
            for name, vk in KEYS.items():
                down[name] = src.is_down(vk)
            for name, vk in MOUSE.items():
                down[name] = src.is_down(vk)
        changed = False
        for k, d in down.items():
            old = self.levels.get(k, 0.0)
            new = 1.0 if d else max(0.0, old - dt * DECAY)
            if new != old:
                changed = True
            self.levels[k] = new
        return changed

    def tick(self):
        if not self.isVisible():
            return
        if self._update_levels(time.monotonic()) or self._edit:
            self.update()

    def activity(self):
        names = ("kbd", "mouse") if self._style() == "icons" else list(KEYS) + list(MOUSE)
        return max((self.levels.get(n, 0.0) for n in names), default=0.0)

    # --- vẽ ---
    def _fill(self, level, accent):
        return QColor(_mix(255, accent.red(), level), _mix(255, accent.green(), level),
                      _mix(255, accent.blue(), level), _mix(34, 235, level))

    def _glow(self, p, path, level, accent):
        if level <= 0.03:
            return
        p.setBrush(Qt.NoBrush)
        for w, al in ((9, 34), (5, 70)):
            col = QColor(accent.red(), accent.green(), accent.blue(), int(al * level))
            p.setPen(QPen(col, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)

    def _draw_key(self, p, rect, label, level, accent):
        path = QPainterPath()
        path.addRoundedRect(rect, 4, 4)
        self._glow(p, path, level, accent)
        p.setBrush(self._fill(level, accent))
        p.setPen(QPen(QColor(255, 255, 255, 70 + int(120 * level)), 1))
        p.drawPath(path)
        f = QFont(self.cfg.font_family)
        f.setBold(True)
        f.setPixelSize(10 if len(label) > 2 else 11)
        p.setFont(f)
        dark = level > 0.5 and accent.lightness() > 150
        p.setPen(QColor(0, 0, 0, 230) if dark else QColor(255, 255, 255, int(150 + 100 * level)))
        p.drawText(rect, Qt.AlignCenter, label)

    def _mouse_body(self, x, y, w, h):
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, w, h), w * 0.5, w * 0.5)
        return path

    def _draw_mouse(self, p, x, y, w, h, accent, parts, detail):
        """parts: {'L': level, 'R': level, 'M': level, 'body': level} (body dùng cho kiểu icons)."""
        body = self._mouse_body(x, y, w, h)
        bl = parts.get("body", 0.0)
        self._glow(p, body, max(bl, *(parts.get(k, 0.0) for k in ("mL", "mR", "mM"))), accent)
        p.setPen(QPen(QColor(255, 255, 255, 80 + int(110 * bl)), 1.2))
        p.setBrush(self._fill(bl, accent) if not detail else QColor(255, 255, 255, 22))
        p.drawPath(body)
        if detail:
            p.save()
            p.setClipPath(body)
            half = w / 2.0
            for key, rx in (("mL", x), ("mR", x + half + 1)):
                lv = parts.get(key, 0.0)
                p.setPen(Qt.NoPen)
                p.setBrush(self._fill(lv, accent))
                p.drawRect(QRectF(rx, y, half - 1, h * 0.44))
            p.restore()
            lvm = parts.get("mM", 0.0)
            wheel = QRectF(x + half - 3, y + h * 0.10, 6, h * 0.22)
            p.setPen(QPen(QColor(255, 255, 255, 110), 1))
            p.setBrush(self._fill(lvm, accent))
            p.drawRoundedRect(wheel, 3, 3)
        # đường chia nút
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.drawLine(QLineF(x + w / 2.0, y + 1, x + w / 2.0, y + h * 0.42))
        p.drawLine(QLineF(x + 2, y + h * 0.44, x + w - 2, y + h * 0.44))

    def paintEvent(self, _):
        c = self.cfg
        if not c.enabled and not self._edit:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        style = self._style()
        lw, lh = CANVAS[style]
        act = self.activity()
        if self._edit:
            lv = {"kbd": 1.0, "mouse": 1.0, "W": 1.0, "A": 1.0, "mL": 1.0}
            lv.update({k: v for k, v in self.levels.items() if v > 0})
        else:
            lv = self.levels
        alpha = 1.0 if (c.ih_show_idle or self._edit) else min(1.0, act * 1.5)
        if alpha <= 0.01:
            p.end()
            return
        p.setOpacity(c.ih_opacity * alpha)
        p.scale(self._scale(), self._scale())
        main, a, b = c.colors()
        accent = QColor(a)
        if c.ih_bg or self._edit:
            bg = QPainterPath()
            bg.addRoundedRect(QRectF(0.5, 0.5, lw - 1, lh - 1), 10, 10)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(14, 14, 22, 150))
            p.drawPath(bg)
        if style == "icons":
            kl = lv.get("kbd", 0.0)
            kb = QPainterPath()
            kb.addRoundedRect(QRectF(8, 12, 100, 46), 8, 8)
            self._glow(p, kb, kl, accent)
            p.setPen(QPen(QColor(255, 255, 255, 80 + int(110 * kl)), 1.2))
            p.setBrush(self._fill(kl, accent) if kl > 0 else QColor(255, 255, 255, 22))
            p.drawPath(kb)
            keycol = QColor(255, 255, 255, 60 + int(120 * (1 - kl)))
            if kl > 0.5 and accent.lightness() > 150:
                keycol = QColor(0, 0, 0, 110)
            p.setPen(Qt.NoPen)
            p.setBrush(keycol)
            for row, (n, x0, kw) in enumerate(((9, 16, 8.0), (8, 20, 8.0))):
                for i in range(n):
                    p.drawRoundedRect(QRectF(x0 + i * 10.0 if row == 0 else x0 + i * 10.5, 20 + row * 11, kw, 7), 1.5, 1.5)
            p.drawRoundedRect(QRectF(34, 42, 52, 7), 1.5, 1.5)
            self._draw_mouse(p, 120, 8, 26, 54, accent, {"body": lv.get("mouse", 0.0)}, False)
        else:
            for name, x, y, w in KEY_LAYOUT:
                self._draw_key(p, QRectF(x, y, w, KEY_H), name, lv.get(name, 0.0), accent)
            self._draw_mouse(p, 158, 12, 46, 76, accent,
                             {"mL": lv.get("mL", 0.0), "mR": lv.get("mR", 0.0), "mM": lv.get("mM", 0.0)}, True)
            for name, yy in (("mM4", 52), ("mM5", 66)):
                self._draw_key(p, QRectF(150, yy, 7, 11), "", lv.get(name, 0.0), accent)
        if self._edit:
            p.setOpacity(1.0)
            p.setPen(QPen(QColor(255, 255, 255, 220), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(0.5, 0.5, lw - 1, lh - 1), 10, 10)
        p.end()

    # --- chỉnh vị trí ---
    def mousePressEvent(self, ev):
        if self._edit and ev.button() == Qt.LeftButton:
            self._drag = ev.globalPosition().toPoint()

    def mouseMoveEvent(self, ev):
        if self._edit and self._drag is not None:
            pos = ev.globalPosition().toPoint()
            self.cfg.ih_dx += pos.x() - self._drag.x()
            self.cfg.ih_dy += pos.y() - self._drag.y()
            self._drag = pos
            self.reposition()

    def mouseReleaseEvent(self, ev):
        self._drag = None
        if self._edit:
            self.cfg.save()

    def wheelEvent(self, ev):
        if self._edit:
            step = 6 if ev.angleDelta().y() > 0 else -6
            self.cfg.ih_size = max(50, min(240, self.cfg.ih_size + step))
            self.reposition()
            self.cfg.save()
            self.update()

    def keyPressEvent(self, ev):
        if self._edit and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self.edit_finished.emit()
