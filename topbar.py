import re
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import QWidget

import winutil
from overlay import reveal_span

BASE_W, BASE_H = 480, 46


def source_kind(app):
    a = (app or "").lower()
    if "spotify" in a:
        return "spotify"
    if any(k in a for k in ("chrome", "msedge", "firefox", "brave", "opera", "youtube", "vivaldi")):
        return "youtube"
    return "generic"


class TopBar(QWidget):
    """Thanh nhỏ bo tròn ở trên cùng: bài đang phát / lời karaoke, đồng hồ, FPS, ping."""
    edit_finished = Signal()

    def __init__(self, cfg, state, offsets):
        super().__init__()
        self.cfg, self.state, self.offsets = cfg, state, offsets
        self._edit = False
        self._drag = None
        self._paused_at = None
        self._cover_ver, self._cover_pm = -1, None
        self.ping_ms = None
        self._ping_stop = threading.Event()
        self._ping_thread = None
        self.fps_source = None            # hàm trả về số FPS để hiển thị
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.reposition()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(50)
        self.top_timer = QTimer(self)
        self.top_timer.timeout.connect(lambda: winutil.force_topmost(self))
        self.top_timer.start(1500)
        self.apply_config()

    # --- cửa sổ ---
    def reposition(self):
        c = self.cfg
        screens = QGuiApplication.screens()
        g = screens[min(max(c.screen, 0), len(screens) - 1)].geometry()
        w, h = int(BASE_W * c.top_bar_scale), int(BASE_H * c.top_bar_scale)
        x = g.x() + int(c.top_bar_fx * g.width()) - w // 2
        x = max(g.x(), min(x, g.x() + g.width() - w))
        self.setGeometry(x, g.y() + c.top_bar_y, w, h)

    def apply_config(self):
        self.reposition()
        want = (self.cfg.enabled and self.cfg.top_bar) or self._edit
        if want and not self.isVisible():
            self.show()
            winutil.apply_native(self, self._edit)
        elif not want and self.isVisible():
            self.hide()
        self._sync_ping()
        self.update()

    def set_edit(self, on):
        if on == self._edit:
            return
        self._edit = on
        winutil.set_input_mode(self, through=not on)       # attribute chuột trước rồi mới tới flag
        if on or (self.cfg.enabled and self.cfg.top_bar):
            self.show()
            winutil.apply_native(self, on)
        else:
            self.hide()
        self.update()

    # --- ping ---
    def _sync_ping(self):
        want = self.cfg.top_bar and self.cfg.top_bar_ping and bool(self.cfg.ping_host.strip())
        if want and (self._ping_thread is None or not self._ping_thread.is_alive()):
            self._ping_stop.clear()
            self._ping_thread = threading.Thread(target=self._ping_loop, daemon=True)
            self._ping_thread.start()
        elif not want:
            self._ping_stop.set()
            self.ping_ms = None

    def _ping_loop(self):
        while not self._ping_stop.is_set():
            host = self.cfg.ping_host.strip()
            if not re.fullmatch(r"[A-Za-z0-9.\-:]{1,253}", host or ""):
                self.ping_ms = None
            else:
                try:
                    if sys.platform == "win32":
                        cmd = ["ping", "-n", "1", "-w", "1000", host]
                        flags = 0x08000000
                    else:
                        cmd, flags = ["ping", "-c", "1", "-W", "1", host], 0
                    out = subprocess.run(cmd, capture_output=True, text=True, timeout=3,
                                         creationflags=flags).stdout
                    m = re.search(r"[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", out)
                    self.ping_ms = int(float(m.group(1).replace(",", "."))) if m else None
                except Exception:
                    self.ping_ms = None
            self._ping_stop.wait(4.0)

    # --- logic hiển thị ---
    def _view(self):
        return self.state.view((self.cfg.offset_ms + self.offsets.get(self.state.song_key())) / 1000.0)

    def tick(self):
        c = self.cfg
        if not self.isVisible() and not (c.enabled and c.top_bar):
            return
        v = self._view()
        now = time.monotonic()
        if v is not None and not v["playing"]:
            if self._paused_at is None:
                self._paused_at = now
        else:
            self._paused_at = None
        show = True
        if not self._edit:
            if v is None and c.top_bar_only_playing:
                show = False
            if v is not None and not v["playing"] and c.top_bar_hide_paused \
                    and self._paused_at is not None and now - self._paused_at > 4.0:
                show = False
        if show != self.isVisible() and c.enabled and c.top_bar:
            self.setVisible(show)
            if show:
                winutil.apply_native(self, self._edit)
        if self.isVisible():
            self.update()

    # --- vẽ ---
    def _cover(self, v):
        if v is None or not v["cover"]:
            return None
        if v["cover_ver"] != self._cover_ver:
            pm = QPixmap()
            pm.loadFromData(v["cover"])
            self._cover_pm = pm if not pm.isNull() else None
            self._cover_ver = v["cover_ver"]
        return self._cover_pm

    def _logo(self, p, kind, r):
        """Logo nhỏ vẽ bằng QPainter (r = hình chữ nhật)."""
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if kind == "spotify":
            p.setBrush(QColor("#1DB954"))
            p.setPen(Qt.NoPen)
            p.drawEllipse(r)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#0b2b16"), max(1.2, r.width() * 0.09), Qt.SolidLine, Qt.RoundCap))
            for i, k in enumerate((0.30, 0.50, 0.70)):
                w = r.width() * (0.62 - i * 0.08)
                y = r.y() + r.height() * k
                path = QPainterPath()
                path.moveTo(r.center().x() - w / 2, y + 1)
                path.quadTo(r.center().x(), y - r.height() * 0.12, r.center().x() + w / 2, y + 1)
                p.drawPath(path)
        elif kind == "youtube":
            p.setBrush(QColor("#FF0033"))
            p.setPen(Qt.NoPen)
            rr = QRectF(r.x(), r.y() + r.height() * 0.15, r.width(), r.height() * 0.7)
            p.drawRoundedRect(rr, rr.height() * 0.3, rr.height() * 0.3)
            tri = QPainterPath()
            tri.moveTo(rr.center().x() - rr.width() * 0.12, rr.center().y() - rr.height() * 0.25)
            tri.lineTo(rr.center().x() + rr.width() * 0.16, rr.center().y())
            tri.lineTo(rr.center().x() - rr.width() * 0.12, rr.center().y() + rr.height() * 0.25)
            tri.closeSubpath()
            p.setBrush(QColor("white"))
            p.drawPath(tri)
        else:
            p.setBrush(QColor(255, 255, 255, 40))
            p.setPen(Qt.NoPen)
            p.drawEllipse(r)
            f = QFont("Segoe UI Symbol")
            f.setPixelSize(int(r.height() * 0.7))
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignCenter, "♪")
        p.restore()

    def paintEvent(self, _):
        c = self.cfg
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        s = c.top_bar_scale
        W, H = self.width(), self.height()
        v = self._view()
        if self._edit and v is None:
            v = {"title": "Tên bài hát", "artist": "Ca sĩ", "app": "spotify", "playing": True,
                 "lines": ["Đây là lời đang hát"], "idx": 0, "line_t": 1.0, "line_dur": 4.0,
                 "cover": None, "cover_ver": 0, "status": "found", "key": "x"}
        dim = 1.0
        if v is not None and not v["playing"] and c.top_bar_dim_idle:
            dim = 0.45
        p.setOpacity(dim)
        main, a, b = c.colors()
        accent = QColor(a)
        # nền
        bg = QColor(14, 14, 22, 220)
        p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 110), 1.2 * s))
        p.setBrush(bg)
        rect = QRectF(1, 1, W - 2, H - 2)
        p.drawRoundedRect(rect, H / 2, H / 2)
        pad = 6 * s
        d = H - 2 * pad
        # ảnh bìa / logo
        x = pad + 2
        cover = self._cover(v) if c.top_bar_cover else None
        box = QRectF(x, pad, d, d)
        kind = source_kind(v["app"]) if v else "generic"
        if cover is not None:
            path = QPainterPath()
            path.addEllipse(box)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(box.toRect(), cover.scaled(int(d), int(d), Qt.KeepAspectRatioByExpanding,
                                                       Qt.SmoothTransformation))
            p.restore()
            self._logo(p, kind, QRectF(box.right() - d * 0.42, box.bottom() - d * 0.42, d * 0.42, d * 0.42))
        else:
            self._logo(p, kind, box)
        x = box.right() + 10 * s
        # chip bên phải
        font = QFont(c.font_family)
        font.setBold(True)
        font.setPixelSize(max(9, int(13 * s)))
        p.setFont(font)
        fm = QFontMetrics(font)
        chips = []
        if c.top_bar_clock:
            chips.append(time.strftime("%H:%M"))
        if c.top_bar_ping and self.ping_ms is not None:
            chips.append(f"{self.ping_ms} ms")
        if c.top_bar_fps and self.fps_source is not None:
            chips.append(f"UI {self.fps_source()}")
        right = W - pad - 10 * s
        for text in reversed(chips):
            w = fm.horizontalAdvance(text)
            p.setPen(QColor(255, 255, 255, 190))
            p.drawText(QPointF(right - w, H / 2 + fm.ascent() / 2 - 1), text)
            right -= w + 14 * s
        # văn bản chính
        avail = max(20, int(right - x))
        baseline = H / 2 + fm.ascent() / 2 - 1
        title = v["title"] if v else "Chưa có nhạc đang phát"
        name = f'{title} — {v["artist"]}' if v and v["artist"] else title
        if c.top_bar_style == "karaoke" and v and v["lines"] and v["idx"] >= 0 \
                and v["lines"][v["idx"]].strip():
            line = v["lines"][v["idx"]]
            shown = fm.elidedText(line, Qt.ElideRight, avail)
            p.setPen(QColor(255, 255, 255, 120))
            p.drawText(QPointF(x, baseline), shown)
            words = line.split(" ") if " " in line else list(line)
            span = reveal_span(line, v["line_dur"])
            total = sum(len(w) for w in words) or 1
            n, cum = 0, 0
            for w in words:
                if v["line_t"] >= (cum / total) * span:
                    n += 1
                cum += len(w)
            sep = " " if " " in line else ""
            done = sep.join(words[:n])
            wpx = min(fm.horizontalAdvance(done), avail)
            if wpx > 0:
                p.save()
                p.setClipRect(QRectF(x, 0, wpx, H))
                p.setPen(QColor(main))
                p.drawText(QPointF(x, baseline), shown)
                p.restore()
        else:
            p.setPen(QColor(main))
            p.drawText(QPointF(x, baseline), fm.elidedText(name, Qt.ElideRight, avail))
        if self._edit:
            p.setOpacity(1.0)
            p.setPen(QPen(QColor(255, 255, 255, 200), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect, H / 2, H / 2)
        p.end()

    # --- chế độ chỉnh vị trí ---
    def mousePressEvent(self, ev):
        if self._edit and ev.button() == Qt.LeftButton:
            self._drag = ev.globalPosition().toPoint()

    def mouseMoveEvent(self, ev):
        if self._edit and self._drag is not None:
            pos = ev.globalPosition().toPoint()
            dx, dy = pos.x() - self._drag.x(), pos.y() - self._drag.y()
            self._drag = pos
            screens = QGuiApplication.screens()
            g = screens[min(max(self.cfg.screen, 0), len(screens) - 1)].geometry()
            self.cfg.top_bar_fx = max(0.0, min(1.0, self.cfg.top_bar_fx + dx / g.width()))
            self.cfg.top_bar_y = max(0, min(g.height() - 40, self.cfg.top_bar_y + dy))
            self.reposition()

    def mouseReleaseEvent(self, ev):
        self._drag = None
        if self._edit:
            self.cfg.save()

    def wheelEvent(self, ev):
        if self._edit:
            step = 0.05 if ev.angleDelta().y() > 0 else -0.05
            self.cfg.top_bar_scale = round(max(0.6, min(2.0, self.cfg.top_bar_scale + step)), 2)
            self.reposition()
            self.cfg.save()
            self.update()

    def keyPressEvent(self, ev):
        if self._edit and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self.edit_finished.emit()
