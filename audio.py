"""Chỉnh âm lượng riêng của app nhạc (Spotify...) qua pycaw. Lỗi gì cũng bỏ qua và trả về None/False."""
import re
import sys

_available = None


def available():
    global _available
    if _available is None:
        try:
            if sys.platform != "win32":
                raise ImportError
            from pycaw.pycaw import AudioUtilities  # noqa: F401
            _available = True
        except Exception:
            _available = False
    return _available


def _stem(app):
    """'SpotifyAB.SpotifyMusic_xxx!Spotify' -> 'spotify'; 'chrome.exe' -> 'chrome'."""
    a = (app or "").lower()
    if "spotify" in a:
        return "spotify"
    a = re.split(r"[!_]", a)[0]
    return re.sub(r"\.exe$", "", a)


def _find(app):
    from pycaw.pycaw import AudioUtilities
    stem = _stem(app)
    if not stem:
        return None
    for s in AudioUtilities.GetAllSessions():
        try:
            name = (s.Process.name() if s.Process else "").lower()
        except Exception:
            continue
        if name and (stem in name or name.rsplit(".", 1)[0] in stem):
            return s.SimpleAudioVolume
    return None


def get_volume(app):
    """(0..1, đang tắt tiếng) hoặc None."""
    if not available():
        return None
    try:
        v = _find(app)
        if v is None:
            return None
        return float(v.GetMasterVolume()), bool(v.GetMute())
    except Exception:
        return None


def set_volume(app, value):
    if not available():
        return False
    try:
        v = _find(app)
        if v is None:
            return False
        v.SetMasterVolume(max(0.0, min(1.0, float(value))), None)
        return True
    except Exception:
        return False


def set_mute(app, muted):
    if not available():
        return False
    try:
        v = _find(app)
        if v is None:
            return False
        v.SetMute(1 if muted else 0, None)
        return True
    except Exception:
        return False
