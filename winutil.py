import sys


def apply_native(widget, edit=False, clickable=False):
    """Click xuyên + không chiếm focus. edit: nhận chuột và focus (chỉnh vị trí),
    clickable: nhận chuột nhưng không cướp focus của game.
    """
    if sys.platform != "win32":
        return
    import ctypes
    u = ctypes.windll.user32
    hwnd = int(widget.winId())
    style = u.GetWindowLongW(hwnd, -20)
    style |= 0x80000 | 0x80          # LAYERED | TOOLWINDOW
    if edit:
        style &= ~(0x20 | 0x08000000)
    elif clickable:
        style &= ~0x20
        style |= 0x08000000
    else:
        style |= 0x20 | 0x08000000   # TRANSPARENT | NOACTIVATE
    u.SetWindowLongW(hwnd, -20, style)
    force_topmost(widget)


def set_input_mode(widget, through):
    """through=True: click xuyên, không nhận focus (lúc chơi). False: nhận chuột và focus (lúc chỉnh vị trí).

    Phải đổi attribute WA_TransparentForMouseEvents trước khi đổi flag. Nếu attribute còn bật thì Qt tự giữ
    lại WindowTransparentForInput, cửa sổ vẫn click xuyên và không kéo thả được. Gọi show() lại sau khi đổi.
    """
    from PySide6.QtCore import Qt
    widget.setAttribute(Qt.WA_TransparentForMouseEvents, through)
    widget.setWindowFlag(Qt.WindowTransparentForInput, through)
    widget.setWindowFlag(Qt.WindowDoesNotAcceptFocus, through)


def force_topmost(widget):
    if sys.platform != "win32" or not widget.isVisible():
        return
    import ctypes
    # HWND_TOPMOST; NOMOVE|NOSIZE|NOACTIVATE|SHOWWINDOW
    ctypes.windll.user32.SetWindowPos(int(widget.winId()), -1, 0, 0, 0, 0, 0x2 | 0x1 | 0x10 | 0x40)


def chime():
    """Phát âm báo khi đổi bài (thread riêng)."""
    if sys.platform != "win32":
        return
    import threading

    def run():
        try:
            import winsound
            winsound.Beep(988, 70)
            winsound.Beep(1319, 90)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()
