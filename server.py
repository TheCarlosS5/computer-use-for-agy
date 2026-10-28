"""computer-use: servidor MCP (stdio) sin dependencias para controlar Windows.

Al estilo del Computer Use de Codex: un cursor virtual del agente vuela hasta cada objetivo,
un marco del color del agente avisa de que la PC esta en uso, y el raton real del usuario
solo se "toma prestado" durante el clic. Si el usuario hace clic o pulsa una tecla, la
siguiente accion del agente se cancela y se le pide que vuelva a mirar; Esc lo detiene.

Herramientas: screenshot, click, double_click, right_click, move, drag, scroll, type, key,
open_app, list_windows, focus_window, cursor_position, wait, hide_cursor. Las coordenadas van
en el espacio de la captura que devuelve `screenshot` (ancho maximo CU_MAX_WIDTH).

Variables de entorno:
  CU_MAX_WIDTH=1280        ancho maximo de la captura
  CU_SCREEN=primary|all    monitor principal o escritorio virtual completo
  CU_RESTORE_CURSOR=1      devolver el raton real a su sitio tras cada accion
  CU_AUTO_SCREENSHOT=1     cada accion devuelve tambien una captura nueva
  CU_OVERLAY=1             mostrar cursor virtual y marco de sesion
  CU_WATCH_USER=1          pausar/detener al agente si el usuario interviene
  CU_AGENT_NAME=Claude     nombre en la etiqueta y el aviso
  CU_ACCENT=D97757         color del agente (hex RGB)
  CU_IDLE_HIDE=45          segundos sin actividad hasta ocultar todo (0 = nunca)
  CU_STOP_HOLD=120         segundos que el agente queda bloqueado tras Esc
"""
import base64
import ctypes
import json
import os
import struct
import sys
import tempfile
import time
import zlib
from contextlib import contextmanager
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor: pixeles fisicos
except Exception:
    user32.SetProcessDPIAware()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # `python -I` no la añade
import overlay  # noqa: E402  (necesita el DPI awareness ya fijado)

MAX_W = int(os.environ.get("CU_MAX_WIDTH", "1280"))
RESTORE = os.environ.get("CU_RESTORE_CURSOR", "1") == "1"
AUTO_SHOT = os.environ.get("CU_AUTO_SCREENSHOT", "1") == "1"

if os.environ.get("CU_SCREEN", "primary") == "all":
    SX, SY, SW, SH = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
else:
    SX, SY, SW, SH = 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
SCALE = min(1.0, MAX_W / SW)
SHOT_W, SHOT_H = max(1, round(SW * SCALE)), max(1, round(SH * SCALE))

OV = overlay.Overlay() if os.environ.get("CU_OVERLAY", "1") == "1" else None
if OV and OV.error:
    print(f"computer-use: overlay desactivado: {OV.error}", file=sys.stderr)
    OV = None

# ---------------------------------------------------------------- SendInput
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

_sig(user32.SendInput, wt.UINT, wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_sig(user32.SetCursorPos, wt.BOOL, ctypes.c_int, ctypes.c_int)
_sig(user32.GetCursorPos, wt.BOOL, ctypes.POINTER(overlay.POINT))
_sig(user32.MapVirtualKeyW, wt.UINT, wt.UINT, wt.UINT)
_sig(user32.VkKeyScanW, ctypes.c_short, wt.WCHAR)
_sig(user32.GetDC, wt.HDC, wt.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, wt.HWND, wt.HDC)
_sig(user32.GetForegroundWindow, wt.HWND)
_sig(user32.SetForegroundWindow, wt.BOOL, wt.HWND)
_sig(user32.BringWindowToTop, wt.BOOL, wt.HWND)
_sig(user32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
_sig(user32.IsIconic, wt.BOOL, wt.HWND)
_sig(user32.IsWindowVisible, wt.BOOL, wt.HWND)
_sig(user32.GetWindowTextLengthW, ctypes.c_int, wt.HWND)
_sig(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_sig(user32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
_sig(user32.GetWindowLongW, wt.LONG, wt.HWND, ctypes.c_int)
_sig(user32.GetWindow, wt.HWND, wt.HWND, wt.UINT)
_sig(user32.GetClassNameW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_sig(user32.EnumWindows, wt.BOOL, WNDENUMPROC, wt.LPARAM)
_sig(user32.AttachThreadInput, wt.BOOL, wt.DWORD, wt.DWORD, wt.BOOL)
_sig(kernel32.GetCurrentThreadId, wt.DWORD)
_sig(kernel32.OpenProcess, wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
_sig(kernel32.CloseHandle, wt.BOOL, wt.HANDLE)
_sig(kernel32.QueryFullProcessImageNameW, wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
_sig(gdi32.CreateCompatibleDC, wt.HDC, wt.HDC)
_sig(gdi32.CreateCompatibleBitmap, wt.HBITMAP, wt.HDC, ctypes.c_int, ctypes.c_int)
_sig(gdi32.SelectObject, wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
_sig(gdi32.DeleteObject, wt.BOOL, wt.HGDIOBJ)
_sig(gdi32.DeleteDC, wt.BOOL, wt.HDC)
_sig(gdi32.SetStretchBltMode, ctypes.c_int, wt.HDC, ctypes.c_int)
_sig(gdi32.SetBrushOrgEx, wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
_sig(gdi32.StretchBlt, wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.DWORD)
_sig(gdi32.GetDIBits, ctypes.c_int, wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
     ctypes.c_void_p, wt.UINT)
try:
    _dwm = ctypes.WinDLL("dwmapi")
    _sig(_dwm.DwmGetWindowAttribute, ctypes.c_long, wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD)
except OSError:
    _dwm = None

M_MOVE, M_LDOWN, M_LUP, M_RDOWN, M_RUP, M_MDOWN, M_MUP = 0x1, 0x2, 0x4, 0x8, 0x10, 0x20, 0x40
M_WHEEL, M_HWHEEL, M_VDESK, M_ABS = 0x800, 0x1000, 0x4000, 0x8000
K_KEYUP, K_UNICODE, K_EXT = 0x2, 0x4, 0x1


class Interrupted(Exception):
    """El usuario intervino o detuvo al agente: la accion no se hizo (o se corto)."""


def _guard(done=""):
    """Lanza Interrupted si el usuario detuvo (Esc) o intervino desde la ultima accion."""
    if not OV:
        return
    k = OV.take_interrupt()
    if k == "stop":
        raise Interrupted("DETENIDO: el usuario pulso Esc para quitarte el control de la PC. "
                          "No hagas mas acciones: termina la tarea y explicale hasta donde llegaste.")
    if k:
        raise Interrupted(f"PAUSA: el usuario intervino ({k}) mientras trabajabas{done}. "
                          "La pantalla o la ventana activa pueden haber cambiado (una ventana minimizada, "
                          "otra en primer plano...). Haz screenshot, comprueba la ventana activa y "
                          "solo entonces continua.")


def _send(inp):
    if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
        raise OSError("SendInput fallo (ventana elevada/UAC en primer plano?)")


def _mouse(flags, data=0, at=None):
    """Evento de raton; con `at` (pixeles reales) lleva su propia posicion absoluta,
    asi el clic cae donde debe aunque el cursor se mueva justo despues."""
    dx = dy = 0
    if at is not None:
        vx, vy, vw, vh = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        dx = round((at[0] - vx) * 65535 / max(1, vw - 1))
        dy = round((at[1] - vy) * 65535 / max(1, vh - 1))
        flags |= M_MOVE | M_ABS | M_VDESK
    i = INPUT(type=0)
    i.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    _send(i)


def _vk(vk, up=False, ext=False):
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), (K_KEYUP if up else 0) | (K_EXT if ext else 0), 0, 0)
    _send(i)


def _uni(ch, up=False):
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(0, ord(ch), K_UNICODE | (K_KEYUP if up else 0), 0, 0)
    _send(i)


# ------------------------------------------------------------------ ventanas
def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _exe(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return "?"
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return "?"
    finally:
        kernel32.CloseHandle(h)


def active_window():
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None, "(ninguna)", ""
    return hwnd, _title(hwnd) or "(sin titulo)", _exe(hwnd)


def _describe_active():
    hwnd, title, exe = active_window()
    text = f"Ventana activa: «{title}» ({exe})"
    rect = _window_rect_shot(hwnd) if hwnd else None
    if rect:
        text += " en x={} y={} ancho={} alto={}".format(*rect)
    return text


def _app_windows():
    """Ventanas de aplicacion visibles para el usuario (como la barra de tareas)."""
    out = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
            return True
        if _dwm:
            cloaked = wt.DWORD()
            _dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
            if cloaked.value:
                return True
        title = _title(hwnd)
        if title and title != "Program Manager":
            out.append((hwnd, title, _exe(hwnd), bool(user32.IsIconic(hwnd))))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def focus_window(query):
    q = query.lower()
    matches = [w for w in _app_windows() if q in w[1].lower() or q in w[2].lower()]
    if not matches:
        names = "; ".join(f"«{t}» ({e})" for _, t, e, _ in _app_windows())
        raise ValueError(f"no hay ninguna ventana que contenga '{query}'. Ventanas abiertas: {names}")
    _bring_to_front(matches[0][0], matches[0][1])


def _bring_to_front(hwnd, title):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    fg = user32.GetForegroundWindow()
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = bool(other and other != me and user32.AttachThreadInput(me, other, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, other, False)
    time.sleep(0.3)
    if user32.GetForegroundWindow() != hwnd:  # bloqueo de primer plano: un Alt "desbloquea"
        _vk(0x12)
        _vk(0x12, up=True)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)
    if user32.GetForegroundWindow() != hwnd:
        raise RuntimeError(f"Windows no dejo traer al frente «{title}». Prueba haciendo clic en "
                           "su boton de la barra de tareas.")


def _window_rect_shot(hwnd):
    r = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    x0, y0 = to_shot(r.left, r.top)
    x1, y1 = to_shot(r.right, r.bottom)
    return x0, y0, x1 - x0, y1 - y0


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
                ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND),
                ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]


_sig(user32.GetGUIThreadInfo, wt.BOOL, wt.DWORD, ctypes.POINTER(GUITHREADINFO))
_sig(user32.ClientToScreen, wt.BOOL, wt.HWND, ctypes.POINTER(overlay.POINT))
_sig(user32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))


def _point_at_focus():
    """Lleva el puntero del agente a donde va a escribir: el caret si la app lo expone,
    si no el centro de la ventana activa. Solo visual: el raton real no se toca."""
    if not OV:
        return
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return
    gti = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(hwnd, None), ctypes.byref(gti)) and gti.hwndCaret:
        p = overlay.POINT(gti.rcCaret.left, gti.rcCaret.bottom)
        user32.ClientToScreen(gti.hwndCaret, ctypes.byref(p))
        OV.move_to(p.x + 2, p.y + 2, wait=False)
        return
    r = wt.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(r)) and r.right > r.left:
        cx = min(max((r.left + r.right) // 2, SX + 10), SX + SW - 10)
        cy = min(max((r.top + r.bottom) // 2, SY + 10), SY + SH - 10)
        OV.move_to(cx, cy, wait=False)


def _require_window(expect):
    if not expect:
        return
    _, title, exe = active_window()
    if expect.lower() not in title.lower() and expect.lower() not in exe.lower():
        raise ValueError(f"NO se ejecuto: la ventana activa es «{title}» ({exe}), no '{expect}'. "
                         "Usa focus_window o haz clic en la ventana correcta y vuelve a intentarlo.")


# ------------------------------------------------------------------- teclas
VK = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "shift": 0x10, "ctrl": 0x11,
    "control": 0x11, "alt": 0x12, "pause": 0x13, "capslock": 0x14, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25,
    "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E,
    "del": 0x2E, "win": 0x5B, "windows": 0x5B, "super": 0x5B, "meta": 0x5B, "cmd": 0x5B,
    "apps": 0x5D, "menu": 0x5D,
}
for _n in range(1, 25):
    VK[f"f{_n}"] = 0x6F + _n
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D}


def _key_code(name):
    n = name.strip().lower()
    if n in VK:
        return VK[n]
    if len(n) == 1:
        r = user32.VkKeyScanW(n)
        if r != -1:
            return r & 0xFF
    raise ValueError(f"tecla desconocida: {name}")


def press(combo):
    codes = [_key_code(p) for p in combo.split("+") if p.strip()]
    for c in codes:
        _vk(c, ext=c in EXTENDED)
    for c in reversed(codes):
        _vk(c, up=True, ext=c in EXTENDED)


def type_text(text, delay=0.005):
    text = text.replace("\r\n", "\n")
    for n, ch in enumerate(text):
        if n % 8 == 0:  # el usuario puede intervenir a mitad de un texto largo
            _guard(f": se escribieron {n} de {len(text)} caracteres y se corto el resto")
        if ch == "\n":
            press("enter")
            if n + 1 < len(text):
                _settle(0.35)  # tras Enter la app suele re-renderizar y mover el foco (Trello, chats...)
        elif ch == "\t":
            press("tab")
        else:
            _uni(ch)
            _uni(ch, up=True)
        time.sleep(delay)


# -------------------------------------------------------------------- raton
def to_real(x, y):
    rx = min(max(round(x / SCALE), 0), SW - 1) + SX
    ry = min(max(round(y / SCALE), 0), SH - 1) + SY
    return rx, ry


def to_shot(rx, ry):
    return round((rx - SX) * SCALE), round((ry - SY) * SCALE)


def _real_pos():
    p = overlay.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _fly(rx, ry):
    if OV:
        OV.move_to(rx, ry)
    _guard()  # el usuario pudo intervenir durante el vuelo


@contextmanager
def _borrow_cursor(restore=RESTORE):
    """Toma el raton real para una accion y lo devuelve donde estaba el usuario."""
    saved = _real_pos()
    try:
        yield
    finally:
        if restore:
            time.sleep(0.06)  # que la app procese el evento antes de mover el cursor
            user32.SetCursorPos(*saved)


BTN = {"left": (M_LDOWN, M_LUP), "right": (M_RDOWN, M_RUP), "middle": (M_MDOWN, M_MUP)}


_sig(user32.WindowFromPoint, wt.HWND, overlay.POINT)
_sig(user32.GetAncestor, wt.HWND, wt.HWND, wt.UINT)
TASKBAR_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


def _class_at(rx, ry):
    hwnd = user32.WindowFromPoint(overlay.POINT(rx, ry))
    root = user32.GetAncestor(hwnd, 2) if hwnd else None  # GA_ROOT
    cls = ctypes.create_unicode_buffer(64)
    if root:
        user32.GetClassNameW(root, cls, 64)
    return cls.value


def _follow_taskbar_launch(known, timeout=8.0):
    """Tras un clic en la barra de tareas la app nueva suele abrirse sin foco (la barra se queda
    con el teclado). Esperar su ventana y traerla al frente. Devuelve una nota o ''."""
    t_end = time.time() + timeout
    while time.time() < t_end:
        time.sleep(0.4)
        fg_hwnd, title, exe = active_window()
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(fg_hwnd, cls, 64)
        new = [w for w in _app_windows() if w[0] not in known]
        if new and new[0][1]:
            time.sleep(0.6)  # que termine de crearse antes de pedir el foco
            try:
                _bring_to_front(new[0][0], new[0][1])
            except RuntimeError:
                pass
            return f"; se abrio «{_title(new[0][0])}» y se trajo al frente"
        if exe.lower() in ("searchhost.exe", "startmenuexperiencehost.exe"):
            return "; se abrio el menu Inicio / busqueda"
        if cls.value not in TASKBAR_CLASSES and title != "(sin titulo)":
            return f"; ahora esta al frente «{title}»"  # la app ya existia y la barra la activo
        # ventana provisional sin titulo (Firefox, Electron...): esperar a la definitiva
    return f"; la barra de tareas no abrio ni activo ninguna ventana en {timeout:.0f} s"


def click(x, y, button="left", count=1):
    """Devuelve una nota extra para la respuesta ('' normalmente)."""
    down, up = BTN[button]
    at = to_real(x, y)
    on_taskbar = button == "left" and _class_at(*at) in TASKBAR_CLASSES
    known = {w[0] for w in _app_windows()} if on_taskbar else None
    _fly(*at)
    if OV:
        OV.pulse()
    with _borrow_cursor():
        _mouse(0, at=at)
        for n in range(count):
            _mouse(down, at=at)
            _mouse(up, at=at)
            if n + 1 < count:
                time.sleep(0.03)
    return _follow_taskbar_launch(known) if on_taskbar else ""


def move(x, y):
    """Hover: aqui el raton real SI se queda en el objetivo (para tooltips/menus)."""
    at = to_real(x, y)
    _fly(*at)
    _mouse(0, at=at)


def drag(x1, y1, x2, y2):
    a, b = to_real(x1, y1), to_real(x2, y2)
    _fly(*a)
    if OV:
        OV.pulse()
    with _borrow_cursor():
        _mouse(0, at=a)
        _mouse(M_LDOWN, at=a)
        try:
            steps = 30
            for s in range(1, steps + 1):
                e = s / steps
                e = e * e * (3 - 2 * e)
                p = (round(a[0] + (b[0] - a[0]) * e), round(a[1] + (b[1] - a[1]) * e))
                _mouse(0, at=p)
                if OV:
                    OV.jump(*p)
                time.sleep(0.012)
        finally:
            _mouse(M_LUP, at=b)


def scroll(x, y, dx=0, dy=0):
    """dy>0 baja, dy<0 sube; dx>0 derecha. Unidades = 'clics' de rueda."""
    at = to_real(x, y)
    _fly(*at)
    with _borrow_cursor():
        _mouse(0, at=at)
        for _ in range(abs(int(dy))):
            _mouse(M_WHEEL, -120 if dy > 0 else 120, at=at)
            time.sleep(0.02)
        for _ in range(abs(int(dx))):
            _mouse(M_HWHEEL, 120 if dx > 0 else -120, at=at)
            time.sleep(0.02)


_START_APPS = {"t": 0.0, "apps": []}
BROWSERS = {"brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}


def _start_apps():
    """Lista "Todas las apps" del menu Inicio: [(nombre, AppID)] (cache de 5 min)."""
    if time.time() - _START_APPS["t"] > 300:
        import subprocess
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                              "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                              "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }"],
                             capture_output=True, timeout=30, creationflags=0x08000000)  # CREATE_NO_WINDOW
        apps = [ln.split("\t", 1) for ln in out.stdout.decode("utf-8", "replace").splitlines() if "\t" in ln]
        _START_APPS.update(t=time.time(), apps=apps)
    return _START_APPS["apps"]


# Windows puede estar en ingles aunque el agente/usuario pida las apps en español
ALIASES = {
    "calculadora": "calculator", "bloc de notas": "notepad", "explorador de archivos": "file explorer",
    "explorador": "file explorer", "configuracion": "settings", "configuración": "settings",
    "ajustes": "settings", "simbolo del sistema": "command prompt", "símbolo del sistema": "command prompt",
    "terminal": "terminal", "reloj": "clock", "alarmas": "clock", "camara": "camera", "cámara": "camera",
    "fotos": "photos", "correo": "outlook", "calendario": "calendar", "mapas": "maps", "tiempo": "weather",
    "recortes": "snipping tool", "herramienta recortes": "snipping tool", "grabadora": "sound recorder",
    "administrador de tareas": "task manager", "panel de control": "control panel", "tienda": "microsoft store",
}


def _match_app(query):
    q = query.casefold().strip()
    q = ALIASES.get(q, q)
    best = None
    for name, appid in _start_apps():
        n = name.casefold()
        if "uninstall" in n or "desinstalar" in n:
            continue
        if n == q:
            score = 0
        elif n.startswith(q):
            score = 1
        elif q in n:
            score = 2
        elif all(w in n for w in q.split()):
            score = 3
        else:
            continue
        cand = (score, len(n), name, appid)
        best = min(best, cand) if best else cand
    return best[2:] if best else None


def _wait_new_window(before, name, timeout=8.0):
    for _ in range(int(timeout / 0.5)):
        time.sleep(0.5)
        hwnd, title, exe = active_window()
        if not hwnd or hwnd == before or title.lower() in ("start menu", "search", "inicio", "búsqueda"):
            continue
        if exe.lower() in ("searchhost.exe", "startmenuexperiencehost.exe"):
            continue
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value == "#32770":  # cuadro de dialogo: casi siempre un error de Windows
            raise RuntimeError(f"Windows mostro un dialogo «{title}» en vez de abrir '{name}' (probablemente un "
                               "error). Haz screenshot, cierralo y prueba otro nombre o buscalo en el menu Inicio.")
        return True
    return False


def open_app(name):
    """Abre un programa como lo haria un usuario desde Inicio.

    1. Si esta en "Todas las apps" del menu Inicio, lo abre desde ahi (shell:AppsFolder).
    2. Si no, tecla Windows + escribir el nombre + Enter (busqueda de Inicio).
    Devuelve una descripcion del metodo usado."""
    before = active_window()[0]
    if OV:  # el puntero va a la barra de tareas, como quien abre Inicio
        OV.move_to(SX + SW // 2, SY + SH - round(24 * overlay._dpi_scale()))
        OV.pulse()
    match = _match_app(name)
    if match:
        import subprocess
        known = {w[0] for w in _app_windows()}
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{match[1]}"])
        # la ventana nueva puede abrirse DETRAS (bloqueo de primer plano): buscarla y traerla
        for _ in range(24):
            time.sleep(0.5)
            new = [w for w in _app_windows() if w[0] not in known]
            if new:
                time.sleep(0.4)
                _bring_to_front(new[0][0], new[0][1])
                return f"abierto desde Todas las apps de Inicio: «{match[0]}» y traido al frente"
        # app de instancia unica ya abierta: traer la existente
        word = match[0].casefold()
        same = [w for w in _app_windows() if word in w[1].casefold()]
        if same:
            _bring_to_front(same[0][0], same[0][1])
            return f"«{match[0]}» ya estaba abierta: traida al frente"
        raise RuntimeError(f"se lanzo «{match[0]}» desde Inicio pero no aparecio ninguna ventana nueva en 12 s. "
                           "Haz screenshot: puede seguir cargando.")
    press("win")
    time.sleep(1.0)
    _guard()
    type_text(name)
    time.sleep(1.8)  # que la busqueda encuentre resultados
    _guard()
    press("enter")
    if _wait_new_window(before, name):
        _, title, exe = active_window()
        if exe.lower() in BROWSERS:
            raise RuntimeError(f"'{name}' NO parece estar instalado: no esta en la lista de apps de Inicio y la "
                               f"busqueda abrio una busqueda web en el navegador («{title}»). No sigas como si se "
                               "hubiera abierto: elige otra app o avisa al usuario.")
        return "abierto con la busqueda de Inicio"
    import difflib
    similar = difflib.get_close_matches(name, [n for n, _ in _start_apps()], n=5, cutoff=0.4)
    raise RuntimeError(f"'{name}' no esta en la lista de apps de Inicio y la busqueda no abrio ninguna ventana. "
                       f"Apps parecidas instaladas: {', '.join(similar) or '(ninguna)'}. Haz screenshot y prueba "
                       "con uno de esos nombres.")


# ------------------------------------------------- UI Automation (pantalla en texto)
UIA_PS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uia.ps1")


class _UiaWorker:
    """Windows PowerShell persistente con UI Automation cargado: evita ~5 s de arranque por consulta."""
    script = UIA_PS
    label = "UI Automation"

    def __init__(self):
        self.proc = None
        self.lines = None

    def _start(self):
        import queue
        import subprocess
        import threading
        self.proc = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                      "-File", self.script, "-Loop"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self.lines = queue.Queue()
        out, q = self.proc.stdout, self.lines
        threading.Thread(target=lambda: [q.put(ln) for ln in iter(out.readline, b"")], daemon=True).start()
        self._read(30)  # {"ready":true}

    def _read(self, timeout):
        import queue
        try:
            return json.loads(self.lines.get(timeout=timeout).decode("utf-8", "replace"))
        except queue.Empty:
            self.close()
            raise RuntimeError(f"{self.label} no respondio en {timeout} s (ventana muy grande o colgada); "
                               "usa la captura")

    def query(self, hwnd, timeout=20):
        if not self.proc or self.proc.poll() is not None:
            self._start()
        self.proc.stdin.write(f"{hwnd}\n".encode())
        self.proc.stdin.flush()
        data = self._read(timeout)
        if "error" in data:
            raise RuntimeError(f"{self.label}: " + data["error"][:300])
        return data

    def close(self):
        if self.proc:
            self.proc.kill()
        self.proc = None


_UIA = _UiaWorker()


def ui_elements(hwnd=None):
    """Elementos de la ventana (activa por defecto): [(nombre, tipo, cx, cy, w, h, habilitado)]
    en coordenadas de captura (cx, cy = centro). Usa UI Automation via Windows PowerShell."""
    hwnd = hwnd or user32.GetForegroundWindow()
    if not hwnd:
        return []
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    data = _UIA.query(int(hwnd))
    rx, ry, rw, rh = data.get("root") or (r.left, r.top, r.right - r.left, r.bottom - r.top)
    # la consulta corre en un proceso sin DPI-aware: reescalar del rect raiz al rect fisico real
    kx = (r.right - r.left) / rw if rw else 1.0
    ky = (r.bottom - r.top) / rh if rh else 1.0
    items = data.get("items") or []
    if items and not isinstance(items[0], list):  # ConvertTo-Json aplana listas de un elemento
        items = [items]
    res = []
    for name, kind, x, y, w, h, enabled in items:
        px, py = r.left + (x - rx) * kx, r.top + (y - ry) * ky
        pw, ph = w * kx, h * ky
        cx, cy = to_shot(px + pw / 2, py + ph / 2)
        res.append((name or "", kind, cx, cy, round(pw * SCALE), round(ph * SCALE), bool(enabled)))
    return res


OCR_PS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr.ps1")


class _OcrWorker(_UiaWorker):
    script = OCR_PS
    label = "OCR"


_OCR = _OcrWorker()


def ocr_lines(hwnd=None):
    """Texto visible por OCR en la ventana (activa por defecto; 0 = pantalla entera):
    [(texto, cx, cy, w, h, [(palabra, cx, cy, w, h), ...])] en coordenadas de captura.
    Se hace OCR a la pantalla completa a tamaño real y se filtra por la ventana: el motor de Windows
    devuelve rectangulos desplazados en imagenes pequeñas (corrige un angulo de texto interno)."""
    if hwnd == 0:
        left, top, right, bottom = SX, SY, SX + SW, SY + SH
    else:
        hwnd = hwnd or user32.GetForegroundWindow()
        r = wt.RECT()
        if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return []
        left, top = max(r.left, SX), max(r.top, SY)
        right, bottom = min(r.right, SX + SW), min(r.bottom, SY + SH)
    if right - left < 8 or bottom - top < 8:
        return []
    _OCR.n = getattr(_OCR, "n", 0) + 1
    path = os.path.join(tempfile.gettempdir(), f"cu_ocr_{os.getpid()}_{_OCR.n}.png")  # el worker retiene el anterior
    with open(path, "wb") as f:
        f.write(_png(SW, SH, _grab((0, 0, SW, SH), SW, SH)))
    try:
        data = _OCR.query(path, timeout=30)
    finally:
        for k in range(max(1, _OCR.n - 3), _OCR.n):  # limpiar los viejos (si aun estan bloqueados, se reintenta luego)
            try:
                os.remove(os.path.join(tempfile.gettempdir(), f"cu_ocr_{os.getpid()}_{k}.png"))
            except OSError:
                pass

    def box(x, y, bw, bh):
        cx, cy = to_shot(SX + x + bw / 2, SY + y + bh / 2)
        return cx, cy, round(bw * SCALE), round(bh * SCALE)

    out = []
    for ln in data.get("lines") or []:
        words = ln["words"]
        if words and not isinstance(words[0], list):  # PowerShell aplana listas de un elemento
            words = [words]
        words = [w for w in words if left <= SX + w[1] + w[3] / 2 <= right and top <= SY + w[2] + w[4] / 2 <= bottom]
        if not words:
            continue
        x0, y0 = min(w[1] for w in words), min(w[2] for w in words)
        x1, y1 = max(w[1] + w[3] for w in words), max(w[2] + w[4] for w in words)
        out.append((" ".join(w[0] for w in words), *box(x0, y0, x1 - x0, y1 - y0),
                    [(t, *box(x, y, bw, bh)) for t, x, y, bw, bh in words]))
    return out


def _format_ocr(lines):
    rows = [f"- «{t}» en ({cx},{cy})" for t, cx, cy, *_ in lines]
    return "\n".join(rows) if rows else "(el OCR no encontro texto; usa la captura)"


def _find_text(query, nth=1, window=None):
    """(texto, cx, cy, semiancho) del texto visible que coincide con query (palabras consecutivas)."""
    lines = ocr_lines(_resolve_window(window))
    import difflib
    q = "".join(query.casefold().split())  # sin espacios: el OCR a veces parte palabras ('Nom bre:')
    exact, starts, within, fuzzy = [], [], [], []
    for t, lcx, lcy, lw, lh, words in lines:
        for i in range(len(words)):
            for j in range(i, min(len(words), i + 8)):  # tramos de palabras consecutivas
                span = words[i:j + 1]
                joined = "".join(w[0] for w in span).casefold()
                if len(joined) > len(q) + 4:
                    break
                if q in joined:
                    kind = exact if joined == q else starts if joined.startswith(q) else within
                elif len(q) >= 4 and difflib.SequenceMatcher(None, q, joined).ratio() >= 0.8:
                    kind = fuzzy
                else:
                    continue
                x0 = min(w[1] - w[3] / 2 for w in span)
                x1 = max(w[1] + w[3] / 2 for w in span)
                kind.append((" ".join(w[0] for w in span), round((x0 + x1) / 2),
                             round(sum(w[2] for w in span) / len(span)), round((x1 - x0) / 2)))
    pool = exact + starts + within + fuzzy
    if len(pool) < nth:
        seen = [t for t, *_ in lines][:40]
        raise ValueError(f"no veo el texto '{query}' en {window or 'la ventana activa'}. Texto visible: "
                         f"{', '.join(repr(t) for t in seen)}")
    return pool[nth - 1]


_sig(user32.FindWindowW, wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
TASKBAR_NAMES = {"taskbar", "barra de tareas", "barra"}


def _resolve_window(query):
    """None -> ventana activa; 'barra de tareas' -> la barra; si no, la primera ventana que coincida."""
    if not query:
        return None
    if query.casefold().strip() in TASKBAR_NAMES:
        return user32.FindWindowW("Shell_TrayWnd", None)
    q = query.casefold()
    for hwnd, title, exe, _ in _app_windows():
        if q in title.casefold() or q in exe.casefold():
            return hwnd
    raise ValueError(f"no hay ninguna ventana que contenga '{query}' (usa list_windows)")


def _find_element(name, kind=None, nth=1, window=None):
    els = ui_elements(_resolve_window(window))
    q = name.casefold().strip()
    pools = (
        [e for e in els if e[0].casefold().strip() == q],
        [e for e in els if e[0].casefold().startswith(q)],
        [e for e in els if q in e[0].casefold()],
    )
    for pool in pools:
        if kind:
            pool = [e for e in pool if e[1].casefold() == kind.casefold()]
        # preferir controles con los que se interactua sobre texto estatico
        pool.sort(key=lambda e: (e[1] == "Text", not e[6]))
        if len(pool) >= nth:
            return pool[nth - 1]
    names = sorted({e[0] for e in els if e[0]})[:60]
    raise ValueError(f"no hay ningun elemento llamado '{name}' en {window or 'la ventana activa'}. Algunos: "
                     f"{', '.join(repr(n) for n in names)}")


def _format_elements(els):
    rows = [f'- {k} «{n}» en ({x},{y}){"" if en else " [deshabilitado]"}' for n, k, x, y, _, _, en in els]
    return "\n".join(rows) if rows else "(la ventana no expone elementos de UI Automation; usa la captura)"


# ------------------------------------------------------------------ captura
def _png(w, h, bgra):
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    stride = w * 3
    raw = b"".join(b"\x00" + bytes(rgb[y * stride:(y + 1) * stride]) for y in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))


_DUP = {"obj": None, "fails": 0}


def _grab_dxgi(src, out_w, out_h):
    """Desktop Duplication (ve el menu Inicio y demas paneles modernos). None -> usar GDI."""
    if _DUP["fails"] >= 3 or os.environ.get("CU_CAPTURE", "dxgi") != "dxgi" or (SX, SY) != (0, 0):
        return None
    try:
        if _DUP["obj"] is None:
            import capture
            _DUP["obj"] = capture.Duplicator(SX, SY)
            if _DUP["obj"].size != (SW, SH):
                raise OSError(f"tamaño de salida {_DUP['obj'].size} != {(SW, SH)}")
        bgra = _DUP["obj"].grab(out_w, out_h, src)
        if max(bgra[::997]) == 0:  # fotograma negro: no fiarse
            raise OSError("fotograma negro")
        _DUP["fails"] = 0
        return bgra
    except Exception as e:
        _DUP["fails"] += 1
        print(f"computer-use: Desktop Duplication fallo ({_DUP['fails']}), uso GDI: {e}", file=sys.stderr)
        if _DUP["obj"]:
            _DUP["obj"].close()
        _DUP["obj"] = None
        return None


SETTLE_MAX = float(os.environ.get("CU_SETTLE_MAX", "0.4"))
SETTLE_QUIET = float(os.environ.get("CU_SETTLE_QUIET", "0.07"))


def _settle(max_s=None):
    """Espera a que la interfaz reaccione: hasta SETTLE_MAX s (o max_s), pero se corta en cuanto la pantalla
    lleva SETTLE_QUIET s sin cambiar (con DXGI). Sin DXGI, espera fija."""
    limit = SETTLE_MAX if max_s is None else min(SETTLE_MAX, max_s)
    dup = _DUP["obj"]
    if dup is None or SETTLE_QUIET <= 0:
        time.sleep(limit)
        return
    t0 = time.perf_counter()
    time.sleep(0.04)  # el evento tarda un instante en llegar a la app y pintarse
    try:
        dup.wait_quiet(int(SETTLE_QUIET * 1000), max(1.0, (limit - (time.perf_counter() - t0)) * 1000))
    except Exception:
        time.sleep(max(0.0, limit - (time.perf_counter() - t0)))


def _grab(src, out_w, out_h):
    """BGRA top-down de la region src=(x, y, w, h) (pixeles fisicos del monitor) escalada a out_w x out_h."""
    bgra = _grab_dxgi(src, out_w, out_h)
    if bgra is not None:
        return bgra
    x, y, w, h = src
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, out_w, out_h)
    old = gdi32.SelectObject(mdc, bmp)
    gdi32.SetStretchBltMode(mdc, 4)  # HALFTONE
    gdi32.SetBrushOrgEx(mdc, 0, 0, None)
    gdi32.StretchBlt(mdc, 0, 0, out_w, out_h, sdc, SX + x, SY + y, w, h, 0x00CC0020 | 0x40000000)
    gdi32.SelectObject(mdc, old)  # GetDIBits exige el bitmap fuera del DC
    bi = overlay.BITMAPINFOHEADER(ctypes.sizeof(overlay.BITMAPINFOHEADER), out_w, -out_h, 1, 32, 0)
    buf = (ctypes.c_ubyte * (out_w * out_h * 4))()
    gdi32.GetDIBits(mdc, bmp, 0, out_h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, sdc)
    return bytes(buf)


GRID = os.environ.get("CU_GRID", "0") == "1"
_LABELS = {}


def _label(text):
    if text not in _LABELS:
        _LABELS[text] = overlay._text_mask(text, 11, 700)
    return _LABELS[text]


def _draw_grid(buf, W, H, x0, y0, k, step):
    """Cuadricula sobre buf (BGRA, W x H). Un pixel p de la imagen es la coordenada de captura
    x0 + p/k; las etiquetas muestran coordenadas de CAPTURA, usables tal cual en click/drag."""
    import math

    def blend(i, b, g, r, a):
        j = i * 4
        buf[j] = int(buf[j] * (1 - a) + b * a)
        buf[j + 1] = int(buf[j + 1] * (1 - a) + g * a)
        buf[j + 2] = int(buf[j + 2] * (1 - a) + r * a)

    def put_label(text, px, py):
        lw, lh, mask = _label(text)
        px = min(max(px, 0), W - lw - 2)
        py = min(max(py, 0), H - lh - 2)
        for yy in range(lh + 2):
            for xx in range(lw + 2):
                blend((py + yy) * W + px + xx, 20, 20, 20, 0.78)
        for yy in range(lh):
            for xx in range(lw):
                a = mask[yy * lw + xx]
                if a:
                    blend((py + 1 + yy) * W + px + 1 + xx, 80, 255, 255, a)  # amarillo

    col = (255, 0, 255)  # magenta, se distingue de casi cualquier interfaz
    xs = range(math.ceil(x0 / step) * step, int(x0 + W / k) + 1, step)
    ys = range(math.ceil(y0 / step) * step, int(y0 + H / k) + 1, step)
    for sx in xs:
        p = round((sx - x0) * k)
        if 0 <= p < W:
            for y in range(H):
                blend(y * W + p, *col, 0.35)
    for sy in ys:
        p = round((sy - y0) * k)
        if 0 <= p < H:
            row = p * W
            for x in range(W):
                blend(row + x, *col, 0.35)
    for sx in xs:
        p = round((sx - x0) * k)
        if 0 <= p < W:
            put_label(str(sx), p + 2, 1)
            put_label(str(sx), p + 2, H - 16)
    for sy in ys:
        p = round((sy - y0) * k)
        if 0 < p < H:
            put_label(str(sy), 1, p + 1)
            put_label(str(sy), W - 30, p + 1)


def screenshot(grid=False):
    buf = _grab((0, 0, SW, SH), SHOT_W, SHOT_H)
    if grid:
        buf = bytearray(buf)
        _draw_grid(buf, SHOT_W, SHOT_H, 0, 0, 1.0, 100)
    return _png(SHOT_W, SHOT_H, bytes(buf))


def zoom(x, y, w, h):
    """Amplia la region (x, y, w, h) en coordenadas de captura, con cuadricula fina etiquetada en
    coordenadas de captura. Devuelve (png, ancho, alto, paso)."""
    x, y = max(0, int(x)), max(0, int(y))
    w, h = max(8, min(int(w), SHOT_W - x)), max(8, min(int(h), SHOT_H - y))
    k = min(1280 / w, 720 / h, 8.0)
    out_w, out_h = max(1, round(w * k)), max(1, round(h * k))
    src = (round(x / SCALE), round(y / SCALE), max(1, round(w / SCALE)), max(1, round(h / SCALE)))
    src = (src[0], src[1], min(src[2], SW - src[0]), min(src[3], SH - src[1]))
    buf = bytearray(_grab(src, out_w, out_h))
    step = next((s for s in (5, 10, 20, 25, 50, 100) if w / s <= 14), 100)
    _draw_grid(buf, out_w, out_h, x, y, k, step)
    return _png(out_w, out_h, bytes(buf)), out_w, out_h, step


def _shot_blocks(header, grid=None):
    grid = GRID if grid is None else grid
    data = base64.b64encode(screenshot(grid)).decode()
    extra = " · cuadricula magenta cada 100 px (etiquetas = coordenadas)" if grid else ""
    return [{"type": "text", "text": f"{header}\nCaptura {SHOT_W}x{SHOT_H}{extra} · {_describe_active()}"},
            {"type": "image", "data": data, "mimeType": "image/png"}]


# --------------------------------------------------------------------- MCP
INSTRUCTIONS = """Controlas la PC Windows del usuario como lo haria una persona, con raton y teclado.
Reglas:
1. Mira antes de actuar. Cada accion devuelve la "Ventana activa" (titulo, programa y su
   rectangulo) y, si esta activado, una captura. Si tu cliente guarda la captura como archivo,
   abrela solo cuando la necesites: ui_elements (texto, muy rapido) suele bastar.
   Si la ventana activa no es la que esperabas, NO sigas escribiendo ni haciendo clics a ciegas:
   corrige primero (focus_window o clic en la ventana).
2. Para saber que hay en pantalla en texto usa ui_elements (botones, campos, menus con sus
   coordenadas). Para pulsar un boton o menu prefiere click_element con su nombre en vez de
   adivinar coordenadas. Si tienes que hacer clic mirando la imagen, usa screenshot con
   grid=true, y zoom para cosas pequeñas: sus etiquetas son coordenadas exactas.
3. Para abrir un programa usa open_app (lo busca en Inicio como un usuario y lo trae al frente).
   Si falla, lee el error: te dice si no esta instalado y que apps parecidas hay.
4. Antes de escribir haz clic en el campo de texto; pasa `window` a type/key para que solo se
   ejecute si esa ventana esta activa.
5. Si una accion devuelve PAUSA es que el usuario toco el raton o el teclado: mira de nuevo y
   reevalua. Si devuelve DETENIDO, para del todo y explica hasta donde llegaste.
6. Comprueba el resultado de cada paso importante (con ui_elements o la captura) antes de
   declarar exito; nunca digas que algo funciono si no lo comprobaste.
7. Al terminar llama a hide_cursor.
8. Velocidad: observa UNA vez (ui_elements, o ocr si no da nombres) y encadena los pasos que ya conoces
   en UN solo `batch`; solo el ultimo paso devuelve captura. No hace falta leer los esquemas de las
   herramientas: aqui estan todas.

Referencia rapida (todas las coordenadas son del espacio de `screenshot`; opcionales entre corchetes):
  screenshot[grid] · zoom(x,y,w,h) · ui_elements[window] · ocr[window|"pantalla"] · list_windows
  click(x,y[,button]) · double_click(x,y) · right_click(x,y) · move(x,y) · drag(x1,y1,x2,y2)
  scroll(x,y[,dx,dy]) · type(text[,window]) · key(keys[,window]) ej. "ctrl+s", "enter"
  click_element(name[,window,type,nth,double]) · click_text(text[,window,nth,dx,dy,double])  (por nombre / texto visible)
  fill(label,text[,where=right|below,clear,submit,window])  (escribe en el campo junto a una etiqueta visible)
  open_app(name) · focus_window(title) · wait(seconds) · wait_text(text[,gone,timeout,window]) · cursor_position · hide_cursor
  batch(steps=[{"tool":"fill","label":"Nombre:","text":"Ana"}, {"tool":"click_text","text":"Enviar"}])
Ejemplo de tarea en 2 llamadas: ocr/ui_elements para ver  ->  batch con fill / click_text / key."""


def _xy():
    return {"x": {"type": "integer", "description": "X en coordenadas de la captura"},
            "y": {"type": "integer", "description": "Y en coordenadas de la captura"}}


def _schema(props, req):
    return {"type": "object", "properties": props, "required": req}


ACTIONS = {"click", "double_click", "right_click", "move", "drag", "scroll", "type", "key", "open_app",
           "focus_window", "click_element", "click_text", "fill"}
_WINDOW = {"window":{"type": "string", "description": "Opcional: solo ejecutar si el titulo o el "
                                                       "programa de la ventana activa contiene este texto"}}
_AFTER = " Devuelve la ventana activa y una captura nueva: compruebala."

TOOLS = {
    "screenshot": ("Captura la pantalla (PNG) e indica la ventana activa. Las coordenadas de las demas "
                   "herramientas usan el tamaño de esta imagen. Con grid=true dibuja una cuadricula magenta "
                   "cada 100 px con las coordenadas escritas: usala para calcular clics con precision.",
                   _schema({"grid": {"type": "boolean"}}, [])),
    "zoom": ("Amplia una zona (x, y, ancho, alto en coordenadas de captura) con una cuadricula fina cuyas "
             "etiquetas son coordenadas de CAPTURA: puedes usarlas directamente en click/drag. Ideal para "
             "atinar a cosas pequeñas (tiradores, iconos, texto chico).",
             _schema({"x": {"type": "integer"}, "y": {"type": "integer"},
                      "w": {"type": "integer"}, "h": {"type": "integer"}}, ["x", "y", "w", "h"])),
    "click": ("Clic en (x,y)." + _AFTER,
              _schema({**_xy(), "button": {"type": "string", "enum": list(BTN)}}, ["x", "y"])),
    "double_click": ("Doble clic izquierdo en (x,y)." + _AFTER, _schema(_xy(), ["x", "y"])),
    "right_click": ("Clic derecho en (x,y)." + _AFTER, _schema(_xy(), ["x", "y"])),
    "move": ("Mueve el cursor a (x,y) y lo deja ahi (hover).", _schema(_xy(), ["x", "y"])),
    "drag": ("Arrastra con el boton izquierdo de (x1,y1) a (x2,y2)." + _AFTER,
             _schema({k: {"type": "integer"} for k in ("x1", "y1", "x2", "y2")}, ["x1", "y1", "x2", "y2"])),
    "scroll": ("Rueda en (x,y). dy>0 baja, dy<0 sube, dx>0 derecha (en clics de rueda)." + _AFTER,
               _schema({**_xy(), "dx": {"type": "integer"}, "dy": {"type": "integer"}}, ["x", "y"])),
    "type": ("Escribe texto (unicode) en la ventana activa. Haz clic antes en el campo." + _AFTER,
             _schema({"text": {"type": "string"}, **_WINDOW}, ["text"])),
    "key": ("Pulsa una tecla o combinacion, p.ej. 'enter', 'ctrl+c', 'alt+f4', 'win'." + _AFTER,
            _schema({"keys": {"type": "string"}, **_WINDOW}, ["keys"])),
    "open_app": ("Abre un programa como un usuario: tecla Windows, escribe el nombre en la busqueda de "
                 "Inicio y Enter. Espera a que aparezca su ventana." + _AFTER,
                 _schema({"name": {"type": "string", "description": "p.ej. 'Paint', 'Bloc de notas'"}},
                         ["name"])),
    "ui_elements": ("Lista en TEXTO los elementos de una ventana (botones, campos, menus, textos) con las "
                    "coordenadas de su centro. Por defecto la ventana activa; window='barra de tareas' para los "
                    "iconos de la barra. Usalo para saber que hay en pantalla sin mirar la imagen.",
                    _schema({"window": {"type": "string", "description": "Opcional: titulo/programa o "
                                                                       "'barra de tareas'"}}, [])),
    "click_element": ("Hace clic en el elemento cuyo nombre es `name` (como lo lista ui_elements, p.ej. '7', "
                      "'Guardar', 'Archivo'). Con window='barra de tareas' abre/activa apps de la barra (p.ej. "
                      "name='Firefox'). Mas fiable que adivinar coordenadas." + _AFTER,
                      _schema({"name": {"type": "string"},
                               "window": {"type": "string", "description": "Opcional: titulo/programa de la "
                                                                           "ventana o 'barra de tareas'"},
                               "type": {"type": "string", "description": "Opcional: Button, Edit, MenuItem..."},
                               "nth": {"type": "integer", "description": "Opcional: el n-esimo si hay varios"},
                               "double": {"type": "boolean"}}, ["name"])),
    "batch": ("Ejecuta VARIAS herramientas seguidas en una sola llamada (mucho mas rapido que una por una): "
              "p.ej. clic en un campo, type, key enter. Cada paso es {\"tool\": \"click\", \"x\": 10, \"y\": 20}. "
              "Solo el ultimo paso devuelve captura. Se detiene en el primer error. Usalo cuando ya sabes "
              "las coordenadas de los pasos; no mezcles pasos que dependan de ver el resultado del anterior.",
              _schema({"steps": {"type": "array", "items": {"type": "object", "properties": {
                  "tool": {"type": "string"}}, "required": ["tool"], "additionalProperties": True}}}, ["steps"])),
    "fill": ("Escribe `text` en el campo que acompaña a la etiqueta visible `label` (OCR): hace clic a su "
             "DERECHA (where='below': debajo) y teclea. clear=true selecciona todo antes (ctrl+a); submit=true "
             "pulsa Enter al final. Una sola llamada en vez de click + type." + _AFTER,
             _schema({"label": {"type": "string", "description": "Texto de la etiqueta, p.ej. 'Nombre:'"},
                      "text": {"type": "string"},
                      "where": {"type": "string", "enum": ["right", "below"]},
                      "clear": {"type": "boolean"}, "submit": {"type": "boolean"},
                      "window": {"type": "string", "description": "Opcional: titulo/programa de la ventana"},
                      "nth": {"type": "integer"}}, ["label", "text"])),
    "wait_text": ("Espera (OCR) a que el texto `text` aparezca en la ventana, o con gone=true a que desaparezca. "
                  "Devuelve en cuanto ocurre: mejor que wait + captura para esperar cargas, diálogos o "
                  "confirmaciones. timeout en segundos (por defecto 10, max 60).",
                  _schema({"text": {"type": "string"}, "gone": {"type": "boolean"}, "timeout": {"type": "number"},
                           "window": {"type": "string", "description": "Opcional: titulo/programa de la ventana"}},
                          ["text"])),
    "ocr": ("Lee en TEXTO lo que se ve en una ventana (OCR de Windows) con las coordenadas de cada linea. "
            "Sirve en apps cuyos controles UI Automation no nombra (Tk, Qt, juegos, canvas, imagenes). "
            "window='pantalla' lee toda la pantalla.",
            _schema({"window": {"type": "string", "description": "Opcional: titulo/programa, 'pantalla' o "
                                                               "'barra de tareas'"}}, [])),
    "click_text": ("Hace clic en el texto visible `text` (OCR): como click_element pero para cualquier app, "
                   "aunque sus controles no tengan nombre accesible." + _AFTER,
                   _schema({"text": {"type": "string"},
                            "window": {"type": "string", "description": "Opcional: titulo/programa de la ventana"},
                            "nth": {"type": "integer", "description": "Opcional: la n-esima coincidencia"},
                            "dx": {"type": "integer", "description": "Opcional: desplazamiento X desde el centro del "
                                                                   "texto (p.ej. para el campo junto a una etiqueta)"},
                            "dy": {"type": "integer"}, "double": {"type": "boolean"}}, ["text"])),
    "list_windows": ("Lista las ventanas abiertas (titulo, programa, si estan minimizadas) y la activa.",
                     _schema({}, [])),
    "focus_window": ("Trae al frente (y restaura si esta minimizada) la primera ventana cuyo titulo o "
                     "programa contenga `title`." + _AFTER, _schema({"title": {"type": "string"}}, ["title"])),
    "cursor_position": ("Posicion del cursor del agente y del raton del usuario (coordenadas de la captura).",
                        _schema({}, [])),
    "wait": ("Espera N segundos (max 30)." + _AFTER, _schema({"seconds": {"type": "number"}}, ["seconds"])),
    "hide_cursor": ("Oculta el cursor y el marco del agente. Llamalo al terminar la tarea.", _schema({}, [])),
}


def _batch(steps):
    """Ejecuta varias herramientas seguidas en una sola llamada; solo el ultimo paso devuelve captura.
    Se detiene en el primer error o PAUSA/DETENIDO e informa hasta donde llego."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps debe ser una lista no vacia de {tool, ...argumentos}")
    log = []
    for i, st in enumerate(steps, 1):
        st = dict(st)
        tool = st.pop("tool", None)
        if tool not in TOOLS or tool == "batch":
            raise ValueError(f"paso {i}: herramienta invalida {tool!r}")
        last = i == len(steps)
        try:
            blocks = call(tool, st, shot=last)
        except Interrupted as e:
            raise Interrupted("\n".join(log + [f"paso {i} ({tool}): {e}"]))
        except Exception as e:
            log.append(f"paso {i} ({tool}): ERROR {e}")
            return _shot_blocks(f"batch interrumpido en el paso {i} de {len(steps)}:\n" + "\n".join(log))
        text = blocks[0]["text"]
        full = tool in ("ui_elements", "list_windows", "cursor_position")
        log.append(f"{i}. {tool}: " + (text if full else text.splitlines()[0]))
        if last:
            blocks[0]["text"] = f"ok: batch de {len(steps)} pasos\n" + "\n".join(log[:-1] + [""]) + text
            return blocks
    return [{"type": "text", "text": "\n".join(log)}]


def call(name, a, shot=True):
    """Devuelve lista de bloques de contenido MCP. shot=False: acciones solo en texto (pasos de un batch)."""
    if name not in TOOLS:
        raise KeyError(f"herramienta desconocida: {name}")
    missing = [k for k in TOOLS[name][1]["required"] if k not in a]
    if missing:
        raise ValueError(f"faltan argumentos obligatorios: {', '.join(missing)} "
                         f"(esquema: {json.dumps(TOOLS[name][1]['properties'], ensure_ascii=False)})")
    if name == "batch":
        return _batch(a["steps"])
    if name == "screenshot":
        return _shot_blocks("ok", a.get("grid"))
    if name == "zoom":
        png, zw, zh, step = zoom(a["x"], a["y"], a["w"], a["h"])
        text = (f"Zoom de la zona x={a['x']}..{a['x'] + a['w']} y={a['y']}..{a['y'] + a['h']} ampliada a "
                f"{zw}x{zh}. Cuadricula cada {step}: las etiquetas son coordenadas de captura, usalas tal cual "
                f"en click/drag. {_describe_active()}")
        return [{"type": "text", "text": text},
                {"type": "image", "data": base64.b64encode(png).decode(), "mimeType": "image/png"}]
    if name == "list_windows":
        rows = []
        for hwnd, t, e, m in _app_windows():
            rect = None if m else _window_rect_shot(hwnd)
            where = " [minimizada]" if m else (" en x={} y={} ancho={} alto={}".format(*rect) if rect else "")
            rows.append(f"- «{t}» ({e}){where}")
        return [{"type": "text", "text": _describe_active() + "\nVentanas abiertas:\n" + "\n".join(rows)}]
    if name == "wait_text":
        t0 = time.time()
        limit = min(max(float(a.get("timeout") or 10), 0.5), 60)
        gone = bool(a.get("gone"))
        while True:
            _guard()
            try:
                found = _find_text(a["text"], 1, a.get("window"))
            except ValueError:
                found = None
            if (found is None) == gone:
                where = f" en ({found[1]},{found[2]})" if found else ""
                return [{"type": "text", "text": f"ok: «{a['text']}» {'ya no esta' if gone else 'visible'}{where} "
                                                 f"tras {time.time() - t0:.1f} s · " + _describe_active()}]
            if time.time() - t0 >= limit:
                raise ValueError(f"tras {limit:.0f} s «{a['text']}» {'sigue visible' if gone else 'no aparecio'}. "
                                 + _describe_active())
            time.sleep(0.15)
    if name == "ocr":
        hwnd = 0 if a.get("window") == "pantalla" else _resolve_window(a.get("window"))
        return [{"type": "text", "text": _describe_active() + "\nTexto visible por OCR (centro en coordenadas de "
                 "captura):\n" + _format_ocr(ocr_lines(hwnd))}]
    if name == "ui_elements":
        where = f"Elementos de «{a['window']}»" if a.get("window") else "Elementos"
        hwnd = _resolve_window(a.get("window"))
        els = ui_elements(hwnd)
        text = _describe_active() + f"\n{where} (centro en coordenadas de captura):\n" + _format_elements(els)
        if sum(1 for e in els if e[0]) < 3:  # app con controles dibujados a mano: UIA no da nombres
            text += "\nUIA da pocos nombres; texto visible por OCR:\n" + _format_ocr(ocr_lines(hwnd))
        return [{"type": "text", "text": text}]
    if name == "cursor_position":
        agent = OV.position() if OV else None
        return [{"type": "text", "text": json.dumps({"agent": to_shot(*agent) if agent else None,
                                                     "user": to_shot(*_real_pos())})}]
    if name == "hide_cursor":
        if OV:
            OV.hide()
        return [{"type": "text", "text": "ok"}]
    if name == "wait":
        time.sleep(min(max(float(a["seconds"]), 0), 30))
        _guard()
        return _shot_blocks("ok") if AUTO_SHOT else [{"type": "text", "text": "ok · " + _describe_active()}]

    # acciones: comprobar que el usuario no intervino ni detuvo, mostrar el marco y actuar
    _guard()
    if OV:
        OV.activate()
    if name in ("type", "key"):
        _require_window(a.get("window"))
        _point_at_focus()
        _guard()
    header = "ok"
    if name == "click":
        header += click(a["x"], a["y"], a.get("button", "left"))
    elif name == "double_click":
        header += click(a["x"], a["y"], count=2)
    elif name == "right_click":
        header += click(a["x"], a["y"], "right")
    elif name == "move":
        move(a["x"], a["y"])
    elif name == "drag":
        drag(a["x1"], a["y1"], a["x2"], a["y2"])
    elif name == "scroll":
        scroll(a["x"], a["y"], a.get("dx", 0), a.get("dy", 0))
    elif name == "type":
        type_text(a["text"])
    elif name == "key":
        press(a["keys"])
    if name == "click_element":
        try:
            el = _find_element(a["name"], a.get("type"), int(a.get("nth") or 1), a.get("window"))
            note = click(el[2], el[3], count=2 if a.get("double") else 1)
            header = f"ok: clic en {el[1]} «{el[0]}» en ({el[2]},{el[3]}){note}"
        except ValueError as e:  # UIA no lo ve: probar con el texto visible
            try:
                label, cx, cy, _hw = _find_text(a["name"], int(a.get("nth") or 1), a.get("window"))
            except ValueError:
                raise e
            header = (f"ok: clic en el texto «{label}» en ({cx},{cy}) (por OCR; UIA no lo exponia)"
                      + click(cx, cy, count=2 if a.get("double") else 1))
    elif name == "click_text":
        label, cx, cy, _hw = _find_text(a["text"], int(a.get("nth") or 1), a.get("window"))
        cx, cy = cx + int(a.get("dx") or 0), cy + int(a.get("dy") or 0)
        header = f"ok: clic en el texto «{label}» (+{a.get('dx') or 0},{a.get('dy') or 0}) en ({cx},{cy})" \
                 + click(cx, cy, count=2 if a.get("double") else 1)
    elif name == "fill":
        label, cx, cy, hw = _find_text(a["label"], int(a.get("nth") or 1), a.get("window"))
        tx, ty = (cx, cy + 30) if a.get("where") == "below" else (cx + hw + 45, cy)
        header = f"ok: campo junto a «{label}» en ({tx},{ty})" + click(tx, ty)
        if a.get("clear"):
            press("ctrl+a")
        type_text(a["text"])
        if a.get("submit"):
            press("enter")
        header += f" · escrito {len(a['text'])} caracteres" + (" + Enter" if a.get("submit") else "")
    elif name == "open_app":
        header = "ok: " + open_app(a["name"])
    elif name == "focus_window":
        focus_window(a["title"])
    # en modo texto, arrastrar sigue devolviendo captura: es una accion visual por naturaleza
    if not shot:
        _settle(0.2)
        return [{"type": "text", "text": f"{header} · " + _describe_active()}]
    if name == "move" or (not AUTO_SHOT and name != "drag"):
        return [{"type": "text", "text": f"{header} · " + _describe_active()}]
    _settle()  # que la interfaz reaccione antes de capturar
    return _shot_blocks(header)


def _prewarm():
    """Arranca en segundo plano los PowerShell de UIA y OCR: asi la primera consulta no paga ~5 s."""
    if os.environ.get("CU_PREWARM", "1") != "1":
        return
    import threading

    def go(worker):
        try:
            worker._start()
        except Exception as e:  # sin prewarm sigue funcionando (arranca bajo demanda)
            print(f"computer-use: prewarm {worker.label} fallo: {e}", file=sys.stderr)

    for w in (_UIA, _OCR):
        threading.Thread(target=go, args=(w,), daemon=True).start()


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notificacion
        return None
    if method == "initialize":
        _prewarm()
        res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-03-26"),
               "capabilities": {"tools": {}}, "serverInfo": {"name": "ghosthand", "version": "0.4.0"},
               "instructions": INSTRUCTIONS}
    elif method == "tools/list":
        res = {"tools": [{"name": n, "description": d, "inputSchema": s} for n, (d, s) in TOOLS.items()]}
    elif method == "tools/call":
        p = msg.get("params", {})
        try:
            content = call(p.get("name"), p.get("arguments") or {})
            if OV:
                if p.get("name") in ACTIONS:  # la ventana en la que trabaja el agente
                    OV.agent_hwnd = user32.GetForegroundWindow()
                notice = OV.take_notice()
                if notice and content and content[0]["type"] == "text":
                    content[0]["text"] += (f"\nAviso: {notice} (no te detuvo). Si la ventana activa ya no es la "
                                           "tuya, vuelve con focus_window antes de escribir.")
            res = {"content": content}
        except Interrupted as e:
            res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except Exception as e:  # error de herramienta, no de protocolo
            text = f"error: {e}"
            try:
                text += "\n" + _describe_active()
            except Exception:
                pass
            res = {"content": [{"type": "text", "text": text}], "isError": True}
    elif method == "ping":
        res = {}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"metodo no soportado: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


DAEMON_FILE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "computer-use", "daemon.json")


def serve_http(port=0, idle_exit=float(os.environ.get("CU_DAEMON_IDLE_EXIT", "1800"))):
    """Modo daemon para agentes sin MCP (lo usa cu.py). Solo 127.0.0.1 y con token:
    una pagina web no puede mandar la cabecera Authorization sin preflight CORS."""
    import http.server
    import secrets

    token = secrets.token_urlsafe(24)
    state = {"last": time.time(), "stop": False}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _reply(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            ok = (self.headers.get("Authorization") == f"Bearer {token}" and not self.headers.get("Origin"))
            if not ok:
                self._reply(403, {"error": "forbidden"})
            return ok

        def do_GET(self):
            if not self._authorized():
                return
            if self.path == "/health":
                self._reply(200, {"ok": True, "pid": os.getpid(), "screen": [SHOT_W, SHOT_H]})
            elif self.path == "/tools":
                self._reply(200, handle({"id": 0, "method": "tools/list"})["result"])
            elif self.path == "/instructions":
                self._reply(200, {"instructions": INSTRUCTIONS})
            else:
                self._reply(404, {"error": "not found"})

        def do_POST(self):
            if not self._authorized():
                return
            state["last"] = time.time()
            if self.path == "/shutdown":
                state["stop"] = True
                self._reply(200, {"ok": True})
                return
            if self.path != "/call":
                self._reply(404, {"error": "not found"})
                return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except ValueError:
                self._reply(400, {"error": "json invalido"})
                return
            msg = {"id": 0, "method": "tools/call", "params": {"name": req.get("name"),
                                                               "arguments": req.get("arguments")}}
            self._reply(200, handle(msg)["result"])

    srv = http.server.HTTPServer(("127.0.0.1", port), Handler)
    srv.timeout = 1.0
    os.makedirs(os.path.dirname(DAEMON_FILE), exist_ok=True)
    with open(DAEMON_FILE, "w") as f:
        json.dump({"port": srv.server_port, "token": token, "pid": os.getpid()}, f)
    try:
        while not state["stop"] and (idle_exit <= 0 or time.time() - state["last"] < idle_exit):
            srv.handle_request()
    finally:
        srv.server_close()
        try:
            with open(DAEMON_FILE) as f:
                mine = json.load(f).get("pid") == os.getpid()
            if mine:  # en Windows no se puede borrar un archivo abierto
                os.remove(DAEMON_FILE)
        except (OSError, ValueError):
            pass


def main():
    if "--http" in sys.argv:
        i = sys.argv.index("--http")
        serve_http(int(sys.argv[i + 1]) if len(sys.argv) > i + 1 else 0)
        return
    out = sys.stdout.buffer
    for line in sys.stdin.buffer:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle(json.loads(line))
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}
        if resp is not None:
            out.write(json.dumps(resp).encode() + b"\n")
            out.flush()


if __name__ == "__main__":
    main()
