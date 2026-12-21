"""Tìm lời: file .lrc trong máy -> cache -> LRCLIB -> NetEase -> lyrics.ovh (lời thô, chia ước lượng).
Chỉ gửi tên bài, ca sĩ và độ dài tới các dịch vụ trên.
"""
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from config import APPDIR

UA = "LyricsOverlay/2.0 (personal desktop overlay)"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
CACHE_DIR = os.path.join(APPDIR, "cache")
LOCAL_DIR = os.path.join(APPDIR, "lyrics")   # bỏ file "Ca sĩ - Bài.lrc" vào đây
NEG_TTL = 24 * 3600
CACHE_VER = 2

_TS = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
_WORD_TS = re.compile(r"<\d+:\d+(?:[.:]\d+)?>")
_NOISE = re.compile(
    r"[\(\[][^\)\]]*(official|video|lyric|audio|remaster|visualizer|mv|live|feat|ft\.)[^\)\]]*[\)\]]",
    re.I)
_SUFFIX = re.compile(r"\s+-\s+(remaster(ed)?|\d{4}.*|single version|radio edit).*$", re.I)


def parse_lrc(text):
    out = []
    for raw in text.splitlines():
        stamps = _TS.findall(raw)
        if not stamps:
            continue
        content = _WORD_TS.sub("", _TS.sub("", raw)).strip()
        for m, s in stamps:
            out.append((int(m) * 60 + float(s.replace(":", ".")), content))
    out.sort(key=lambda x: x[0])
    return out


def clean_title(title):
    t = _NOISE.sub("", title)
    t = _SUFFIX.sub("", t)
    return re.sub(r"\s+", " ", t).strip() or title


def _norm(s):
    return re.sub(r"[\W_]+", "", (s or "").lower())


def estimate_lines(plain, duration):
    """Lời thô không có mốc thời gian: chia theo độ dài từng dòng trên tổng độ dài bài, chỉ là ước lượng."""
    if not plain or duration <= 0:
        return None
    lines = [l.strip() for l in plain.splitlines()]
    lines = [l for l in lines if l and not re.fullmatch(r"[\[\(][^\]\)]*[\]\)]", l)]
    if lines and lines[0].lower().startswith("paroles de la chanson"):
        lines = lines[1:]
    if not lines:
        return None
    start, end = min(12.0, duration * 0.06), duration * 0.94
    weights = [len(l) + 8 for l in lines]
    total = float(sum(weights))
    t, out = start, []
    for l, w in zip(lines, weights):
        out.append((t, l))
        t += (end - start) * w / total
    return out


# --- HTTP ---
def _http(url, headers=None, data=None):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read().decode("utf-8", "replace")


def _get_json(url, headers=None, data=None):
    return json.loads(_http(url, headers, data))


def _safe(name):
    return re.sub(r'[\\/:*?"<>|]', "_", name)


def _local_lookup(title, artist):
    for name in (f"{artist} - {title}.lrc", f"{title}.lrc"):
        p = os.path.join(LOCAL_DIR, _safe(name))
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
    return None


# --- các nguồn ---
def _pick(cands, duration):
    best, best_d = None, 1e9
    for c in cands:
        if not c.get("syncedLyrics"):
            continue
        d = abs((c.get("duration") or 0) - duration) if duration else 0
        if d < best_d:
            best, best_d = c, d
    if best is not None and (not duration or best_d <= 8):
        return best["syncedLyrics"]
    return None


def fetch_lrclib(title, artist, album, duration):
    t, a = clean_title(title), artist.split(",")[0].strip()
    if duration > 0:
        q = {"track_name": t, "artist_name": a, "duration": int(round(duration))}
        if album:
            q["album_name"] = album
        try:
            data = _get_json("https://lrclib.net/api/get?" + urllib.parse.urlencode(q))
            if data.get("syncedLyrics"):
                return data["syncedLyrics"]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    for q in ({"track_name": t, "artist_name": a}, {"q": f"{t} {a}"}):
        found = _pick(_get_json("https://lrclib.net/api/search?" + urllib.parse.urlencode(q)), duration)
        if found:
            return found
    return None


_NE_HEADERS = {"User-Agent": BROWSER_UA, "Referer": "https://music.163.com/"}


def fetch_netease(title, artist, album, duration):
    t, a = clean_title(title), artist.split(",")[0].strip()
    q = urllib.parse.urlencode({"s": f"{t} {a}".strip(), "type": 1, "limit": 8})
    data = _get_json("https://music.163.com/api/search/get?" + q, _NE_HEADERS)
    songs = (data.get("result") or {}).get("songs") or []
    best, best_score = None, None
    for s in songs:
        dur = (s.get("duration") or s.get("dt") or 0) / 1000.0
        names = " ".join(x.get("name", "") for x in (s.get("artists") or s.get("ar") or []))
        na, nn = _norm(a), _norm(names)
        if na and nn and na not in nn and nn not in na:
            continue
        d = abs(dur - duration) if (duration and dur) else 0
        if duration and dur and d > 8:
            continue
        if best_score is None or d < best_score:
            best, best_score = s, d
    if best is None:
        return None
    lyr = _get_json(f"https://music.163.com/api/song/lyric?id={int(best['id'])}&lv=1&kv=1&tv=-1",
                    _NE_HEADERS)
    text = (lyr.get("lrc") or {}).get("lyric") or ""
    return text if parse_lrc(text) else None


def fetch_ovh_plain(title, artist):
    t, a = clean_title(title), artist.split(",")[0].strip()
    if not t or not a:
        return None
    url = "https://api.lyrics.ovh/v1/%s/%s" % (urllib.parse.quote(a, safe=""), urllib.parse.quote(t, safe=""))
    try:
        data = _get_json(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    return (data.get("lyrics") or "").strip() or None


# --- cache ---
def _cache_path(title, artist):
    return os.path.join(CACHE_DIR, hashlib.sha1(f"{title}|{artist}".encode("utf-8")).hexdigest() + ".json")


def _cache_read(title, artist):
    try:
        with open(_cache_path(title, artist), "r", encoding="utf-8") as f:
            c = json.load(f)
        return c if c.get("v") == CACHE_VER else None
    except (OSError, ValueError):
        return None


def _cache_write(title, artist, entry):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        entry = dict(entry, v=CACHE_VER, t=time.time())
        with open(_cache_path(title, artist), "w", encoding="utf-8") as f:
            json.dump(entry, f, ensure_ascii=False)
    except OSError:
        pass


def resolve(title, artist, album, duration, netease=True, ovh=True):
    """Trả về (lines, status, source, entry_để_cache | None). status: found|estimated|none|error."""
    text = _local_lookup(title, artist)
    if text:
        lines = parse_lrc(text)
        if lines:
            return lines, "found", "file .lrc", None
    c = _cache_read(title, artist)
    if c:
        if c.get("kind") == "synced":
            return parse_lrc(c["lrc"]), "found", c.get("src", "cache") + " (cache)", None
        if c.get("kind") == "plain":
            est = estimate_lines(c.get("plain", ""), duration)
            if est:
                return est, "estimated", c.get("src", "lyrics.ovh") + " (cache)", None
        if c.get("kind") == "none" and time.time() - c.get("t", 0) < NEG_TTL:
            return None, "none", "", None
    errors = 0
    steps = [("LRCLIB", lambda: fetch_lrclib(title, artist, album, duration))]
    if netease:
        steps.append(("NetEase", lambda: fetch_netease(title, artist, album, duration)))
    for name, fn in steps:
        try:
            text = fn()
        except Exception:
            errors += 1
            continue
        if text:
            lines = parse_lrc(text)
            if lines:
                return lines, "found", name, {"kind": "synced", "lrc": text, "src": name}
    if ovh:
        try:
            plain = fetch_ovh_plain(title, artist)
        except Exception:
            plain, errors = None, errors + 1
        if plain:
            est = estimate_lines(plain, duration)
            if est:
                return est, "estimated", "lyrics.ovh", {"kind": "plain", "plain": plain, "src": "lyrics.ovh"}
    if errors:
        return None, "error", "", None
    return None, "none", "", {"kind": "none"}


def load_into_state(state, key, title, artist, album, duration, cfg=None):
    """Chạy ở thread riêng khi đổi bài."""
    try:
        lines, status, source, entry = resolve(
            title, artist, album, duration,
            netease=getattr(cfg, "src_netease", True), ovh=getattr(cfg, "src_ovh", True))
        if entry:
            _cache_write(title, artist, entry)
    except Exception:
        lines, status, source = None, "error", ""
    state.set_lyrics(key, lines, status, source)


def refetch(state, cfg=None):
    """Xóa cache của bài đang phát và tìm lại lời."""
    with state.lock:
        key, title, artist = state.track_key, state.title, state.artist
        album, duration = state.album, state.duration
    if key is None:
        return
    try:
        os.remove(_cache_path(title, artist))
    except OSError:
        pass
    state.mark_loading(key)
    threading.Thread(target=load_into_state, args=(state, key, title, artist, album, duration, cfg),
                     daemon=True).start()
