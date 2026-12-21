import math
import random
import re
import time
import zlib
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QGuiApplication, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QWidget

import neon
import winutil

TITLE_CARD_SECONDS = 6.0
WORD_FADE = 0.18
EXIT_SECONDS = 0.38
POP_SECONDS = 0.35
NOTES_TEXT = "♪  ♫  ♪"


def wrap(text, fm, maxw):
    if fm.horizontalAdvance(text) <= maxw:
        return [text]
    sep = " " if " " in text else ""
    tokens = text.split(" ") if sep else list(text)
    lines, cur = [], ""
    for t in tokens:
        trial = (cur + sep + t) if cur else t
        if cur and fm.horizontalAdvance(trial) > maxw:
            lines.append(cur)
            cur = t
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def reveal_span(text, line_dur, speed=1.0):
    """Thời gian (giây) để hiện hết các chữ của một câu."""
    n = len(text.split(" ")) if " " in text else len(text)
    span = max(0.25, min(line_dur * 0.7, max(0.5, 0.28 * n)))
    return max(0.15, span / max(speed, 0.25))


class Overlay(QWidget):
    """Cửa sổ trong suốt, luôn trên cùng, click xuyên qua, canh quanh tâm màn hình."""
    edit_finished = Signal()

    def __init__(self, cfg, state, offsets):
        super().__init__()
        self.cfg, self.state, self.offsets = cfg, state, offsets
        self.demo = False
        self._edit = False
        self._demo_before = False
        self._drag = None
        self._last_key = None
        self._cur = None                 # (pkey, text) đang hiện
        self._prev = None                # (pkey, text, thời điểm đổi)
        self._line_t0 = time.monotonic()
        self._toast = ("", 0.0)
        self._cache, self._scatter, self._warm = {}, {}, []
        # đo hiệu năng
        self.paint_ms = 0.0
        self.ui_fps = 0
        self.degrade = 0
        self._ticks, self._tick_t0, self._perf_check, self._degrade_t = 0, time.monotonic(), time.monotonic(), 0.0

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.reposition()
        if cfg.enabled:
            self.show()
            winutil.apply_native(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.top_timer = QTimer(self)
        self.top_timer.timeout.connect(lambda: winutil.force_topmost(self))
        self.top_timer.start(1500)

    # --- cửa sổ ---
    def reposition(self):
        cfg = self.cfg
        screens = QGuiApplication.screens()
        g = screens[min(max(cfg.screen, 0), len(screens) - 1)].geometry()
        lh = cfg.font_size * 1.4
        r = max(cfg.scatter_radius, cfg.line_offset + 3 * lh)
        w = int(min(g.width(), 2 * (r * 1.6 + cfg.font_size * 6) + 40))
        h = int(min(g.height(), 2 * (r + cfg.font_size * 2) + 80))
        c = g.center()
        self.setGeometry(c.x() + cfg.center_dx - w // 2, c.y() + cfg.center_dy - h // 2, w, h)

    def apply_config(self):
        self._cache.clear()
        self._scatter.clear()
        self._warm.clear()
        self.degrade = 0
        if not self._edit:
            self.reposition()
        if self.cfg.enabled and not self.isVisible():
            self.show()
            winutil.apply_native(self, self._edit)
        elif not self.cfg.enabled and self.isVisible():
            self.hide()
        self.update()

    def toast(self, text):
        self._toast = (text, time.monotonic())
        self.update()

    def set_edit(self, on):
        if on == self._edit:
            return
        self._edit = on
        if on:
            self._demo_before, self.demo = self.demo, True
        else:
            self.demo = self._demo_before
        winutil.set_input_mode(self, through=not on)       # attribute chuột trước rồi mới tới flag
        if self.cfg.enabled or on:
            self.show()
            winutil.apply_native(self, on)
            if on:
                self.activateWindow()
                self.setFocus()
        self.update()

    # --- hiệu ứng theo chất lượng ---
    def eff(self):
        c, q, d = self.cfg, self.cfg.quality, self.degrade
        glow = c.glow_strength if c.text_style == "neon" else 0
        if c.neon_overlay and c.text_style == "neon":
            glow = min(100, int(glow * c.neon_strength))
        two = c.two_color and c.text_style == "neon"
        vary, tilt, beat, animate = c.vary_sizes, c.tilt, c.beat_glow, c.animate
        if q == 1:
            glow, two = glow // 2, False
        if q == 0 or d >= 2:
            glow, two, vary, tilt = 0, False, False, False
        if q == 0 or d >= 1:
            beat = False
        if d >= 3:
            animate = False
        return SimpleNamespace(glow=glow, two=two, vary=vary, tilt=tilt, beat=beat, animate=animate)

    def _cols(self):
        """(màu chữ, glow 1, glow 2). Bật neon_overlay thì dùng màu neon chung với trình phát F5."""
        c = self.cfg
        main, a, b = c.colors()
        if c.neon_overlay and c.text_style == "neon":
            hexc = neon.current_color(c, self.state)
            main, a, b = "#ffffff", hexc, QColor(hexc).lighter(135).name()
        return main, a, b

    def _sig(self, e):
        c = self.cfg
        main, a, b = self._cols()
        return (c.font_family, c.text_style, main, a, b, e.glow, e.two, c.two_color_strength,
                c.two_color_color, c.shadow, c.shadow_color)

    # --- dữ liệu ---
    def _view(self):
        if self.demo:
            return {"title": "", "artist": "", "app": "", "playing": True, "key": "demo",
                    "song": "demo", "status": "found", "source": "", "since": 99.0, "idx": 0,
                    "line_t": time.monotonic() % 6.0, "line_dur": 6.0, "cover": None,
                    "cover_ver": 0, "position": 0, "duration": 0,
                    "lines": ["Đây là dòng lời mẫu hiện ngẫu nhiên quanh tâm màn hình"]}
        v = self.state.view((self.cfg.offset_ms + self.offsets.get(self.state.song_key())) / 1000.0)
        return v

    def _words(self, text):
        t = text.upper() if self.cfg.all_caps else text
        return t.split() if " " in t else [ch for ch in t if not ch.isspace()]

    def tick(self):
        now = time.monotonic()
        self._ticks += 1
        if now - self._tick_t0 >= 1.0:
            self.ui_fps, self._ticks, self._tick_t0 = self._ticks, 0, now
        self._auto_perf(now)
        if not self.cfg.enabled or not self.isVisible():
            return
        if self._warm:
            text, px = self._warm.pop(0)
            self._entry(text, px, self.eff())
        v = self._view()
        key = None if v is None else (v["key"], v["idx"], v["playing"], v["status"])
        if key != self._last_key:
            self._on_change(v, now)
            self._last_key = key
            self.update()
            return
        e = self.eff()
        busy = now - self._toast[1] < 2.2 or self._edit or self.demo
        busy = busy or (now - self._line_t0 < 0.7)
        if self._prev and now - self._prev[2] < EXIT_SECONDS / max(self.cfg.anim_speed, 0.25) + 0.05:
            busy = True
        if v is not None:
            busy = busy or v["since"] < TITLE_CARD_SECONDS + 0.2
            idx = v["idx"]
            if e.animate and idx >= 0 and v["lines"][idx].strip():
                span = reveal_span(v["lines"][idx], v["line_dur"], self.cfg.anim_speed)
                busy = busy or v["line_t"] < span + WORD_FADE * 3 + POP_SECONDS
            if self.cfg.music_notes and v["playing"]:
                busy = busy or self._notes_visible(v)
        if busy:
            self.update()

    def _on_change(self, v, now):
        self._line_t0 = now
        new = None
        if v and v["lines"] and v["idx"] >= 0 and v["lines"][v["idx"]].strip():
            new = ((v["key"], v["idx"]), v["lines"][v["idx"]])
        old = self._cur
        if old and (new is None or new[0] != old[0]):
            same_track = v is not None and old[0][0] == v["key"]
            self._prev = (old[0], old[1], now) if same_track else None
        self._cur = new
        self._queue_warm(v)
        if (v is not None and self._last_key is not None and v["key"] != self._last_key[0]
                and self.cfg.song_chime):
            winutil.chime()

    def _queue_warm(self, v):
        if not v or not v["lines"]:
            return
        e, px = self.eff(), self.cfg.font_size
        q, base = [], max(v["idx"], 0)
        for j in range(base, min(base + 3, len(v["lines"]))):
            text = v["lines"][j]
            if text.strip():
                q += [(w, px) for w in self._words(text)]
        self._warm = q

    def _auto_perf(self, now):
        c = self.cfg
        if not c.auto_perf or now - self._perf_check < 2.0:
            return
        self._perf_check = now
        if self.paint_ms > 8.0 and self.degrade < 3:
            self.degrade += 1
            self._degrade_t = now
            self._cache.clear()
        elif self.paint_ms < 3.0 and self.degrade > 0 and now - self._degrade_t > 15:
            self.degrade -= 1
            self._degrade_t = now
            self._cache.clear()

    # --- vẽ chữ vào pixmap (cache) ---
    def _font(self, px):
        f = QFont(self.cfg.font_family)
        f.setBold(True)
        f.setPixelSize(max(8, int(px)))
        return f

    def _paint_text(self, p, path, e, cols):
        c = self.cfg
        main, a, b = QColor(cols[0]), QColor(cols[1]), QColor(cols[2])
        if c.shadow != "off":
            sc = QColor(c.shadow_color)
            p.save()
            if c.shadow == "strong":
                sc.setAlpha(205)
                p.translate(2.6, 2.6)
                p.setPen(Qt.NoPen)
                p.setBrush(sc)
                p.drawPath(path)
            else:
                p.translate(1.5, 2.0)
                for w, al in ((10, 28), (6, 45), (3, 70)):
                    sc.setAlpha(al)
                    p.setPen(QPen(sc, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    p.setBrush(Qt.NoBrush)
                    p.drawPath(path)
            p.restore()
        if c.text_style == "neon":
            gs = e.glow / 100.0
            if gs > 0:
                p.setBrush(Qt.NoBrush)
                if e.two:
                    st = c.two_color_strength / 100.0
                    for col, dx in ((a, -2.2), (QColor(c.two_color_color), 2.2)):
                        for w, k in ((9, 0.22), (5, 0.34)):
                            cc = QColor(col)
                            cc.setAlphaF(min(1.0, k * st * gs * 2))
                            p.save()
                            p.translate(dx, 0)
                            p.setPen(QPen(cc, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                            p.drawPath(path)
                            p.restore()
                for col, w, k in ((b, 16, 0.07), (a, 12, 0.10), (a, 8, 0.16), (a, 4, 0.24)):
                    cc = QColor(col)
                    cc.setAlphaF(min(1.0, k * gs * 2))
                    p.setPen(QPen(cc, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    p.drawPath(path)
            p.setPen(QPen(QColor(0, 0, 0, 217), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(main)
        p.drawPath(path)

    def _entry(self, text, px, e, maxw=None):
        sig = self._sig(e)
        maxw = int(self.width() * 0.94) if maxw is None else maxw
        key = (text, int(px), sig, maxw)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        if len(self._cache) > 500:
            self._cache.clear()
        dpr = self.devicePixelRatioF()
        font = self._font(px)
        fm = QFontMetrics(font)
        lines = wrap(text, fm, maxw)
        lh = fm.lineSpacing()
        total = lh * len(lines)
        pad = 18
        lw = max(fm.horizontalAdvance(ln) for ln in lines) + 2 * pad
        pm = QPixmap(int(lw * dpr), int((total + 2 * pad) * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        cols = self._cols()
        for i, ln in enumerate(lines):
            path = QPainterPath()
            path.addText(lw / 2 - fm.horizontalAdvance(ln) / 2, pad + i * lh + fm.ascent(), font, ln)
            self._paint_text(p, path, e, cols)
        p.end()
        res = (pm, lw, total, pad)
        self._cache[key] = res
        return res

    # --- bố cục ---
    def _units(self, pkey, text, px, e, above=False):
        """[(chữ, x, y, tỉ lệ thời điểm hiện, cỡ, độ nghiêng)], x y là góc trên trái so với tâm."""
        c = self.cfg
        ck = (pkey, text, int(px), c.layout, c.scatter_radius, c.center_clear, c.scatter_bias,
              c.line_offset, c.font_family, c.all_caps, e.vary, e.tilt, above,
              self.width(), self.height())
        hit = self._scatter.get(ck)
        if hit is not None:
            return hit
        if len(self._scatter) > 300:
            self._scatter.clear()
        words = self._words(text)
        total = sum(len(w) for w in words) or 1
        out = (self._units_line(words, total, px, above) if c.layout == "line"
               else self._units_scatter(pkey, text, words, total, px, e))
        self._scatter[ck] = out
        return out

    def _units_line(self, words, total, px, above):
        c = self.cfg
        fm = QFontMetrics(self._font(px))
        spaced = len(words) > 1 and any(len(w) > 1 for w in words)
        text = " ".join(words) if spaced else "".join(words)
        rows = wrap(text, fm, int(self.width() * 0.94))
        lh = fm.lineSpacing()
        y0 = -c.line_offset - len(rows) * lh if above else c.line_offset
        raw = []
        for r, line in enumerate(rows):
            x0 = -fm.horizontalAdvance(line) / 2
            if spaced:
                for m in re.finditer(r"\S+", line):
                    raw.append((m.group(), x0 + fm.horizontalAdvance(line[:m.start()]), y0 + r * lh))
            else:
                for i, ch in enumerate(line):
                    if not ch.isspace():
                        raw.append((ch, x0 + fm.horizontalAdvance(line[:i]), y0 + r * lh))
        tot = sum(len(w) for w, _, _ in raw) or 1
        out, cum = [], 0
        for w, x, y in raw:
            out.append((w, x, y, cum / tot, px, 0.0))
            cum += len(w)
        return out

    def _units_scatter(self, pkey, text, words, total, px, e):
        c = self.cfg
        rng = random.Random(zlib.crc32(repr((pkey, text)).encode("utf-8")))
        sectors = [-90, 0, 90, 180]
        rng.shuffle(sectors)
        W, H = self.width() / 2 - 12, self.height() / 2 - 12
        rmin = 0.25 + 0.45 * c.scatter_bias / 100.0
        placed, out, cum, pad = [], [], 0, 10
        for i, w in enumerate(words):
            pxi = int(px * rng.uniform(0.8, 1.25)) if e.vary else int(px)
            tilt = rng.uniform(-8, 8) if e.tilt else 0.0
            fm = QFontMetrics(self._font(pxi))
            ww, lh = fm.horizontalAdvance(w), fm.lineSpacing()
            if i and i % 4 == 0:
                rng.shuffle(sectors)
            base = sectors[i % 4]
            chosen = None
            for attempt in range(60):
                grow = 1.0 + 0.12 * (attempt // 10)
                ang = math.radians(base + rng.uniform(-42, 42))
                r = rng.uniform(rmin, 1.0) * c.scatter_radius * grow
                x, y = r * 1.6 * math.cos(ang), r * math.sin(ang)
                if abs(x) < c.center_clear + ww / 2 and abs(y) < c.center_clear + lh / 2:
                    continue
                if abs(x) + ww / 2 > W or abs(y) + lh / 2 > H:
                    continue
                if any(abs(x - ox) < (ww + ow) / 2 + pad and abs(y - oy) < (lh + oh) / 2 + pad
                       for ox, oy, ow, oh in placed):
                    continue
                chosen = (x, y)
                break
            if chosen is None:
                ang = math.radians(base)
                chosen = (max(-W + ww / 2, min(W - ww / 2, (c.center_clear + ww) * math.cos(ang) * 1.5)),
                          (c.center_clear + lh) * math.sin(ang))
            placed.append((chosen[0], chosen[1], ww, lh))
            out.append((w, chosen[0] - ww / 2, chosen[1] - lh / 2, cum / total, pxi, tilt))
            cum += len(w)
        return out

    # --- vẽ ---
    def _blit(self, p, word, px, e, x, y, a, tilt, pulse):
        pm, lw, total, pad = self._entry(word, px, e)
        op = min(1.0, self.cfg.opacity * a)
        if op <= 0.005:
            return
        if tilt == 0 and pulse <= 0:
            p.setOpacity(op)
            p.drawPixmap(QPointF(x - pad, y - pad), pm)
            return
        p.save()
        p.translate(x + (lw - 2 * pad) / 2, y + total / 2)
        p.rotate(tilt)
        s = 1.0 + 0.18 * max(pulse, 0.0)
        p.scale(s, s)
        p.setOpacity(op)
        hh = total + 2 * pad
        p.drawPixmap(QPointF(-lw / 2, -hh / 2), pm)
        if pulse > 0:
            p.scale(1.15, 1.15)
            p.setOpacity(min(1.0, op * 0.45 * pulse))
            p.drawPixmap(QPointF(-lw / 2, -hh / 2), pm)
        p.restore()

    def _draw_line(self, p, pkey, text, e, cx, cy, mode, line_t=0.0, line_dur=4.0,
                   t_exit=0.0, ghost_alpha=0.4, above=False):
        c = self.cfg
        px = c.font_size
        units = self._units(pkey, text, px, e, above)
        speed = max(c.anim_speed, 0.25)
        span = reveal_span(text, line_dur, speed)
        fade = WORD_FADE / speed
        for word, x, y, frac, pxi, tilt in units:
            pulse, dx, dy = 0.0, 0.0, 0.0
            if mode == "enter":
                ta = frac * span if c.enter_anim == "word" else 0.0
                if line_t < ta:
                    continue
                if e.animate:
                    k = min(1.0, (line_t - ta) / (fade if c.enter_anim == "word" else fade * 2))
                    a = 1 - (1 - k) ** 3
                    if c.enter_anim == "word":
                        dist = math.hypot(x, y) or 1.0
                        dx, dy = -x / dist * (1 - a) * 14, -y / dist * (1 - a) * 14
                    elif c.enter_anim == "rise":
                        dy = (1 - a) * 18
                    if e.beat and c.enter_anim == "word":
                        pulse = 1.0 - (line_t - ta) / POP_SECONDS
                else:
                    a = 1.0
            elif mode == "exit":
                t = t_exit
                a = 1.0 - t
                if c.exit_anim == "float_up":
                    dy = -30 * t
                elif c.exit_anim == "drift":
                    dist = math.hypot(x, y) or 1.0
                    dx, dy = x / dist * 46 * t, y / dist * 46 * t
            else:
                a = ghost_alpha
            self._blit(p, word, pxi, e, cx + x + dx, cy + y + dy, a, tilt, pulse if pulse > 0 else 0.0)

    def _notes_visible(self, v):
        if not self.cfg.music_notes or not v["playing"] or v["since"] < TITLE_CARD_SECONDS:
            return False
        lines, idx = v["lines"], v["idx"]
        if not lines:
            return v["status"] in ("none", "error")
        return idx < 0 or not lines[idx].strip()

    def paintEvent(self, _):
        t_start = time.perf_counter()
        c = self.cfg
        if not c.enabled:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        e = self.eff()
        cx, cy = self.width() / 2, self.height() / 2
        now = time.monotonic()
        if self._edit:
            p.setOpacity(1.0)
            p.fillRect(self.rect(), QColor(0, 0, 0, 70))
            p.setPen(QPen(QColor(255, 255, 255, 160), 1, Qt.DashLine))
            p.drawRect(self.rect().adjusted(1, 1, -2, -2))
            p.drawLine(int(cx - 12), int(cy), int(cx + 12), int(cy))
            p.drawLine(int(cx), int(cy - 12), int(cx), int(cy + 12))
            p.setPen(QColor(255, 255, 255, 230))
            p.drawText(self.rect().adjusted(0, 6, 0, 0), Qt.AlignHCenter | Qt.AlignTop,
                       "Kéo để di chuyển · Cuộn chuột để đổi cỡ chữ · Enter / Esc khi xong")
        v = self._view()
        if v is not None and c.show_lyrics and (v["playing"] or not c.hide_when_paused or self._edit):
            lines, idx = v["lines"], v["idx"]
            cur_text = lines[idx] if (lines and idx >= 0) else ""
            # câu trước: hiện mờ (2 dòng) hoặc chạy hiệu ứng biến mất (1 dòng)
            if self._prev and self._prev[0][0] == v["key"]:
                pkey, ptext, t0 = self._prev
                if c.lines_at_once >= 2:
                    self._draw_line(p, pkey, ptext, e, cx, cy, "ghost", ghost_alpha=0.38, above=True)
                else:
                    dur = EXIT_SECONDS / max(c.anim_speed, 0.25)
                    t = (now - t0) / dur
                    if t < 1.0 and e.animate:
                        self._draw_line(p, pkey, ptext, e, cx, cy, "exit", t_exit=t * (2 - t))
            if cur_text.strip():
                self._draw_line(p, (v["key"], idx), cur_text, e, cx, cy, "enter",
                                v["line_t"], v["line_dur"])
            elif v["since"] < TITLE_CARD_SECONDS:
                s = v["since"]
                a = min(1.0, s / 0.4) * min(1.0, (TITLE_CARD_SECONDS - s) / 1.0)
                name = f'{v["title"]} — {v["artist"]}' if v["artist"] else v["title"]
                ty = cy + c.center_clear + 30
                h = self._block(p, name, c.font_size * 0.75, a, ty, cx, e)
                if v["status"] in ("none", "error", "estimated"):
                    msg = {"none": "Không tìm thấy lời đồng bộ", "error": "Lỗi khi tải lời",
                           "estimated": "Lời ước lượng, có thể lệch nhịp"}[v["status"]]
                    self._block(p, msg, c.font_size * 0.5, a * 0.7, ty + h + 4, cx, e)
            if self._notes_visible(v) and e.animate:
                pulse = 0.55 + 0.25 * math.sin(now * 2.2)
                self._block(p, NOTES_TEXT, c.font_size * 0.9, pulse, cy + c.center_clear + 30, cx, e)
            elif self._notes_visible(v):
                self._block(p, NOTES_TEXT, c.font_size * 0.9, 0.55, cy + c.center_clear + 30, cx, e)
        text, t0 = self._toast
        if text and now - t0 < 2.0:
            a = min(1.0, (2.0 - (now - t0)) / 0.5)
            self._block(p, text, 18, a, 12, self.width() / 2, e, full=True)
        p.end()
        ms = (time.perf_counter() - t_start) * 1000
        self.paint_ms = ms if self.paint_ms == 0 else self.paint_ms * 0.9 + ms * 0.1

    def _block(self, p, text, px, alpha, y, cx, e, full=False):
        """Khối chữ nhiều dòng canh giữa, mép trên tại y (dùng cho thẻ tên bài, toast, nốt nhạc)."""
        if not text.strip() or alpha <= 0.01:
            return 0
        pm, lw, total, pad = self._entry(text, px, e)
        p.setOpacity(min(1.0, alpha * (1.0 if full else self.cfg.opacity)))
        p.drawPixmap(QPointF(cx - lw / 2, y - pad), pm)
        return total

    # --- chế độ chỉnh vị trí ---
    def mousePressEvent(self, ev):
        if self._edit and ev.button() == Qt.LeftButton:
            self._drag = ev.globalPosition().toPoint()

    def mouseMoveEvent(self, ev):
        if self._edit and self._drag is not None:
            pos = ev.globalPosition().toPoint()
            self.cfg.center_dx += pos.x() - self._drag.x()
            self.cfg.center_dy += pos.y() - self._drag.y()
            self._drag = pos
            self.reposition()

    def mouseReleaseEvent(self, ev):
        self._drag = None
        if self._edit:
            self.cfg.save()

    def wheelEvent(self, ev):
        if self._edit:
            step = 2 if ev.angleDelta().y() > 0 else -2
            self.cfg.font_size = max(12, min(90, self.cfg.font_size + step))
            self._scatter.clear()
            self.reposition()
            self.cfg.save()
            self.update()

    def keyPressEvent(self, ev):
        if self._edit and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self.edit_finished.emit()
