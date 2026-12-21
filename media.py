"""Đọc bài đang phát qua Windows SMTC (không cần đăng nhập Spotify)."""
import asyncio
import datetime
import queue
import threading

try:
    from winsdk.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as PS,
    )
    from winsdk.windows.media import MediaPlaybackAutoRepeatMode as Repeat
except ImportError:  # fallback sang winrt
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as PS,
        )
        from winrt.windows.media import MediaPlaybackAutoRepeatMode as Repeat
    except ImportError:
        Manager = None
        PS = None
        Repeat = None

try:
    try:
        from winsdk.windows.storage.streams import Buffer, DataReader, InputStreamOptions
    except ImportError:
        from winrt.windows.storage.streams import Buffer, DataReader, InputStreamOptions
except ImportError:
    Buffer = None

import lyrics

POLL = 0.25
COMMANDS = queue.Queue()
on_result = None            # controls.py gán, gọi từ thread nền


def send(action, arg=None):
    """Xếp lệnh điều khiển (play_pause, next, prev, seek, repeat) cho vòng lặp SMTC."""
    COMMANDS.put((action, arg))


def _caps_from(info):
    ctl = info.controls

    def g(name):
        return bool(getattr(ctl, name, False))
    caps = {
        "play_pause": g("is_play_pause_toggle_enabled") or g("is_play_enabled") or g("is_pause_enabled"),
        "next": g("is_next_enabled"),
        "prev": g("is_previous_enabled"),
        "seek": g("is_playback_position_enabled"),
        "repeat": g("is_repeat_enabled"),
    }
    mode = None
    try:
        m = info.auto_repeat_mode
        if m is not None:
            mode = {0: "off", 1: "one", 2: "all"}.get(int(m))
    except Exception:
        pass
    return caps, mode


async def _exec(s, action, arg):
    if action == "play_pause":
        return bool(await s.try_toggle_play_pause_async())
    if action == "next":
        return bool(await s.try_skip_next_async())
    if action == "prev":
        return bool(await s.try_skip_previous_async())
    if action == "seek":
        return bool(await s.try_change_playback_position_async(int(max(arg, 0) * 10_000_000)))
    if action == "repeat" and Repeat is not None:
        mode = {"off": Repeat.NONE, "one": Repeat.TRACK, "all": Repeat.LIST}[arg]
        return bool(await s.try_change_auto_repeat_mode_async(mode))
    return False


def _pick_session(mgr, only_spotify):
    for s in mgr.get_sessions():
        if "spotify" in (s.source_app_user_model_id or "").lower():
            return s
    return None if only_spotify else mgr.get_current_session()


async def _read_cover(props):
    """Đọc ảnh bìa từ SMTC, lỗi thì bỏ qua."""
    if Buffer is None or props.thumbnail is None:
        return None
    stream = await props.thumbnail.open_read_async()
    buf = Buffer(5_000_000)
    await stream.read_async(buf, buf.capacity, InputStreamOptions.READ_AHEAD)
    reader = DataReader.from_buffer(buf)
    data = bytearray(reader.unconsumed_buffer_length)
    reader.read_bytes(data)
    return bytes(data) or None


async def _run(state, cfg, stop):
    mgr = await Manager.request_async()
    while not stop.is_set():
        try:
            s = _pick_session(mgr, cfg.only_spotify)
            if s is None:
                state.clear()
            else:
                props = await s.try_get_media_properties_async()
                tl = s.get_timeline_properties()
                info = s.get_playback_info()
                playing = info.playback_status == PS.PLAYING
                try:
                    state.set_caps(*_caps_from(info))
                except Exception:
                    pass
                while True:
                    try:
                        action, arg = COMMANDS.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        ok = await _exec(s, action, arg)
                    except Exception:
                        ok = False
                    if on_result:
                        on_result(action, ok)
                title = props.title or ""
                artist = props.artist or ""
                if not title:
                    state.clear()
                else:
                    duration = (tl.end_time - tl.start_time).total_seconds()
                    pos = tl.position.total_seconds()
                    if playing and cfg.smtc_compensate:
                        lu = tl.last_updated_time
                        if lu.tzinfo is None:
                            lu = lu.replace(tzinfo=datetime.timezone.utc)
                        el = (datetime.datetime.now(datetime.timezone.utc) - lu).total_seconds()
                        if 0 <= el < 6 * 3600:
                            pos += el
                    album = props.album_title or ""
                    app = s.source_app_user_model_id or ""
                    changed = state.update(title, artist, album, duration, pos, playing, app)
                    if changed:
                        threading.Thread(
                            target=lyrics.load_into_state,
                            args=(state, (title, artist), title, artist, album, duration, cfg),
                            daemon=True).start()
                        try:
                            state.set_cover((title, artist), await _read_cover(props))
                        except Exception:
                            pass
        except Exception:
            pass
        await asyncio.sleep(POLL)


def start(state, cfg):
    if Manager is None:
        raise RuntimeError(
            "Không import được winsdk/winrt. Chạy: pip install winsdk "
            "(dùng Python 3.11 hoặc 3.12 trên Windows).")
    stop = threading.Event()
    t = threading.Thread(target=lambda: asyncio.run(_run(state, cfg, stop)), daemon=True)
    t.start()
    return stop
