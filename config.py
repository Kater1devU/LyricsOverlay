import json
import os
from dataclasses import dataclass, field, asdict, fields

from themes import THEMES

APPDIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "LyricsOverlay")
CONFIG_PATH = os.path.join(APPDIR, "config.json")
OFFSETS_PATH = os.path.join(APPDIR, "song_offsets.json")
FONT_DIR = os.path.join(APPDIR, "fonts")


KEEP_ON_RESET = {"profiles", "hk_toggle", "hk_earlier", "hk_later", "hk_profile", "hk_edit",
                 "hk_player", "hk_corner", "hk_input", "hk_playpause", "hk_next", "hk_prev", "media_keys_global",
                 "spotify_client_id", "spotify_precise", "src_netease", "src_ovh"}


@dataclass
class Config:
    enabled: bool = True
    show_lyrics: bool = True
    # --- bố cục ---
    layout: str = "scatter"          # scatter | line
    font_family: str = "Segoe UI"
    font_size: int = 30
    opacity: float = 0.8
    scatter_radius: int = 220
    center_clear: int = 55
    scatter_bias: int = 40           # 0 gần tâm, 100 xa tâm
    line_offset: int = 70            # khoảng cách dưới tâm (chế độ line)
    center_dx: int = 0
    center_dy: int = 0
    lines_at_once: int = 1           # 1 hoặc 2 dòng
    # --- kiểu chữ ---
    text_style: str = "neon"         # neon | clean
    glow_strength: int = 60
    shadow: str = "soft"             # off | soft | strong
    shadow_color: str = "#000000"
    two_color: bool = False
    two_color_strength: int = 50
    two_color_color: str = "#FF4FA3"
    all_caps: bool = False
    vary_sizes: bool = False
    tilt: bool = False
    theme: str = "lavender"          # id theme hoặc custom
    custom_main: str = "#FFFFFF"
    custom_a: str = "#8A5CFF"
    custom_b: str = "#FF7ACD"
    # --- hiệu ứng ---
    animate: bool = True
    enter_anim: str = "word"         # word | fade | rise
    exit_anim: str = "float_up"      # float_up | drift | fade
    anim_speed: float = 1.0
    beat_glow: bool = True
    music_notes: bool = True
    hide_when_paused: bool = True
    # --- nguồn lời ---
    src_netease: bool = True
    src_ovh: bool = True
    # --- Spotify API ---
    spotify_client_id: str = ""
    spotify_precise: bool = True
    # --- thời gian / nguồn ---
    offset_ms: int = 0
    only_spotify: bool = False
    smtc_compensate: bool = True
    screen: int = 0
    # --- neon ---
    neon_player: bool = True         # neon ở cửa sổ F5
    neon_overlay: bool = True        # neon ở lời trong game
    neon_color_mode: str = "fixed"   # fixed | cover (lấy màu từ ảnh bìa)
    neon_color: str = "#ff2e93"
    neon_strength: float = 1.0       # độ sáng của glow
    neon_breath: float = 0.12        # nhấp nháy nhẹ, 0 = tắt
    neon_cover: bool = True          # viền neon quanh ảnh bìa
    neon_karaoke: bool = True        # chữ sáng dần theo từng từ
    neon_fade_ms: int = 350          # ms
    # --- hiệu năng ---
    quality: int = 2                 # 0 nhẹ | 1 vừa | 2 đẹp
    auto_perf: bool = True
    # --- thanh trên cùng ---
    top_bar: bool = False
    top_bar_style: str = "karaoke"   # karaoke | simple
    top_bar_scale: float = 1.0
    top_bar_fx: float = 0.5          # vị trí ngang, tỉ lệ theo chiều rộng màn hình
    top_bar_y: int = 16
    top_bar_clock: bool = True
    top_bar_fps: bool = False
    top_bar_ping: bool = False
    ping_host: str = "8.8.8.8"
    top_bar_cover: bool = True
    top_bar_only_playing: bool = True
    top_bar_hide_paused: bool = True
    top_bar_dim_idle: bool = True
    song_chime: bool = False
    # --- trình phát góc màn hình ---
    corner_player: bool = False
    cp_corner: str = "bottom_left"   # top_left | top_right | bottom_left | bottom_right
    cp_width: int = 380              # chiều rộng (px), chiều cao lấy theo corner.ui
    cp_margin: int = 24
    cp_dx: int = 0
    cp_dy: int = 0
    cp_opacity: float = 0.92
    cp_show_lyric: bool = True       # hiện 3 dòng lời
    cp_caps: bool = True             # in hoa lời
    cp_show_progress: bool = True
    cp_hide_paused: bool = False
    # --- widget phím & chuột ---
    input_hud: bool = False
    ih_style: str = "icons"          # icons | detail (từng phím WASD...)
    ih_corner: str = "bottom_right"
    ih_size: int = 90                # chiều cao widget (px)
    ih_margin: int = 24
    ih_dx: int = 0
    ih_dy: int = 0
    ih_opacity: float = 0.95
    ih_show_idle: bool = True        # False = chỉ hiện khi đang bấm
    ih_bg: bool = True
    # --- phím tắt ---
    hk_toggle: str = "f8"
    hk_earlier: str = "f10"
    hk_later: str = "f9"
    hk_profile: str = "f7"
    hk_edit: str = "f6"
    hk_player: str = "f5"
    hk_corner: str = "f4"
    hk_input: str = "f3"
    hk_playpause: str = ""
    hk_next: str = ""
    hk_prev: str = ""
    media_keys_global: bool = False
    # --- profile ---
    active_profile: str = "Chill"
    profiles: dict = field(default_factory=dict)

    def colors(self):
        """(màu chữ, glow 1, glow 2) theo theme hiện tại."""
        if self.theme == "custom":
            return self.custom_main, self.custom_a, self.custom_b
        t = THEMES.get(self.theme) or THEMES["lavender"]
        return t[2], t[3], t[4]

    @classmethod
    def load(cls):
        cfg = cls()
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for fl in fields(cls):
                if fl.name not in data:
                    continue
                v, cur = data[fl.name], getattr(cfg, fl.name)
                if isinstance(cur, bool) != isinstance(v, bool):
                    continue
                if isinstance(cur, float) and isinstance(v, (int, float)):
                    setattr(cfg, fl.name, float(v))
                elif isinstance(v, type(cur)):
                    setattr(cfg, fl.name, v)
        except (OSError, ValueError, TypeError):
            pass
        return cfg

    def save(self):
        try:
            os.makedirs(APPDIR, exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(asdict(self), f, indent=2, ensure_ascii=False)
        except OSError:
            pass


class SongOffsets:
    """Lệch thời gian riêng từng bài (ms), được nhớ lại."""

    def __init__(self):
        self.data = {}
        try:
            with open(OFFSETS_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.data = {str(k): int(v) for k, v in d.items()}
        except (OSError, ValueError, TypeError):
            pass

    def get(self, key):
        return self.data.get(key, 0) if key else 0

    def set(self, key, ms):
        if not key:
            return
        if ms == 0:
            self.data.pop(key, None)
        else:
            self.data[key] = int(ms)
        try:
            os.makedirs(APPDIR, exist_ok=True)
            with open(OFFSETS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass
