import base64
import json
import zlib
from dataclasses import fields

from config import Config

NOT_IN_PROFILE = {"enabled", "profiles", "active_profile", "screen", "only_spotify",
                  "smtc_compensate", "hk_toggle", "hk_earlier", "hk_later", "hk_profile",
                  "hk_edit", "hk_player", "hk_corner", "hk_input", "hk_playpause", "hk_next", "hk_prev",
                  "media_keys_global", "spotify_client_id", "spotify_precise", "src_netease",
                  "src_ovh", "offset_ms", "center_dx", "center_dy", "top_bar_fx", "top_bar_y", "cp_dx", "cp_dy", "ih_dx", "ih_dy"}
KEYS = [f.name for f in fields(Config) if f.name not in NOT_IN_PROFILE]

BUILTIN = {
    "Chill": dict(font_size=30, opacity=0.85, text_style="neon", glow_strength=70, shadow="soft",
                  two_color=True, vary_sizes=True, tilt=True, animate=True, beat_glow=True,
                  music_notes=True, quality=2, auto_perf=True, enter_anim="word",
                  exit_anim="float_up", anim_speed=1.0, lines_at_once=1,
                  neon_player=True, neon_overlay=True, neon_cover=True, neon_karaoke=True,
                  neon_strength=1.0, neon_breath=0.12),
    "PvP": dict(font_size=22, opacity=0.55, text_style="clean", glow_strength=0, shadow="strong",
                two_color=False, vary_sizes=False, tilt=False, animate=False, beat_glow=False,
                music_notes=False, quality=0, auto_perf=True, enter_anim="fade",
                exit_anim="fade", scatter_radius=260, center_clear=70, lines_at_once=1,
                top_bar=False, neon_overlay=False, neon_karaoke=False, neon_breath=0.0),
}


def snapshot(cfg):
    return {k: getattr(cfg, k) for k in KEYS}


def _ok_type(default, v):
    if isinstance(default, bool):
        return isinstance(v, bool)
    if isinstance(default, float):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return isinstance(v, type(default)) and not isinstance(v, bool)


def apply_data(cfg, data):
    """Áp dữ liệu profile lên cấu hình (bỏ qua khóa lạ / sai kiểu). Trả về số khóa đã áp."""
    base, n = Config(), 0
    for k, v in data.items():
        if k in KEYS and _ok_type(getattr(base, k), v):
            setattr(cfg, k, float(v) if isinstance(getattr(base, k), float) else v)
            n += 1
    return n


def names(cfg):
    return list(BUILTIN) + [n for n in cfg.profiles if n not in BUILTIN]


def get(cfg, name):
    return BUILTIN.get(name) or cfg.profiles.get(name)


def apply_profile(cfg, name):
    data = get(cfg, name)
    if data is None:
        return False
    apply_data(cfg, data)
    cfg.active_profile = name
    return True


def encode(name, data):
    raw = json.dumps({"v": 1, "name": name, "data": data}, ensure_ascii=False).encode("utf-8")
    return "LO1:" + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii")


def decode(code):
    """Trả về (tên, dữ liệu) hoặc ném ValueError với thông báo dễ hiểu."""
    code = (code or "").strip()
    if not code.startswith("LO1:"):
        raise ValueError("Đây không phải mã profile của LyricsOverlay.")
    try:
        raw = zlib.decompress(base64.urlsafe_b64decode(code[4:].encode("ascii")))
        obj = json.loads(raw.decode("utf-8"))
        name, data = str(obj["name"])[:40], obj["data"]
        if not isinstance(data, dict):
            raise ValueError
    except Exception:
        raise ValueError("Mã profile bị hỏng hoặc không đầy đủ.")
    base = Config()
    clean = {k: v for k, v in data.items() if k in KEYS and _ok_type(getattr(base, k), v)}
    if not clean:
        raise ValueError("Mã profile không chứa cài đặt hợp lệ.")
    return name or "Profile", clean
