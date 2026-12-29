"""Find the Silver Palace window, read its client area, and change its frame, size and position.

Only user32 window calls are used. We never open a handle to the game process: the window is
matched by Unreal Engine's window class (UnrealWindow) plus its title. If the game itself runs
elevated while this process runs without administrator rights, Windows UIPI denies window-modifying
and input-posting calls with ERROR_ACCESS_DENIED (5).
"""
import ctypes
import re
import time
from ctypes import wintypes

ERROR_ACCESS_DENIED = 5
UIPI_PAUSE_REASON = (
    "Silver Palace is running as administrator — restart the game without administrator rights for automation."
)


class _UnavailableDLL:
    def __init__(self, name: str):
        self._name = name

    def __getattr__(self, attr: str):
        def _unavailable(*_args, **_kwargs):
            raise RuntimeError(f"{self._name}.{attr} is only available on Windows")

        return _unavailable


def _last_error() -> int:
    fn = getattr(ctypes, "get_last_error", None)
    return int(fn()) if fn is not None else 0


def _set_last_error(code: int) -> None:
    fn = getattr(ctypes, "set_last_error", None)
    if fn is not None:
        fn(code)


GAME_CLASS = "UnrealWindow"
TITLE_RE = re.compile(r"silver\s*palace|白银之城", re.I)

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CAPTION, WS_THICKFRAME, WS_MAXIMIZEBOX = 0x00C00000, 0x00040000, 0x00010000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x10, 0x20
SW_RESTORE = 9
MONITOR_DEFAULTTONEAREST = 2
_UIPI_PROBE_NAME = "SilverPalaceBureau.UipiProbe"
_UIPI_PROBE_MSG = 0


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


if hasattr(ctypes, "WinDLL"):
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindowAsync.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT
    user32.AdjustWindowRectExForDpi.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD,
                                                wintypes.BOOL, wintypes.DWORD, wintypes.UINT]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
else:
    user32 = _UnavailableDLL("user32")
    kernel32 = _UnavailableDLL("kernel32")
    _EnumProc = None


def _text(fn, hwnd, size=256):
    buf = ctypes.create_unicode_buffer(size)
    fn(hwnd, buf, size)
    return buf.value


def _check(ok, what):
    if not ok:
        err = _last_error()
        if err == ERROR_ACCESS_DENIED:
            raise PermissionError(f"Access denied (Windows UIPI): {UIPI_PAUSE_REASON}")
        raise OSError(err, f"{what} failed")


def _uipi_probe_msg() -> int:
    global _UIPI_PROBE_MSG
    if not _UIPI_PROBE_MSG:
        _UIPI_PROBE_MSG = int(user32.RegisterWindowMessageW(_UIPI_PROBE_NAME) or 0)
    return _UIPI_PROBE_MSG


def is_uipi_blocked(hwnd) -> bool:
    """Zero-handle UIPI probe using only user32 (never calls OpenProcess on the game).

    Returns True only when PostMessageW of a private registered message fails with
    ERROR_ACCESS_DENIED (5), indicating the target window belongs to an elevated process.
    """
    if not hwnd or isinstance(user32, _UnavailableDLL):
        return False
    msg = _uipi_probe_msg()
    if not msg:
        return False
    _set_last_error(0)
    ok = user32.PostMessageW(hwnd, msg, 0, 0)
    return (not ok) and (_last_error() == ERROR_ACCESS_DENIED)


def list_windows():
    """[(hwnd, class, title)] of visible top-level windows."""
    out = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            out.append((hwnd, _text(user32.GetClassNameW, hwnd), _text(user32.GetWindowTextW, hwnd)))
        return True

    user32.EnumWindows(_EnumProc(cb), 0)
    return out


def find_game_window(title_re=TITLE_RE, cls=GAME_CLASS):
    """hwnd of the game window, or None if not running."""
    for hwnd, c, t in list_windows():
        if c == cls and title_re.search(t):
            return hwnd
    return None


def title(hwnd):
    return _text(user32.GetWindowTextW, hwnd)


def is_valid(hwnd):
    return bool(hwnd) and bool(user32.IsWindow(hwnd))


def is_foreground(hwnd):
    return bool(hwnd) and user32.GetForegroundWindow() == hwnd and not user32.IsIconic(hwnd)


def focus(hwnd):
    """Bring the window to the front. Borrows the foreground thread's input queue when allowed,
    and returns False cleanly if Windows UIPI or focus rules deny activation."""
    if not hwnd:
        return False
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    me = kernel32.GetCurrentThreadId()
    attached = False
    if fg_thread and fg_thread != me:
        attached = bool(user32.AttachThreadInput(me, fg_thread, True))
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindowAsync(hwnd, SW_RESTORE)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, fg_thread, False)
    for _ in range(10):  # activation lands asynchronously
        if is_foreground(hwnd):
            return True
        time.sleep(0.05)
    return False


def is_maximized(hwnd):
    return bool(user32.IsZoomed(hwnd))


def is_minimized(hwnd):
    return bool(user32.IsIconic(hwnd))


def client_rect(hwnd):
    """(left, top, width, height) of the client area in screen pixels."""
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, r.right, r.bottom


def window_rect(hwnd):
    """(left, top, right, bottom) of the whole window in screen pixels."""
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def get_style(hwnd):
    return user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & 0xFFFFFFFF


def monitor(hwnd):
    """(monitor rect, work-area rect) of the monitor the window is on, as RECTs."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info))
    return info.rcMonitor, info.rcWork


def frame_for_client(hwnd, w, h):
    exstyle = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
    r = wintypes.RECT(0, 0, w, h)
    _check(user32.AdjustWindowRectExForDpi(ctypes.byref(r), get_style(hwnd), False, exstyle,
                                           user32.GetDpiForWindow(hwnd)), "AdjustWindowRectExForDpi")
    return r


def set_style(hwnd, style):
    _set_last_error(0)
    prev = user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style)
    _check(prev != 0 or _last_error() == 0, "SetWindowLongPtrW")


def set_window_pos(hwnd, x, y, w, h, flags=0):
    _check(user32.SetWindowPos(hwnd, None, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE | flags), "SetWindowPos")


def set_client_rect(hwnd, x, y, w, h, flags=0):
    f = frame_for_client(hwnd, w, h)
    set_window_pos(hwnd, x + f.left, y + f.top, f.right - f.left, f.bottom - f.top, flags)


if __name__ == "__main__":
    hwnd = find_game_window()
    if hwnd:
        print(f"game window: hwnd={hwnd:#x} title={title(hwnd)!r} client={client_rect(hwnd)} "
              f"foreground={is_foreground(hwnd)} style={get_style(hwnd):#010x}")
    else:
        print("game window not found; UnrealWindow windows seen:")
        for h, cls, t in list_windows():
            if cls == GAME_CLASS:
                print(f"  {h:#x} {t!r}")
