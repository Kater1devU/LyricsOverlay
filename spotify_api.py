"""Spotify Web API (tùy chọn): lấy vị trí phát chính xác và điều khiển khi SMTC không đủ.
Đăng nhập bằng OAuth PKCE nên không cần client secret. Cần tự tạo app trên developer.spotify.com,
thêm Redirect URI bên dưới và dán Client ID vào Cài đặt.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from PySide6.QtCore import QObject, Signal

from config import APPDIR

REDIRECT_HOST, REDIRECT_PORT = "127.0.0.1", 8789
REDIRECT_URI = f"http://{REDIRECT_HOST}:{REDIRECT_PORT}/callback"
SCOPES = "user-read-playback-state user-modify-playback-state"
AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
TOKEN_PATH = os.path.join(APPDIR, "spotify_token.json")
HTML_OK = ("<html><meta charset='utf-8'><body style='font-family:Segoe UI;text-align:center;"
           "margin-top:15vh'><h2>Đã kết nối Spotify ✓</h2><p>Bạn có thể đóng tab này "
           "và quay lại LyricsOverlay.</p></body></html>")
HTML_ERR = ("<html><meta charset='utf-8'><body style='font-family:Segoe UI;text-align:center;"
            "margin-top:15vh'><h2>Kết nối không thành công</h2><p>%s</p></body></html>")


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def pkce_pair():
    verifier = secrets.token_urlsafe(64)[:100]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def valid_client_id(cid):
    return bool(re.fullmatch(r"[0-9a-fA-F]{32}", (cid or "").strip()))


def friendly_error(status, body):
    """Chuyển lỗi HTTP của Spotify thành câu tiếng Việt dễ hiểu."""
    try:
        data = json.loads(body) if body else {}
    except ValueError:
        data = {}
    err = data.get("error")
    reason = (err.get("reason") if isinstance(err, dict) else "") or ""
    desc = data.get("error_description") or (err.get("message") if isinstance(err, dict) else "") or ""
    if status == 403 and reason == "PREMIUM_REQUIRED":
        return "Cần Spotify Premium để dùng lệnh này."
    if status == 404 and reason == "NO_ACTIVE_DEVICE":
        return "Không có thiết bị Spotify đang hoạt động. Hãy phát một bài trên Spotify trước."
    if status == 403:
        return ("Spotify từ chối lệnh (403). Nếu app ở chế độ Development, hãy thêm tài khoản của bạn "
                "vào User Management của app trên developer.spotify.com.")
    if status == 401:
        return "Đăng nhập Spotify hết hạn, hãy kết nối lại."
    if status == 429:
        return "Spotify yêu cầu chậm lại, thử lại sau vài giây."
    if err == "invalid_client":
        return "Client ID không đúng. Kiểm tra lại Client ID của app trên developer.spotify.com."
    if err == "invalid_grant":
        return ("Mã đăng nhập không hợp lệ hoặc đã hết hạn. Kiểm tra Redirect URI trong app Spotify "
                f"phải là đúng {REDIRECT_URI} rồi thử lại.")
    if err == "invalid_request" and "redirect" in desc.lower():
        return f"Redirect URI không khớp. Hãy thêm đúng {REDIRECT_URI} vào app Spotify."
    return f"Lỗi Spotify ({status}): {desc or reason or 'không rõ'}"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if not self.path.startswith("/callback"):
            self.send_response(404)
            self.end_headers()
            return
        srv = self.server
        if q.get("state", [""])[0] != srv.expected_state:
            srv.result = ("error", "Sai mã xác thực (state). Hãy bấm Kết nối lại.")
            body = HTML_ERR % "Sai mã xác thực, hãy thử lại."
        elif "error" in q:
            srv.result = ("error", "Bạn đã từ chối cấp quyền." if q["error"][0] == "access_denied"
                          else f"Spotify báo lỗi: {q['error'][0]}")
            body = HTML_ERR % "Bạn đã từ chối hoặc có lỗi."
        elif "code" in q:
            srv.result = ("code", q["code"][0])
            body = HTML_OK
        else:
            srv.result = ("error", "Phản hồi từ Spotify thiếu mã đăng nhập.")
            body = HTML_ERR % "Thiếu mã đăng nhập."
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def wait_for_code(expected_state, timeout=180, port=REDIRECT_PORT, on_ready=None):
    """Mở server cục bộ, chờ Spotify gọi lại. Trả về ('code'|'error'|'timeout', giá trị)."""
    srv = HTTPServer((REDIRECT_HOST, port), _Handler)   # ném OSError nếu cổng bận
    srv.expected_state, srv.result, srv.timeout = expected_state, None, 0.5
    try:
        if on_ready:
            on_ready()
        deadline = time.time() + timeout
        while srv.result is None and time.time() < deadline:
            srv.handle_request()
        return srv.result or ("timeout", "")
    finally:
        srv.server_close()


class SpotifyAPI(QObject):
    status_changed = Signal(str)
    message = Signal(str)

    def __init__(self, cfg, state):
        super().__init__()
        self.cfg, self.state = cfg, state
        self.tok = {}
        self._poll_stop = threading.Event()
        self._poll_thread = None
        self._auth_busy = False
        self._lock = threading.Lock()
        self._load()
        if self.connected():
            self._start_poll()

    # --- token ---
    def _load(self):
        try:
            with open(TOKEN_PATH, "r", encoding="utf-8") as f:
                self.tok = json.load(f)
        except (OSError, ValueError):
            self.tok = {}

    def _save(self):
        try:
            os.makedirs(APPDIR, exist_ok=True)
            with open(TOKEN_PATH, "w", encoding="utf-8") as f:
                json.dump(self.tok, f)
        except OSError:
            pass

    def connected(self):
        return bool(self.tok.get("refresh_token"))

    def usable(self):
        return self.connected() and valid_client_id(self.cfg.spotify_client_id)

    def status_text(self):
        if self._auth_busy:
            return "Đang chờ bạn đăng nhập trong trình duyệt…"
        if self.connected():
            return "Đã kết nối" if valid_client_id(self.cfg.spotify_client_id) else "Đã kết nối (thiếu Client ID)"
        return "Chưa kết nối"

    def _post_token(self, form):
        data = urllib.parse.urlencode(form).encode("ascii")
        req = urllib.request.Request(TOKEN_URL, data=data, headers={
            "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, friendly_error(e.code, e.read().decode("utf-8", "replace")))
        except (urllib.error.URLError, OSError):
            raise ApiError(0, "Không kết nối được tới Spotify (kiểm tra mạng).")

    def _store(self, resp):
        self.tok["access_token"] = resp["access_token"]
        self.tok["expires_at"] = time.time() + int(resp.get("expires_in", 3600))
        if resp.get("refresh_token"):
            self.tok["refresh_token"] = resp["refresh_token"]
        self._save()

    def _ensure_token(self):
        with self._lock:
            if self.tok.get("access_token") and self.tok.get("expires_at", 0) - 60 > time.time():
                return self.tok["access_token"]
            if not self.tok.get("refresh_token"):
                raise ApiError(401, friendly_error(401, ""))
            try:
                resp = self._post_token({"grant_type": "refresh_token",
                                         "refresh_token": self.tok["refresh_token"],
                                         "client_id": self.cfg.spotify_client_id.strip()})
            except ApiError as e:
                if e.status in (400, 401):      # refresh token hỏng hoặc bị thu hồi
                    self._wipe()
                raise
            self._store(resp)
            return self.tok["access_token"]

    def _wipe(self):
        self.tok = {}
        try:
            os.remove(TOKEN_PATH)
        except OSError:
            pass
        self._poll_stop.set()
        self.status_changed.emit(self.status_text())

    # --- đăng nhập ---
    def start_auth(self):
        if self._auth_busy:
            return
        cid = self.cfg.spotify_client_id.strip()
        if not valid_client_id(cid):
            self.message.emit("Client ID phải gồm đúng 32 ký tự (số và chữ a-f). "
                              "Copy lại từ trang app trên developer.spotify.com.")
            return
        self._auth_busy = True
        self.status_changed.emit(self.status_text())
        threading.Thread(target=self._auth, args=(cid,), daemon=True).start()

    def _auth(self, cid):
        try:
            verifier, challenge = pkce_pair()
            st = secrets.token_urlsafe(16)
            url = AUTH_URL + "?" + urllib.parse.urlencode({
                "client_id": cid, "response_type": "code", "redirect_uri": REDIRECT_URI,
                "code_challenge_method": "S256", "code_challenge": challenge,
                "scope": SCOPES, "state": st})
            try:
                kind, val = wait_for_code(st, on_ready=lambda: webbrowser.open(url))
            except OSError:
                self.message.emit(f"Cổng {REDIRECT_PORT} đang bị chiếm bởi chương trình khác. "
                                  "Hãy đóng chương trình đó (hoặc khởi động lại máy) rồi thử lại.")
                return
            if kind == "timeout":
                self.message.emit("Hết thời gian chờ đăng nhập. Nếu trình duyệt báo lỗi Redirect URI, "
                                  f"hãy thêm đúng {REDIRECT_URI} vào app Spotify rồi thử lại.")
                return
            if kind == "error":
                self.message.emit(val)
                return
            try:
                resp = self._post_token({"grant_type": "authorization_code", "code": val,
                                         "redirect_uri": REDIRECT_URI, "client_id": cid,
                                         "code_verifier": verifier})
            except ApiError as e:
                self.message.emit(e.message)
                return
            self._store(resp)
            self.message.emit("Đã kết nối Spotify thành công.")
            self._start_poll()
        finally:
            self._auth_busy = False
            self.status_changed.emit(self.status_text())

    def disconnect(self):
        self._wipe()
        self.message.emit("Đã ngắt kết nối Spotify và xóa token trên máy này.")

    # --- gọi API ---
    def _request(self, method, path, params=None, retry=True):
        token = self._ensure_token()
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, method=method, data=b"" if method != "GET" else None,
                                     headers={"Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                body = r.read().decode("utf-8", "replace")
                return r.status, (json.loads(body) if body.strip() else None)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 401 and retry:
                self.tok["expires_at"] = 0
                return self._request(method, path, params, retry=False)
            if e.code == 429:
                raise ApiError(429, "Spotify yêu cầu chậm lại, thử lại sau %s giây."
                               % e.headers.get("Retry-After", "vài"))
            raise ApiError(e.code, friendly_error(e.code, body))
        except (urllib.error.URLError, OSError):
            raise ApiError(0, "Không kết nối được tới Spotify (kiểm tra mạng).")

    def command(self, action, arg=None):
        """Gửi lệnh ở thread riêng; lỗi được báo qua tín hiệu message."""
        threading.Thread(target=self._command, args=(action, arg), daemon=True).start()

    def _command(self, action, arg):
        try:
            if action == "play_pause":
                self._request("PUT", "/me/player/pause" if self.state.playing else "/me/player/play")
            elif action == "next":
                self._request("POST", "/me/player/next")
            elif action == "prev":
                self._request("POST", "/me/player/previous")
            elif action == "seek":
                self._request("PUT", "/me/player/seek", {"position_ms": int(max(arg, 0) * 1000)})
            elif action == "repeat":
                self._request("PUT", "/me/player/repeat",
                              {"state": {"off": "off", "all": "context", "one": "track"}[arg]})
            elif action == "volume":
                self._request("PUT", "/me/player/volume", {"volume_percent": int(max(0, min(100, arg)))})
        except ApiError as e:
            self.message.emit(e.message)

    # --- vị trí chính xác ---
    def _start_poll(self):
        if self._poll_thread is not None and self._poll_thread.is_alive():
            return
        self._poll_stop.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()

    def _poll_loop(self):
        last_err = 0.0
        while not self._poll_stop.is_set():
            delay = 5.0
            try:
                if self.cfg.spotify_precise and self.usable() and "spotify" in (self.state.app or "").lower():
                    t0 = time.monotonic()
                    status, data = self._request("GET", "/me/player")
                    rtt = time.monotonic() - t0
                    if data and data.get("item"):
                        item = data["item"]
                        pos = data.get("progress_ms", 0) / 1000.0
                        playing = bool(data.get("is_playing"))
                        if playing:
                            pos += rtt / 2
                        rep = {"off": "off", "context": "all", "track": "one"}.get(data.get("repeat_state"))
                        self.state.apply_precise(item.get("name", ""), pos, playing,
                                                 (item.get("duration_ms") or 0) / 1000.0 or None, rep)
                    delay = 2.0 if self.state.playing else 5.0
            except ApiError as e:
                if e.status == 429:
                    delay = 10.0
                elif time.time() - last_err > 60:
                    last_err = time.time()
                    self.message.emit(e.message)
                    delay = 10.0
            except Exception:
                pass
            self._poll_stop.wait(delay)
