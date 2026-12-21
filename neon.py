"""Dùng chung cho hiệu ứng neon: màu (cố định hoặc lấy từ ảnh bìa) và vị trí chữ đã hát trong một câu."""
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

_cache = {"ver": None, "hex": None}


def vivid_color(data):
    """Màu rực nhất của ảnh bìa (#rrggbb), đã tăng sáng và bão hòa cho giống neon. Ảnh gần như đen trắng thì trả về None."""
    img = QImage()
    if not data or not img.loadFromData(data):
        return None
    small = img.scaled(40, 40, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
    weight, hue_sum = [0.0] * 24, [0.0] * 24           # 24 nhóm hue, mỗi nhóm 15 độ
    sat_sum = [0.0] * 24
    for y in range(small.height()):
        for x in range(small.width()):
            h, s, v, _ = QColor(small.pixel(x, y)).getHsv()
            if h < 0 or s < 70 or v < 80:               # bỏ màu xám, tối, nhạt
                continue
            w = (s / 255.0) ** 1.5 * (v / 255.0)
            b = (h // 15) % 24
            weight[b] += w
            hue_sum[b] += w * h
            sat_sum[b] += w * s
    best = max(range(24), key=lambda i: weight[i])
    if weight[best] < 6.0:                              # gần như không có màu
        return None
    h = int(hue_sum[best] / weight[best]) % 360
    s = int(sat_sum[best] / weight[best])
    return QColor.fromHsv(h, min(255, max(s, 190)), 255).name()


def current_color(cfg, state):
    """Màu neon đang dùng: neon_color, hoặc màu rực nhất của ảnh bìa nếu neon_color_mode = 'cover'."""
    if cfg.neon_color_mode == "cover":
        with state.lock:
            data, ver = state.cover, state.cover_ver
        if data:
            if _cache["ver"] != ver:
                _cache["ver"], _cache["hex"] = ver, vivid_color(data)
            if _cache["hex"]:
                return _cache["hex"]
    return cfg.neon_color


def _span(text, line_dur):
    """Thời gian để hát hết các chữ của một câu (cùng công thức với overlay.reveal_span)."""
    n = len(text.split(" ")) if " " in text else len(text)
    return max(0.25, min(line_dur * 0.7, max(0.5, 0.28 * n)))


def sung_chars(text, line_t, line_dur):
    """Vị trí ký tự (số thực) mà câu đã hát tới, dùng cho hiệu ứng chữ sáng quét dần. Mỗi chữ chiếm thời gian tỉ lệ độ dài của nó, trong từng chữ nội suy mượt."""
    spaced = " " in text
    units = [(m.start(), m.end() - m.start()) for m in re.finditer(r"\S+", text)] if spaced else \
        [(i, 1) for i, ch in enumerate(text) if not ch.isspace()]
    if not units:
        return 0.0
    span = _span(text, line_dur)
    total = float(sum(n for _, n in units))
    cum, pos = 0.0, float(units[0][0])
    for start, n in units:
        ts, te = cum / total * span, (cum + n) / total * span
        if line_t >= te:
            pos = float(start + n)
        elif line_t > ts:
            return start + n * (line_t - ts) / (te - ts)
        else:
            return pos if pos > start else float(start)
        cum += n
    return pos
