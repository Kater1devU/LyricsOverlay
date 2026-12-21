import os
import sys

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QFontComboBox,
                               QFormLayout, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QScrollArea, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

import lyrics
import profiles
import spotify_api
from config import Config, FONT_DIR, KEEP_ON_RESET
from themes import THEME_LIST

UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
QSS_FILE = os.path.join(UI_DIR, "settings.qss")
ASSETS_DIR = os.path.join(UI_DIR, "settings_assets")
# (tên tab, tên file icon trong ui/settings_assets)
NAV = [("Playing", "nav_playing"), ("Lyrics", "nav_lyrics"), ("Style", "nav_style"), ("Effects", "nav_effects"),
       ("Themes", "nav_themes"), ("Display", "nav_display"), ("Source", "nav_source"),
       ("Controls", "nav_controls"), ("Advanced", "nav_advanced")]


def _mn(text):
    """Nhân đôi & trong nhãn QFormLayout, không thì Qt coi là phím tắt và mất ký tự."""
    return text.replace("&", "&&")


# thiếu file switch svg thì ô tick vô hình nên dùng tạm ô vuông này
FALLBACK_SWITCH_QSS = """
QCheckBox::indicator { image: none; width: 20px; height: 20px; border: 2px solid #8f8fb4; border-radius: 6px; background: transparent; }
QCheckBox::indicator:checked { background: #8a5cff; border-color: #8a5cff; }
"""


def load_qss():
    """Đọc ui/settings.qss và thay @ASSETS bằng đường dẫn thật tới thư mục icon. Lỗi thì trả về rỗng."""
    try:
        with open(QSS_FILE, "r", encoding="utf-8") as f:
            qss = f.read().replace("@ASSETS", ASSETS_DIR.replace("\\", "/"))
    except OSError:
        return ""
    if not all(os.path.isfile(os.path.join(ASSETS_DIR, n)) for n in ("switch_on.svg", "switch_off.svg")):
        qss += FALLBACK_SWITCH_QSS
    return qss


EFFECT_ATTRS = ["animate", "beat_glow", "glow_strength", "two_color", "vary_sizes", "tilt", "music_notes"]
_KEYFIX = {"pgup": "page up", "pgdown": "page down", "del": "delete", "ins": "insert",
           "return": "enter", "esc": "esc", "backtab": "tab"}


def qt_to_hotkey(ev):
    key = ev.key()
    if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
        return None
    mods, m = [], ev.modifiers()
    if m & Qt.ControlModifier:
        mods.append("ctrl")
    if m & Qt.ShiftModifier:
        mods.append("shift")
    if m & Qt.AltModifier:
        mods.append("alt")
    name = QKeySequence(key).toString().lower()
    if not name:
        return None
    return "+".join(mods + [_KEYFIX.get(name, name)])


class KeyButton(QPushButton):
    changedKey = Signal(str)

    def __init__(self, value):
        super().__init__()
        self.value, self._cap = value, False
        self.setMinimumWidth(150)
        self.setProperty("variant", "key")
        self.setCursor(Qt.PointingHandCursor)
        self._show()
        self.clicked.connect(self._start)

    def set_value(self, v):
        self.value = v
        self._show()

    def _show(self):
        self.setText("Nhấn phím…" if self._cap else (self.value.upper() if self.value else "(chưa gán)"))

    def _start(self):
        self._cap = True
        self.grabKeyboard()
        self._show()

    def _end(self):
        self._cap = False
        self.releaseKeyboard()
        self._show()

    def keyPressEvent(self, ev):
        if not self._cap:
            return super().keyPressEvent(ev)
        if ev.key() == Qt.Key_Escape:
            self.value = ""
        else:
            name = qt_to_hotkey(ev)
            if name is None:
                return
            self.value = name
        self._end()
        self.changedKey.emit(self.value)

    def focusOutEvent(self, ev):
        if self._cap:
            self._end()
        super().focusOutEvent(ev)


class SettingsWindow(QWidget):
    def __init__(self, cfg, overlay, topbar, state, offsets, ctl):
        super().__init__()
        self.cfg, self.overlay, self.topbar = cfg, overlay, topbar
        self.state, self.offsets, self.ctl = state, offsets, ctl
        self.extras = [getattr(ctl, "corner", None), getattr(ctl, "inputhud", None)]
        self._refresh, self._attrs = [], []
        self._fx_backup = None
        self._save_t = QTimer(self)
        self._save_t.setSingleShot(True)
        self._save_t.timeout.connect(self.cfg.save)

        self.setWindowTitle("LyricsOverlay – Cài đặt")
        self.resize(980, 740)
        self.setMinimumSize(860, 560)
        self.setObjectName("SettingsRoot")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(load_qss())
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)
        side = QWidget()
        side.setObjectName("sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(6, 12, 6, 12)
        sl.setSpacing(0)
        brand = QLabel("♪  LyricsOverlay")
        brand.setObjectName("brand")
        sub = QLabel("Cài đặt")
        sub.setObjectName("brandSub")
        self.tabs = QListWidget()
        self.tabs.setObjectName("nav")
        self.tabs.setFocusPolicy(Qt.NoFocus)
        sl.addWidget(brand)
        sl.addWidget(sub)
        sl.addWidget(self.tabs, 1)
        self.stack = QStackedWidget()
        self.stack.setObjectName("pages")
        root.addWidget(side)
        root.addWidget(self.stack, 1)
        icons = dict(NAV)
        for name, desc, fn in [
            ("Playing", "Bài đang phát, công tắc nhanh", self._p_playing),
            ("Lyrics", "Bố cục và vị trí lời", self._p_lyrics),
            ("Style", "Font, màu, glow, bóng", self._p_style),
            ("Effects", "Hiện / biến mất, nhấp nháy", self._p_effects),
            ("Themes", "16 theme + theme của bạn", self._p_themes),
            ("Display", "Thanh trên cùng, màn hình", self._p_display),
            ("Source", "Nguồn nhạc", self._p_source),
            ("Controls", "Phím tắt", self._p_controls),
            ("Advanced", "Lệch thời gian, profile, hiệu năng", self._p_advanced),
        ]:
            it = QListWidgetItem(QIcon(os.path.join(ASSETS_DIR, icons[name] + ".svg")), name)
            it.setToolTip(desc)
            it.setSizeHint(QSize(190, 44))
            self.tabs.addItem(it)
            self.stack.addWidget(fn())
        self.tabs.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.tabs.setCurrentRow(0)
        self._ui_timer = QTimer(self)
        self._ui_timer.timeout.connect(self._tick_ui)
        self._ui_timer.start(500)

    # --- khung trang ---
    def _page(self, title, desc):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(10)
        t = QLabel(title)
        t.setObjectName("pageTitle")
        d = QLabel(desc)
        d.setObjectName("pageDesc")
        d.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(d)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setHorizontalSpacing(22)
        form.setVerticalSpacing(13)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        lay.addLayout(form)
        self._attrs = []
        return w, lay, form

    def _section(self, lay, title, note=""):
        """Tiêu đề một nhóm cài đặt (kiểu dáng: sectionTitle / sectionNote trong settings.qss)."""
        t = QLabel(title)
        t.setObjectName("sectionTitle")
        lay.addWidget(t)
        if note:
            n = QLabel(note)
            n.setObjectName("sectionNote")
            n.setWordWrap(True)
            lay.addWidget(n)

    @staticmethod
    def _align_forms(lay):
        """Mọi biểu mẫu (nhóm cài đặt) trong một trang dùng chung độ rộng cột nhãn để các điều khiển thẳng hàng."""
        forms = lay.findChildren(QFormLayout)
        if len(forms) < 2:
            return
        labels = []
        for f in forms:
            for r in range(f.rowCount()):
                it = f.itemAt(r, QFormLayout.LabelRole)
                if it is not None and isinstance(it.widget(), QLabel):
                    labels.append(it.widget())
        if not labels:
            return
        width = max(l.fontMetrics().horizontalAdvance(l.text().replace("&&", "&")) for l in labels) + 28
        width = min(width, 270)
        for l in labels:
            l.setWordWrap(True)          # cho nhãn dài xuống dòng để trang không bị rộng ra
            l.setMinimumWidth(width)
            l.setMaximumWidth(width)

    def _finish(self, w, lay, reset=True):
        self._align_forms(lay)
        for lab in w.findChildren(QLabel):       # tương tự với các chú thích dài
            if lab.objectName() not in ("valueLabel", "coverBox"):
                lab.setWordWrap(True)
        attrs = list(self._attrs)
        if reset and attrs:
            b = QPushButton("Reset nhóm này về mặc định")
            b.setProperty("variant", "ghost")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda: self._reset(attrs))
            lay.addSpacing(8)
            lay.addWidget(b)
        lay.addStretch(1)
        sc = QScrollArea()
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidgetResizable(True)
        sc.setWidget(w)
        return sc

    def _reset(self, attrs):
        d = Config()
        for a in attrs:
            setattr(self.cfg, a, getattr(d, a))
        self.changed()
        self.refresh_all()

    def refresh_all(self):
        for fn in self._refresh:
            fn()

    def changed(self):
        self.overlay.apply_config()
        self.topbar.apply_config()
        for w in self.extras:
            if w is not None:
                w.apply_config()
        self._save_t.start(300)

    def _set(self, attr, val):
        setattr(self.cfg, attr, val)
        self.changed()

    # --- bộ dựng điều khiển ---
    def check(self, form, label, attr, tip=""):
        w = QCheckBox()
        w.setToolTip(tip)
        w.toggled.connect(lambda v: self._set(attr, bool(v)))

        def load():
            w.blockSignals(True)
            w.setChecked(getattr(self.cfg, attr))
            w.blockSignals(False)
        load()
        self._refresh.append(load)
        self._attrs.append(attr)
        form.addRow(_mn(label), w)
        return w

    def slider(self, form, label, attr, lo, hi, div=1, unit="", tip="", pct=False):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setToolTip(tip)
        lab = QLabel()
        lab.setObjectName("valueLabel")
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.setSpacing(14)
        h.addWidget(s, 1)
        h.addWidget(lab)

        def show(v):
            if pct:
                lab.setText(f"{v}%")
            else:
                lab.setText(f"{v / div:g}{unit}" if div != 1 else f"{v}{unit}")

        def load():
            s.blockSignals(True)
            s.setValue(int(round(getattr(self.cfg, attr) * div)))
            s.blockSignals(False)
            show(s.value())

        def on(v):
            show(v)
            self._set(attr, (v / div) if div != 1 else int(v))
        s.valueChanged.connect(on)
        load()
        self._refresh.append(load)
        self._attrs.append(attr)
        form.addRow(_mn(label), box)

    def spin(self, form, label, attr, lo, hi, step=1, suffix=""):
        w = QSpinBox()
        w.setRange(lo, hi)
        w.setSingleStep(step)
        w.setSuffix(suffix)
        w.valueChanged.connect(lambda v: self._set(attr, int(v)))

        def load():
            w.blockSignals(True)
            w.setValue(getattr(self.cfg, attr))
            w.blockSignals(False)
        load()
        self._refresh.append(load)
        self._attrs.append(attr)
        form.addRow(_mn(label), w)
        return w

    def combo(self, form, label, attr, items):
        w = QComboBox()
        w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(10)
        for val, text in items:
            w.addItem(text, val)
        w.currentIndexChanged.connect(lambda i: self._set(attr, w.itemData(i)))

        def load():
            w.blockSignals(True)
            i = w.findData(getattr(self.cfg, attr))
            w.setCurrentIndex(max(i, 0))
            w.blockSignals(False)
        load()
        self._refresh.append(load)
        self._attrs.append(attr)
        form.addRow(_mn(label), w)
        return w

    def color(self, form, label, attr):
        b = QPushButton()

        def paint():
            c = QColor(getattr(self.cfg, attr))
            fg = "#000" if c.lightness() > 128 else "#fff"
            b.setStyleSheet(f"background:{c.name()};color:{fg};border:1px solid rgba(255,255,255,70);border-radius:10px;padding:8px 12px;font-weight:600;")
            b.setText(c.name().upper())

        def pick():
            c = QColorDialog.getColor(QColor(getattr(self.cfg, attr)), self)
            if c.isValid():
                self._set(attr, c.name())
                paint()
        b.clicked.connect(pick)
        paint()
        self._refresh.append(paint)
        self._attrs.append(attr)
        form.addRow(_mn(label), b)

    def button(self, lay, text, fn, variant=None):
        """variant: primary (nút chính màu nhấn) | ghost (nút phụ trong suốt) | danger (hành động nguy hiểm)."""
        b = QPushButton(text)
        if variant:
            b.setProperty("variant", variant)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(fn)
        lay.addWidget(b)
        return b

    # --- Playing ---
    def _p_playing(self):
        w, lay, form = self._page("Playing", "Bài đang phát và các công tắc nhanh.")
        self.lbl_cover = QLabel()
        self.lbl_cover.setFixedSize(120, 120)
        self.lbl_cover.setObjectName("coverBox")
        self.lbl_cover.setAlignment(Qt.AlignCenter)
        self.lbl_track = QLabel("—")
        self.lbl_track.setWordWrap(True)
        self.lbl_conn = QLabel("—")
        self.lbl_lyr = QLabel("—")
        self.lbl_lyr.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(self.lbl_cover)
        info = QVBoxLayout()
        for x in (self.lbl_track, self.lbl_conn, self.lbl_lyr):
            info.addWidget(x)
        info.addStretch(1)
        top.addLayout(info, 1)
        lay.insertLayout(2, top)
        self._cover_ver = -1
        self.button(lay, "Tìm lại lời (xóa cache bài này)", lambda: lyrics.refetch(self.state, self.cfg))
        self.check(form, "Bật overlay", "enabled")
        self.check(form, "Hiện lời", "show_lyrics")
        self.check(form, "Thanh trên cùng", "top_bar")
        self.check(form, "Trình phát góc màn hình", "corner_player")
        self.check(form, "Widget phím & chuột", "input_hud")
        demo = QCheckBox()
        demo.toggled.connect(lambda v: (setattr(self.overlay, "demo", bool(v)), self.overlay.update()))
        form.addRow("Xem thử (lời mẫu chạy lặp)", demo)
        self._attrs = []
        return self._finish(w, lay, reset=False)

    def _tick_ui(self):
        if not self.isVisible() or self.stack.currentIndex() not in (0, 8):
            return
        v = self.state.view()
        if self.stack.currentIndex() == 0:
            if v is None:
                self.lbl_track.setText("Chưa thấy nhạc đang phát. Mở Spotify và phát một bài.")
                self.lbl_conn.setText("Kết nối: chưa có phiên nhạc")
                self.lbl_lyr.setText("Lời: —")
                self.lbl_cover.clear()
                return
            self.lbl_track.setText(f"<b>{v['title']}</b><br>{v['artist']}")
            self.lbl_conn.setText(f"Kết nối: {'đang phát' if v['playing'] else 'tạm dừng'}"
                                  f" · nguồn {v['app'] or '?'}")
            st = {"loading": "đang tìm…", "found": f"đồng bộ ({v['source']})",
                  "estimated": f"ước lượng ({v['source']})", "none": "không có lời",
                  "error": "lỗi tải lời (kiểm tra mạng)", "idle": "—"}.get(v["status"], "—")
            self.lbl_lyr.setText(f"Lời: {st}")
            if v["cover_ver"] != self._cover_ver:
                self._cover_ver = v["cover_ver"]
                pm = QPixmap()
                if v["cover"] and pm.loadFromData(v["cover"]):
                    self.lbl_cover.setPixmap(pm.scaled(120, 120, Qt.KeepAspectRatioByExpanding,
                                                       Qt.SmoothTransformation))
                else:
                    self.lbl_cover.clear()
        else:
            key = self.state.song_key()
            self.lbl_song_off.setText(f"Bài hiện tại: {key or '—'} · lệch riêng: "
                                      f"{self.offsets.get(key):+d} ms")
            self.lbl_perf.setText(f"Overlay tốn {self.overlay.paint_ms:.2f} ms/khung · "
                                  f"UI {self.overlay.ui_fps} tick/s · mức tự giảm: {self.overlay.degrade}/3")

    # --- Lyrics ---
    def _p_lyrics(self):
        w, lay, form = self._page("Lyrics", "Cách lời bài hát xuất hiện quanh crosshair.")
        self.combo(form, "Bố cục", "layout", [("scatter", "Rải quanh crosshair"),
                                              ("line", "Một dòng dưới crosshair")])
        self.slider(form, "Cỡ chữ", "font_size", 12, 90, unit=" px")
        self.slider(form, "Độ mờ", "opacity", 20, 100, div=100, pct=True)
        self.slider(form, "Vùng rải chữ", "scatter_radius", 80, 600, unit=" px")
        self.slider(form, "Vùng trống quanh crosshair", "center_clear", 0, 250, unit=" px")
        self.slider(form, "Sát tâm ← → xa tâm", "scatter_bias", 0, 100,
                    tip="0: chữ rải sát tâm hơn · 100: chữ rải xa tâm hơn")
        self.slider(form, "Khoảng cách dưới tâm (kiểu một dòng)", "line_offset", 20, 400, unit=" px")
        self.combo(form, "Số dòng cùng lúc", "lines_at_once",
                   [(1, "1 dòng"), (2, "2 dòng (giữ câu trước mờ)")])
        self.spin(form, "Dịch tâm ngang", "center_dx", -1200, 1200, suffix=" px")
        self.spin(form, "Dịch tâm dọc", "center_dy", -700, 700, suffix=" px")
        self.check(form, "Nốt nhạc ♪ ở đoạn không có lời", "music_notes")
        self.check(form, "Ẩn lời khi tạm dừng nhạc", "hide_when_paused")
        self.button(lay, "Chỉnh vị trí bằng chuột (kéo, cuộn chuột đổi cỡ)", self.ctl.toggle_edit, "primary")
        return self._finish(w, lay)

    # --- Style ---
    def _p_style(self):
        w, lay, form = self._page("Style", "Font và kiểu chữ.")
        self.fc = QFontComboBox()
        self.fc.setSizeAdjustPolicy(QFontComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.fc.setMinimumContentsLength(10)
        self.fc.currentFontChanged.connect(lambda f: self._set("font_family", f.family()))

        def load_font():
            self.fc.blockSignals(True)
            self.fc.setCurrentFont(QFont(self.cfg.font_family))
            self.fc.blockSignals(False)
        load_font()
        self._refresh.append(load_font)
        self._attrs.append("font_family")
        form.addRow("Font", self.fc)
        self.combo(form, "Kiểu chữ", "text_style", [("neon", "Neon (glow + viền)"), ("clean", "Clean (gọn)")])
        self.slider(form, "Độ glow (Neon)", "glow_strength", 0, 100)
        self.combo(form, "Bóng đổ", "shadow", [("off", "Tắt"), ("soft", "Nhẹ"), ("strong", "Mạnh")])
        self.color(form, "Màu bóng", "shadow_color")
        self.check(form, "Neon hai màu", "two_color", "Viền sáng hai phía với hai màu khác nhau")
        self.slider(form, "Độ mạnh neon hai màu", "two_color_strength", 0, 100)
        self.color(form, "Màu neon thứ hai", "two_color_color")
        self.check(form, "IN HOA", "all_caps")
        self.check(form, "Chữ to nhỏ khác nhau", "vary_sizes", "±25% cỡ chữ, ngẫu nhiên cố định theo câu")
        self.check(form, "Nghiêng nhẹ", "tilt", "Xoay ngẫu nhiên ±8 độ (kiểu rải quanh crosshair)")
        row = QHBoxLayout()
        self.button(row, "Tải lại font", self._reload_fonts)
        self.button(row, "Mở thư mục font", self.ctl.open_fonts_dir)
        lay.addLayout(row)
        lay.addWidget(QLabel(f"Bỏ file .ttf / .otf vào: {FONT_DIR}"))
        return self._finish(w, lay)

    def _reload_fonts(self):
        n = self.ctl.reload_fonts()
        self.fc.setFontFilters(self.fc.fontFilters())
        QMessageBox.information(self, "Font", f"Đã nạp {n} file font. Nếu font chưa hiện trong danh sách, "
                                              f"hãy đóng và mở lại cửa sổ này.")

    # --- Effects ---
    def _p_effects(self):
        w, lay, form = self._page("Effects", "Hiệu ứng khi chữ hiện ra, biến mất và nhấp nháy.")
        self.check(form, "Bật hiệu ứng chuyển động", "animate", "Tắt thì chữ hiện/biến mất ngay")
        self.combo(form, "Hiệu ứng hiện", "enter_anim",
                   [("word", "Từng chữ (theo nhịp bài hát)"), ("fade", "Mờ dần cả câu"),
                    ("rise", "Trồi lên cả câu")])
        self.combo(form, "Hiệu ứng biến mất", "exit_anim",
                   [("float_up", "Bay lên"), ("drift", "Trôi ra xa tâm"), ("fade", "Mờ dần")])
        self.slider(form, "Tốc độ hiệu ứng", "anim_speed", 50, 200, div=100, unit="x")
        self.check(form, "Glow nhấp nháy theo từng chữ", "beat_glow",
                   "Chữ vừa được hát sẽ bật sáng ngắn (dựa vào mốc thời gian, không phân tích âm thanh)")
        self.check(form, "Nốt nhạc ♪ ở đoạn không có lời", "music_notes")
        self._section(lay, "Neon", "Lưu theo profile")
        form2 = QFormLayout()
        lay.addLayout(form2)
        self.check(form2, "Neon cho cửa sổ trình phát (F5)", "neon_player",
                   "Câu đang hát sáng lên với viền neon, ảnh bìa có viền + quầng sáng")
        self.check(form2, "Neon cho lời trong game (quanh crosshair)", "neon_overlay",
                   "Lời trong game dùng cùng màu neon (chỉ khi kiểu chữ là Neon)")
        self.combo(form2, "Màu neon", "neon_color_mode",
                   [("fixed", "Cố định (chọn bên dưới)"), ("cover", "Theo màu ảnh bìa bài đang phát")])
        self.color(form2, "Màu neon cố định", "neon_color")
        self.slider(form2, "Độ mạnh quầng sáng", "neon_strength", 20, 200, div=100, unit="x")
        self.slider(form2, "Đèn \"thở\" (nhấp nháy nhẹ)", "neon_breath", 0, 30, div=100,
                    tip="0 = đứng yên và nhẹ máy hơn")
        self.slider(form2, "Tốc độ sáng dần (ms)", "neon_fade_ms", 100, 1000, unit=" ms")
        self.check(form2, "Viền neon quanh ảnh bìa (F5)", "neon_cover")
        self.check(form2, "Chữ sáng dần từng từ trong câu đang hát (F5)", "neon_karaoke",
                   "Chữ quét sáng theo nhịp hát (chia thời gian theo độ dài từng từ)")
        return self._finish(w, lay)

    # --- Themes ---
    def _p_themes(self):
        w, lay, form = self._page("Themes", "Chọn bộ màu có sẵn hoặc tự tạo theme của bạn.")
        grid = QGridLayout()
        self._theme_btns = {}
        for i, (tid, name, main, a, b) in enumerate(THEME_LIST):
            btn = QPushButton(f"{name}\nLyrics ♪")
            btn.setMinimumHeight(54)
            btn.clicked.connect(lambda _=False, t=tid: self._pick_theme(t))
            self._theme_btns[tid] = (btn, main, a, b)
            grid.addWidget(btn, i // 4, i % 4)
        lay.addLayout(grid)
        cbtn = QPushButton("Theme của tôi\nLyrics ♪")
        cbtn.setMinimumHeight(54)
        cbtn.clicked.connect(lambda: self._pick_theme("custom"))
        self._theme_btns["custom"] = (cbtn, None, None, None)
        lay.addWidget(cbtn)
        form2 = QFormLayout()
        lay.addLayout(form2)
        for label, attr in (("Màu chữ", "custom_main"), ("Glow 1", "custom_a"), ("Glow 2", "custom_b")):
            self.color(form2, label, attr)
            self._refresh.append(self._style_themes)
        self._refresh.append(self._style_themes)
        self._style_themes()
        return self._finish(w, lay)

    def _pick_theme(self, tid):
        self._set("theme", tid)
        self._style_themes()

    def _style_themes(self):
        for tid, (btn, main, a, b) in self._theme_btns.items():
            if tid == "custom":
                main, a, b = self.cfg.custom_main, self.cfg.custom_a, self.cfg.custom_b
            sel = self.cfg.theme == tid
            border = f"3px solid {a}" if sel else f"1px solid {a}"
            btn.setStyleSheet(f"background:#14141c;color:{main};border:{border};border-radius:8px;"
                              f"font-weight:{'bold' if sel else 'normal'};")

    # --- Display ---
    def _p_display(self):
        w, lay, form = self._page("Display", "Thanh trên cùng và màn hình hiển thị.")
        self.check(form, "Hiện thanh trên cùng", "top_bar")
        self.combo(form, "Kiểu thanh", "top_bar_style",
                   [("karaoke", "Karaoke (câu đang hát tô sáng)"), ("simple", "Simple (tên bài - ca sĩ)")])
        self.slider(form, "Kích cỡ thanh", "top_bar_scale", 60, 200, div=100, unit="x")
        self.check(form, "Ảnh bìa album", "top_bar_cover")
        self.check(form, "Đồng hồ", "top_bar_clock")
        self.check(form, "Hiện \"FPS\" của overlay", "top_bar_fps",
                   "Số lần cập nhật mỗi giây của vòng lặp giao diện overlay (không phải FPS của game)")
        self.check(form, "Hiện ping", "top_bar_ping")
        ed = QLineEdit(self.cfg.ping_host)
        ed.setPlaceholderText("vd: 8.8.8.8 hoặc IP server game")
        ed.textChanged.connect(lambda t: self._set("ping_host", t.strip()))

        def load_host():
            ed.blockSignals(True)
            ed.setText(self.cfg.ping_host)
            ed.blockSignals(False)
        self._refresh.append(load_host)
        self._attrs.append("ping_host")
        form.addRow("Địa chỉ để ping", ed)
        self.check(form, "Chỉ hiện khi đang có nhạc", "top_bar_only_playing")
        self.check(form, "Ẩn sau vài giây khi tạm dừng", "top_bar_hide_paused")
        self.check(form, "Mờ đi khi tạm dừng", "top_bar_dim_idle")
        self.check(form, "Âm báo nhẹ khi đổi bài", "song_chime")
        sc = QComboBox()
        for i, s in enumerate(QGuiApplication.screens()):
            sc.addItem(f"Màn hình {i + 1} ({s.geometry().width()}x{s.geometry().height()})")
        sc.setCurrentIndex(min(self.cfg.screen, sc.count() - 1))
        sc.currentIndexChanged.connect(lambda i: self._set("screen", i))
        form.addRow("Màn hình hiển thị", sc)
        self._section(lay, "Trình phát góc màn hình", "Khối chữ nhật 2 hàng: bài hát + 3 dòng lời")
        form2 = QFormLayout()
        lay.addLayout(form2)
        self.check(form2, "Hiện trình phát góc màn hình", "corner_player")
        cc = self.combo(form2, "Góc", "cp_corner", [("top_left", "Trên trái"), ("top_right", "Trên phải"),
                                                   ("bottom_left", "Dưới trái"), ("bottom_right", "Dưới phải")])
        cc.currentIndexChanged.connect(lambda _: (setattr(self.cfg, "cp_dx", 0),
                                                  setattr(self.cfg, "cp_dy", 0), self.changed()))
        self.slider(form2, "Chiều rộng", "cp_width", 240, 640, unit=" px")
        self.slider(form2, "Cách mép màn hình", "cp_margin", 0, 200, unit=" px")
        self.slider(form2, "Độ mờ", "cp_opacity", 30, 100, div=100, pct=True)
        self.check(form2, "Hiện hàng dưới (3 dòng lời)", "cp_show_lyric")
        self.check(form2, "IN HOA các dòng lời", "cp_caps")
        self.check(form2, "Hiện thanh tiến trình", "cp_show_progress")
        self.check(form2, "Ẩn khi tạm dừng", "cp_hide_paused")
        self._section(lay, "Widget phím & chuột", "Icon bàn phím / chuột sáng lên khi bạn bấm")
        form3 = QFormLayout()
        lay.addLayout(form3)
        self.check(form3, "Hiện widget phím & chuột", "input_hud")
        self.combo(form3, "Kiểu", "ih_style", [("icons", "Icon bàn phím + chuột (sáng khi có bấm)"),
                                              ("detail", "Chi tiết (1-5, QWER, ASDF, Shift, Ctrl, Space, chuột)")])
        ic = self.combo(form3, "Góc", "ih_corner", [("top_left", "Trên trái"), ("top_right", "Trên phải"),
                                                   ("bottom_left", "Dưới trái"), ("bottom_right", "Dưới phải")])
        ic.currentIndexChanged.connect(lambda _: (setattr(self.cfg, "ih_dx", 0),
                                                  setattr(self.cfg, "ih_dy", 0), self.changed()))
        self.slider(form3, "Kích cỡ (chiều cao)", "ih_size", 50, 240, unit=" px")
        self.slider(form3, "Cách mép màn hình", "ih_margin", 0, 200, unit=" px")
        self.slider(form3, "Độ mờ", "ih_opacity", 30, 100, div=100, pct=True)
        self.check(form3, "Luôn hiện (tắt = chỉ hiện khi đang bấm)", "ih_show_idle")
        self.check(form3, "Nền tối phía sau", "ih_bg")
        lay.addWidget(QLabel("Widget chỉ biết \"đang bấm hay không\" để sáng lên, không ghi lại hay gửi đi "
                             "phím nào. Con lăn chuột không hiển thị được."))
        self.button(lay, "Chỉnh vị trí bằng chuột (lời + thanh + trình phát góc + widget phím)", self.ctl.toggle_edit, "primary")
        return self._finish(w, lay)

    # --- Source ---
    def _p_source(self):
        w, lay, form = self._page("Source", "Nguồn nhạc, nguồn lời và Spotify API (tùy chọn).")
        lay.addWidget(QLabel("Nhạc được đọc tự động từ Windows (SMTC), không cần đăng nhập Spotify."))
        self.check(form, "Chỉ lấy nhạc từ Spotify", "only_spotify")
        self.check(form, "Bù thời gian SMTC", "smtc_compensate",
                   "Tắt nếu lời chạy nhanh hơn giọng hát một cách đều đặn")
        self.button(lay, "Kết nối lại nguồn nhạc", self.ctl.reconnect, "ghost")
        self._section(lay, "Nguồn lời", "Thứ tự: file .lrc của bạn → cache → LRCLIB → …")
        form2 = QFormLayout()
        lay.addLayout(form2)
        self.check(form2, "NetEase Cloud Music (có mốc thời gian)", "src_netease",
                   "Dùng khi LRCLIB không có bài. Chỉ gửi tên bài, ca sĩ, độ dài.")
        self.check(form2, "lyrics.ovh (lời thô, chia ước lượng)", "src_ovh",
                   "Không có mốc thời gian: lời được chia đều theo độ dài bài nên thường lệch nhịp.")
        lay.addWidget(QLabel("App chỉ gửi tên bài, ca sĩ và độ dài bài khi tìm lời."))

        self._section(lay, "Spotify Web API", "Tùy chọn")
        guide = QLabel(
            "Dùng để lấy vị trí phát chính xác hơn và để tua / lặp / chỉnh âm lượng khi Windows không cho.<br>"
            "<b>Cách kết nối:</b><br>"
            "1. Vào <b>developer.spotify.com/dashboard</b> và đăng nhập → <b>Create app</b>.<br>"
            f"2. Ở ô <b>Redirect URI</b> nhập đúng: <b>{spotify_api.REDIRECT_URI}</b> rồi bấm Add.<br>"
            "3. Tick <b>Web API</b> → Save.<br>"
            "4. Mở Settings của app, copy <b>Client ID</b> (32 ký tự) và dán vào ô bên dưới.<br>"
            "5. Bấm <b>Kết nối Spotify</b>, đăng nhập và đồng ý trong trình duyệt.<br>"
            "<i>Lưu ý: tua / lặp / âm lượng qua API cần tài khoản <b>Premium</b>. App ở chế độ Development "
            "chỉ dùng được với tài khoản chủ app hoặc tài khoản đã thêm trong User Management. "
            "Điều kiện của Spotify có thể thay đổi, hãy xem thêm trên developer.spotify.com.</i>")
        guide.setWordWrap(True)
        guide.setObjectName("guide")
        guide.setTextFormat(Qt.RichText)
        guide.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(guide)
        form3 = QFormLayout()
        lay.addLayout(form3)
        cid = QLineEdit(self.cfg.spotify_client_id)
        cid.setPlaceholderText("Dán Client ID (32 ký tự)")
        cid.textChanged.connect(lambda t: self._set("spotify_client_id", t.strip()))

        def load_cid():
            cid.blockSignals(True)
            cid.setText(self.cfg.spotify_client_id)
            cid.blockSignals(False)
        self._refresh.append(load_cid)
        form3.addRow("Client ID", cid)
        ruri = QLineEdit(spotify_api.REDIRECT_URI)
        ruri.setReadOnly(True)
        form3.addRow("Redirect URI (copy)", ruri)
        self.lbl_spotify = QLabel(self.ctl.spotify.status_text())
        form3.addRow("Trạng thái", self.lbl_spotify)
        self.check(form3, "Dùng vị trí phát chính xác từ Spotify API", "spotify_precise")
        row = QHBoxLayout()
        self.button(row, "Kết nối Spotify", self.ctl.spotify.start_auth, "primary")
        self.button(row, "Ngắt kết nối", self.ctl.spotify.disconnect, "ghost")
        lay.addLayout(row)
        self.ctl.spotify.status_changed.connect(self.lbl_spotify.setText)
        self.ctl.spotify.message.connect(self._spotify_msg)
        self._attrs = []
        return self._finish(w, lay, reset=False)

    def _spotify_msg(self, text):
        if self.isVisible():
            QMessageBox.information(self, "Spotify", text)

    # --- Controls ---
    def _p_controls(self):
        w, lay, form = self._page("Controls", "Bấm vào ô rồi nhấn phím mới. Esc để bỏ gán phím.")
        for label, attr in (("Bật / tắt overlay", "hk_toggle"),
                            ("Lời sớm hơn 100ms (bài này)", "hk_earlier"),
                            ("Lời muộn hơn 100ms (bài này)", "hk_later"),
                            ("Đổi nhanh Chill ↔ PvP", "hk_profile"),
                            ("Chế độ chỉnh vị trí", "hk_edit"),
                            ("Mở trình phát", "hk_player"),
                            ("Bật / tắt trình phát góc màn hình", "hk_corner"),
                            ("Bật / tắt widget phím & chuột", "hk_input"),
                            ("Phát / tạm dừng (toàn cục)", "hk_playpause"),
                            ("Bài kế tiếp (toàn cục)", "hk_next"),
                            ("Bài trước (toàn cục)", "hk_prev")):
            kb = KeyButton(getattr(self.cfg, attr))

            def on(val, a=attr):
                setattr(self.cfg, a, val)
                self.cfg.save()
                errs = self.ctl.reload_hotkeys()
                if errs:
                    QMessageBox.warning(self, "Phím tắt", "\n".join(errs))
            kb.changedKey.connect(on)
            self._refresh.append(lambda k=kb, a=attr: k.set_value(getattr(self.cfg, a)))
            self._attrs.append(attr)
            form.addRow(_mn(label), kb)
        mk = self.check(form, "Điều khiển bằng phím media của bàn phím", "media_keys_global",
                        "Bật thì LyricsOverlay chặn phím media (Play/Next/Prev) và tự xử lý, "
                        "để dùng được ngay trong game.")
        mk.toggled.connect(lambda _: self.ctl.reload_hotkeys())
        self._attrs = []
        return self._finish(w, lay, reset=False)

    # --- Advanced ---
    def _p_advanced(self):
        w, lay, form = self._page("Advanced", "Lệch thời gian, profile và hiệu năng.")
        self.spin(form, "Lệch chung cho mọi bài", "offset_ms", -5000, 5000, 50, " ms")
        self.lbl_song_off = QLabel("—")
        form.addRow("Lệch riêng", self.lbl_song_off)
        self.button(lay, "Xóa lệch riêng của bài này", self._clear_song_offset)
        self.combo(form, "Chất lượng", "quality",
                   [(0, "Hiệu năng (ít hiệu ứng nhất)"), (1, "Cân bằng"), (2, "Đẹp")])
        self.check(form, "Tự giảm hiệu ứng khi overlay nặng", "auto_perf")
        self.lbl_perf = QLabel("—")
        form.addRow("Hiệu năng", self.lbl_perf)
        row = QHBoxLayout()
        self.button(row, "Tắt hết hiệu ứng (max FPS)", self._fx_off)
        self.button(row, "Bật lại", self._fx_on)
        lay.addLayout(row)
        # profile
        self._section(lay, "Profile", "Lưu bộ cài đặt hiện tại để đổi nhanh, hoặc chia sẻ bằng mã")
        self.cb_prof = QComboBox()
        lay.addWidget(self.cb_prof)
        self._fill_profiles()
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        self.button(r1, "Nạp", self._prof_load)
        self.button(r1, "Lưu hiện tại thành…", self._prof_save)
        self.button(r1, "Đổi tên", self._prof_rename)
        self.button(r1, "Xóa", self._prof_delete, "danger")
        self.button(r2, "Sao chép mã", self._prof_copy)
        self.button(r2, "Dán mã", self._prof_paste)
        lay.addLayout(r1)
        lay.addLayout(r2)
        self._attrs = []
        b = QPushButton("Reset TOÀN BỘ cài đặt hiển thị về mặc định")
        b.setProperty("variant", "danger")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self._reset_all)
        lay.addWidget(b)
        return self._finish(w, lay, reset=False)

    def _clear_song_offset(self):
        self.offsets.set(self.state.song_key(), 0)
        self.overlay.toast("Đã xóa lệch riêng của bài này")

    def _fx_off(self):
        if self._fx_backup is None:
            self._fx_backup = {a: getattr(self.cfg, a) for a in EFFECT_ATTRS}
        for a in EFFECT_ATTRS:
            setattr(self.cfg, a, 0 if a == "glow_strength" else False)
        self.changed()
        self.refresh_all()

    def _fx_on(self):
        if self._fx_backup:
            for a, v in self._fx_backup.items():
                setattr(self.cfg, a, v)
            self._fx_backup = None
            self.changed()
            self.refresh_all()

    def _reset_all(self):
        if QMessageBox.question(self, "Reset", "Đưa mọi cài đặt hiển thị về mặc định? "
                                               "(Phím tắt và profile của bạn được giữ nguyên)") \
                != QMessageBox.Yes:
            return
        d = Config()
        keep = KEEP_ON_RESET
        for a in d.__dataclass_fields__:
            if a not in keep:
                setattr(self.cfg, a, getattr(d, a))
        self.changed()
        self.refresh_all()

    # --- profile ---
    def _fill_profiles(self):
        self.cb_prof.clear()
        for n in profiles.names(self.cfg):
            self.cb_prof.addItem(n + ("  (dựng sẵn)" if n in profiles.BUILTIN else ""), n)
        i = self.cb_prof.findData(self.cfg.active_profile)
        self.cb_prof.setCurrentIndex(max(i, 0))

    def _cur_prof(self):
        return self.cb_prof.currentData()

    def _prof_load(self):
        if profiles.apply_profile(self.cfg, self._cur_prof()):
            self.changed()
            self.refresh_all()
            self.overlay.toast(f"Profile: {self._cur_prof()}")

    def _prof_save(self):
        name, ok = QInputDialog.getText(self, "Lưu profile", "Tên profile:", text=self._cur_prof() or "")
        name = (name or "").strip()[:40]
        if not ok or not name:
            return
        if name in profiles.BUILTIN:
            QMessageBox.warning(self, "Profile", "Tên này trùng profile dựng sẵn, hãy chọn tên khác.")
            return
        self.cfg.profiles[name] = profiles.snapshot(self.cfg)
        self.cfg.active_profile = name
        self.cfg.save()
        self._fill_profiles()

    def _prof_rename(self):
        old = self._cur_prof()
        if old in profiles.BUILTIN:
            QMessageBox.information(self, "Profile", "Không đổi tên được profile dựng sẵn.")
            return
        name, ok = QInputDialog.getText(self, "Đổi tên", "Tên mới:", text=old)
        name = (name or "").strip()[:40]
        if not ok or not name or name == old:
            return
        if name in profiles.BUILTIN or name in self.cfg.profiles:
            QMessageBox.warning(self, "Profile", "Tên này đã tồn tại.")
            return
        self.cfg.profiles[name] = self.cfg.profiles.pop(old)
        if self.cfg.active_profile == old:
            self.cfg.active_profile = name
        self.cfg.save()
        self._fill_profiles()

    def _prof_delete(self):
        n = self._cur_prof()
        if n in profiles.BUILTIN:
            QMessageBox.information(self, "Profile", "Không xóa được profile dựng sẵn.")
            return
        if QMessageBox.question(self, "Xóa", f"Xóa profile \"{n}\"?") == QMessageBox.Yes:
            self.cfg.profiles.pop(n, None)
            self.cfg.save()
            self._fill_profiles()

    def _prof_copy(self):
        n = self._cur_prof()
        data = profiles.get(self.cfg, n)
        QApplication.clipboard().setText(profiles.encode(n, data))
        QMessageBox.information(self, "Profile", f"Đã sao chép mã của \"{n}\" vào clipboard.")

    def _prof_paste(self):
        code = QApplication.clipboard().text().strip()
        if not code.startswith("LO1:"):
            code, ok = QInputDialog.getText(self, "Dán mã profile", "Dán mã (bắt đầu bằng LO1:):")
            if not ok:
                return
        try:
            name, data = profiles.decode(code)
        except ValueError as e:
            QMessageBox.warning(self, "Mã profile", str(e))
            return
        base, i = name, 2
        while name in profiles.BUILTIN or name in self.cfg.profiles:
            name, i = f"{base} ({i})", i + 1
        self.cfg.profiles[name] = data
        self.cfg.save()
        self._fill_profiles()
        self.cb_prof.setCurrentIndex(self.cb_prof.findData(name))
        QMessageBox.information(self, "Profile", f"Đã thêm profile \"{name}\". Bấm \"Nạp\" để dùng.")

    def showEvent(self, ev):
        self.refresh_all()
        super().showEvent(ev)
        if sys.platform == "win32":          # title bar tối
            try:
                import ctypes
                val = ctypes.c_int(1)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()), 20, ctypes.byref(val), 4)
            except Exception:
                pass
