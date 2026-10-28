"""Interfaz visible del agente (estilo Codex).

- Cursor virtual: flecha con etiqueta que vuela hasta cada objetivo y hace una onda al clic.
- Marco de sesion: brillo pulsante del color del agente en los 4 bordes de la pantalla y un
  aviso arriba ("<agente> esta usando tu PC · Esc para detener").
- Vigilancia del usuario: mientras la sesion esta activa, hooks de bajo nivel detectan clics y
  teclas FISICAS (las inyectadas por el agente se ignoran). Esc detiene al agente; cualquier
  otra intervencion lo pausa hasta que vuelva a mirar la pantalla.

Todas las ventanas son en capa, siempre encima, transparentes al raton y excluidas de las
capturas. Todo vive en un hilo propio con su bucle de mensajes; los demas hilos mandan ordenes
por una cola. Coordenadas en pixeles fisicos (el proceso es DPI-aware).
"""
import ctypes
import math
import os
import queue
import threading
import time
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")
try:
    ctypes.WinDLL("winmm").timeBeginPeriod(1)  # temporizador de 1 ms -> animacion fluida
except OSError:
    pass

NAME = os.environ.get("CU_AGENT_NAME", "Claude")
ACCENT = tuple(int(os.environ.get("CU_ACCENT", "D97757")[i:i + 2], 16) / 255 for i in (0, 2, 4))
IDLE_HIDE = float(os.environ.get("CU_IDLE_HIDE", "45"))  # s sin actividad -> se desvanece
STOP_HOLD = float(os.environ.get("CU_STOP_HOLD", "120"))  # s que dura el "detenido" tras Esc
WATCH_USER = os.environ.get("CU_WATCH_USER", "1") == "1"
IN_CAPTURE = os.environ.get("CU_OVERLAY_IN_CAPTURE") == "1"  # solo para depurar


# ------------------------------------------------------------------ win32
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", ctypes.c_void_p),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE),
                ("hIcon", wt.HICON), ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(user32.GetDC, wt.HDC, wt.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, wt.HWND, wt.HDC)
_sig(user32.GetCursorPos, wt.BOOL, ctypes.POINTER(POINT))
_sig(user32.RegisterClassExW, wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
_sig(user32.CreateWindowExW, wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
_sig(user32.UpdateLayeredWindow, wt.BOOL, wt.HWND, wt.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE),
     wt.HDC, ctypes.POINTER(POINT), wt.DWORD, ctypes.POINTER(BLENDFUNCTION), wt.DWORD)
_sig(user32.SetWindowPos, wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, wt.UINT)
_sig(user32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
_sig(user32.WindowFromPoint, wt.HWND, POINT)
_sig(user32.GetAncestor, wt.HWND, wt.HWND, wt.UINT)
_sig(user32.GetForegroundWindow, wt.HWND)
_sig(user32.GetClassNameW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
_sig(user32.SetWindowDisplayAffinity, wt.BOOL, wt.HWND, wt.DWORD)
_sig(user32.PeekMessageW, wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT)
_sig(user32.TranslateMessage, wt.BOOL, ctypes.POINTER(wt.MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(wt.MSG))
_sig(user32.MsgWaitForMultipleObjects, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.BOOL, wt.DWORD, wt.DWORD)
_sig(user32.SetWindowsHookExW, ctypes.c_void_p, ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
_sig(user32.CallNextHookEx, LRESULT, ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM)
_sig(user32.UnhookWindowsHookEx, wt.BOOL, ctypes.c_void_p)
_sig(kernel32.GetModuleHandleW, wt.HMODULE, wt.LPCWSTR)
_sig(gdi32.CreateCompatibleDC, wt.HDC, wt.HDC)
_sig(gdi32.CreateCompatibleBitmap, wt.HBITMAP, wt.HDC, ctypes.c_int, ctypes.c_int)
_sig(gdi32.CreateDIBSection, wt.HBITMAP, wt.HDC, ctypes.c_void_p, wt.UINT,
     ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD)
_sig(gdi32.SelectObject, wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
_sig(gdi32.DeleteObject, wt.BOOL, wt.HGDIOBJ)
_sig(gdi32.DeleteDC, wt.BOOL, wt.HDC)
_sig(gdi32.CreateFontW, wt.HFONT, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.LPCWSTR)
_sig(gdi32.GetTextExtentPoint32W, wt.BOOL, wt.HDC, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(SIZE))
_sig(gdi32.TextOutW, wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, wt.LPCWSTR, ctypes.c_int)
_sig(gdi32.PatBlt, wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.DWORD)
_sig(gdi32.SetBkMode, ctypes.c_int, wt.HDC, ctypes.c_int)
_sig(gdi32.SetTextColor, wt.COLORREF, wt.HDC, wt.COLORREF)
_sig(gdi32.GetDIBits, ctypes.c_int, wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
     ctypes.c_void_p, wt.UINT)

HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
WS_POPUP = 0x80000000
WS_EX = 0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000  # LAYERED|TRANSPARENT|TOPMOST|TOOLWINDOW|NOACTIVATE
WDA_EXCLUDEFROMCAPTURE = 0x11
QS_ALLINPUT = 0x04FF
WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
LLKHF_INJECTED, LLMHF_INJECTED = 0x10, 0x1
KEY_DOWN_MSGS = {0x100, 0x104}  # WM_KEYDOWN, WM_SYSKEYDOWN
MOUSE_MSGS = {0x201: "hizo clic", 0x204: "hizo clic derecho", 0x207: "hizo clic central",
              0x20A: "uso la rueda del raton", 0x20E: "uso la rueda del raton", 0x20B: "hizo clic"}
VK_ESCAPE = 0x1B


# ---------------------------------------------------------------- dibujo
def _clamp(v):
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = _clamp(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _poly_sd(px, py, pts):
    """Distancia con signo al poligono (negativa dentro)."""
    inside, d = False, 1e9
    for i in range(len(pts)):
        ax, ay = pts[i]
        bx, by = pts[i - 1]
        if (ay > py) != (by > py) and px < (bx - ax) * (py - ay) / (by - ay) + ax:
            inside = not inside
        d = min(d, _seg_dist(px, py, ax, ay, bx, by))
    return -d if inside else d


def _rrect_sd(px, py, x0, y0, w, h, r):
    cx, cy = x0 + w / 2, y0 + h / 2
    qx, qy = abs(px - cx) - w / 2 + r, abs(py - cy) - h / 2 + r
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def _over(buf, i, r, g, b, a):
    """Compone un color recto (r,g,b,a) sobre buf (premultiplicado) en el pixel i."""
    if a <= 0:
        return
    k, j = 1 - a, i * 4
    buf[j] = r * a + buf[j] * k
    buf[j + 1] = g * a + buf[j + 1] * k
    buf[j + 2] = b * a + buf[j + 2] * k
    buf[j + 3] = a + buf[j + 3] * k


def _to_bgra(px):
    """Lista RGBA premultiplicada (floats 0..1) -> bytes BGRA para UpdateLayeredWindow."""
    q = lambda v: min(255, int(v * 255 + 0.5))  # noqa: E731
    out = bytearray(len(px))
    out[0::4] = bytes(q(v) for v in px[2::4])
    out[1::4] = bytes(q(v) for v in px[1::4])
    out[2::4] = bytes(q(v) for v in px[0::4])
    out[3::4] = bytes(q(v) for v in px[3::4])
    return bytes(out)


def _text_mask(text, px, weight=600):
    sdc = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(sdc)
    font = gdi32.CreateFontW(-px, 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 4, 0, "Segoe UI")
    old_font = gdi32.SelectObject(dc, font)
    sz = SIZE()
    gdi32.GetTextExtentPoint32W(dc, text, len(text), ctypes.byref(sz))
    w, h = sz.cx + 2, sz.cy + 2
    bmp = gdi32.CreateCompatibleBitmap(sdc, w, h)
    old_bmp = gdi32.SelectObject(dc, bmp)
    gdi32.PatBlt(dc, 0, 0, w, h, 0x42)  # BLACKNESS
    gdi32.SetBkMode(dc, 1)
    gdi32.SetTextColor(dc, 0xFFFFFF)
    gdi32.TextOutW(dc, 1, 1, text, len(text))
    gdi32.SelectObject(dc, old_bmp)
    bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0)
    raw = (ctypes.c_ubyte * (w * h * 4))()
    gdi32.GetDIBits(dc, bmp, 0, h, raw, ctypes.byref(bi), 0)
    gdi32.SelectObject(dc, old_font)
    gdi32.DeleteObject(font)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(dc)
    user32.ReleaseDC(None, sdc)
    return w, h, [max(raw[i * 4], raw[i * 4 + 1], raw[i * 4 + 2]) / 255 for i in range(w * h)]


def _ease_in_out(t):
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def _ease_out(t):
    return 1 - (1 - t) ** 3


def _dpi_scale():
    try:
        return user32.GetDpiForSystem() / 96
    except AttributeError:
        return 1.0


SPEED = max(0.25, float(os.environ.get("CU_SPEED", "1")))  # >1 = cursor mas rapido
RIPPLE_FRAMES = 18
RIPPLE_DUR = 0.42


class CursorSprite:
    """Fotogramas BGRA premultiplicados: [estatico, onda_1..onda_N]."""

    def __init__(self, s):
        tx = ty = round(44 * s)
        self.tip = (tx, ty)
        k = 1.3 * s
        arrow = [(0, 0), (0, 18), (4.6, 13.8), (7.6, 20.6), (10.4, 19.4), (7.5, 12.7), (13.4, 12.7)]
        arrow = [(x * k, y * k) for x, y in arrow]

        text_w, text_h, mask = _text_mask(NAME, round(13 * s))
        ph = round(24 * s)
        pw = text_w + round(20 * s)
        px0, py0 = tx + round(18 * s), ty + round(26 * s)
        self.w = W = max(round(200 * s), px0 + pw + round(8 * s))
        self.h = H = py0 + ph + round(8 * s)
        ar, ag, ab = ACCENT
        static = [0.0] * (W * H * 4)

        # sombras (cursor + etiqueta)
        sh_dx, sh_dy, blur = 1.2 * s, 2.4 * s, 4.0 * s
        for y in range(H):
            for x in range(W):
                u, v = x + 0.5 - tx, y + 0.5 - ty
                a = 0.0
                if -6 * s < u < 26 * s and -6 * s < v < 36 * s:
                    sd = _poly_sd(u - sh_dx, v - sh_dy, arrow) - 2 * s
                    a = 0.32 * _clamp(1 - (sd + 0.5) / blur)
                sdp = _rrect_sd(x + 0.5 - sh_dx * 0.5, y + 0.5 - sh_dy * 0.6, px0, py0, pw, ph, ph / 2)
                a = max(a, 0.28 * _clamp(1 - (sdp + 0.5) / blur))
                _over(static, y * W + x, 0, 0, 0, a)
        # cursor: borde blanco + relleno de acento
        ow = 2.0 * s
        for y in range(max(0, ty - round(5 * s)), min(H, ty + round(34 * s))):
            for x in range(max(0, tx - round(5 * s)), min(W, tx + round(24 * s))):
                sd = _poly_sd(x + 0.5 - tx, y + 0.5 - ty, arrow)
                i = y * W + x
                _over(static, i, 1, 1, 1, _clamp(0.5 - (sd - ow)))
                _over(static, i, ar, ag, ab, _clamp(0.5 - sd))
        # etiqueta: pastilla con borde blanco y texto
        for y in range(py0 - 2, py0 + ph + 2):
            for x in range(px0 - 2, px0 + pw + 2):
                sd = _rrect_sd(x + 0.5, y + 0.5, px0, py0, pw, ph, ph / 2)
                i = y * W + x
                _over(static, i, 1, 1, 1, _clamp(0.5 - (sd - 1.5 * s)))
                _over(static, i, ar, ag, ab, _clamp(0.5 - sd))
        ox, oy = px0 + (pw - text_w) // 2, py0 + (ph - text_h) // 2
        for y in range(text_h):
            for x in range(text_w):
                _over(static, (oy + y) * W + ox + x, 1, 1, 1, mask[y * text_w + x])

        self.frames = [_to_bgra(static)]
        # onda de clic: anillo + disco que se expanden por debajo del cursor
        rmax = 34 * s
        for f in range(1, RIPPLE_FRAMES + 1):
            t = f / RIPPLE_FRAMES
            r, fade = (5 + 29 * _ease_out(t)) * s, (1 - t) ** 1.4
            frame = list(static)
            b = int(rmax + 3)
            for y in range(max(0, ty - b), min(H, ty + b)):
                for x in range(max(0, tx - b), min(W, tx + b)):
                    d = math.hypot(x + 0.5 - tx, y + 0.5 - ty)
                    disc = 0.20 * fade * _clamp(r - d + 0.5)
                    ring = 0.9 * fade * _clamp(1.3 * s + 0.5 - abs(d - r))
                    a = ring + disc * (1 - ring)
                    if a <= 0:
                        continue
                    j = (y * W + x) * 4
                    k = 1 - frame[j + 3]  # la onda va por DEBAJO del cursor
                    frame[j] += ar * a * k
                    frame[j + 1] += ag * a * k
                    frame[j + 2] += ab * a * k
                    frame[j + 3] += a * k
            self.frames.append(_to_bgra(frame))


def _edge_glow(sw, sh, s):
    """Cuatro tiras de brillo (top, bottom, left, right) -> [(x, y, w, h, bgra)]."""
    T = max(8, round(26 * s))
    ar, ag, ab = ACCENT
    lut = []
    for d in range(T + 1):
        a = 0.95 if d < 2.5 * s else 0.6 * (1 - d / T) ** 2
        lut.append(bytes((round(ab * a * 255), round(ag * a * 255), round(ar * a * 255), round(a * 255))))
    top = b"".join(lut[min(y, x, sw - 1 - x, T)] for y in range(T) for x in range(sw))
    bottom = b"".join(lut[min(T - 1 - y, x, sw - 1 - x, T)] for y in range(T) for x in range(sw))
    mid = sh - 2 * T
    left = b"".join(lut[x] for _ in range(mid) for x in range(T))
    right = b"".join(lut[T - 1 - x] for _ in range(mid) for x in range(T))
    return [(0, 0, sw, T, top), (0, sh - T, sw, T, bottom), (0, T, T, mid, left), (sw - T, T, T, mid, right)]


def _banner(s):
    """Aviso superior: pastilla oscura con punto del color del agente."""
    text = f"{NAME} está usando tu PC   ·   Esc para detener"
    tw, th, mask = _text_mask(text, round(14 * s))
    ph = round(36 * s)
    dot_r = 4.5 * s
    pad = round(16 * s)
    pw = pad + round(2 * dot_r) + round(10 * s) + tw + pad
    m = round(8 * s)  # margen para la sombra
    W, H = pw + 2 * m, ph + 2 * m
    ar, ag, ab = ACCENT
    px = [0.0] * (W * H * 4)
    for y in range(H):
        for x in range(W):
            i = y * W + x
            sd_sh = _rrect_sd(x + 0.5, y + 0.5 - 2 * s, m, m, pw, ph, ph / 2)
            _over(px, i, 0, 0, 0, 0.30 * _clamp(1 - (sd_sh + 0.5) / (6 * s)))
            sd = _rrect_sd(x + 0.5, y + 0.5, m, m, pw, ph, ph / 2)
            _over(px, i, ar, ag, ab, _clamp(0.5 - sd))  # borde de acento
            _over(px, i, 0.10, 0.10, 0.11, 0.96 * _clamp(0.5 - (sd + 1.5 * s)))
            d = math.hypot(x + 0.5 - (m + pad + dot_r), y + 0.5 - (m + ph / 2))
            _over(px, i, ar, ag, ab, _clamp(dot_r - d + 0.5))
    ox = m + pad + round(2 * dot_r) + round(10 * s)
    oy = m + (ph - th) // 2
    for y in range(th):
        for x in range(tw):
            _over(px, (oy + y) * W + ox + x, 1, 1, 1, 0.95 * mask[y * tw + x])
    return W, H, _to_bgra(px)


# ---------------------------------------------------------------- ventanas
_CLASS = "AgentOverlayLayer"
_class_ready = False


class LayerWin:
    """Ventana en capa con un unico bitmap BGRA premultiplicado."""

    def __init__(self, sdc, w, h, pixels=None):
        global _class_ready
        hinst = kernel32.GetModuleHandleW(None)
        if not _class_ready:
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = ctypes.cast(user32.DefWindowProcW, ctypes.c_void_p).value
            wc.hInstance = hinst
            wc.lpszClassName = _CLASS
            user32.RegisterClassExW(ctypes.byref(wc))
            _class_ready = True
        self.sdc, self.w, self.h = sdc, w, h
        self.hwnd = user32.CreateWindowExW(WS_EX, _CLASS, "Agent overlay", WS_POPUP, 0, 0, w, h,
                                           None, None, hinst, None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW fallo")
        if not IN_CAPTURE:
            user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE)
        self.mdc = gdi32.CreateCompatibleDC(sdc)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0)
        self.bits = ctypes.c_void_p()
        self.dib = gdi32.CreateDIBSection(self.mdc, ctypes.byref(bi), 0, ctypes.byref(self.bits), None, 0)
        gdi32.SelectObject(self.mdc, self.dib)
        self.shown = False
        if pixels:
            self.load(pixels)

    def load(self, pixels):
        ctypes.memmove(self.bits, pixels, len(pixels))

    def present(self, x, y, alpha):
        a = int(255 * _clamp(alpha))
        if a <= 0:
            if self.shown:
                user32.ShowWindow(self.hwnd, 0)
                self.shown = False
            return
        blend = BLENDFUNCTION(0, 0, a, 1)  # AC_SRC_ALPHA
        user32.UpdateLayeredWindow(self.hwnd, self.sdc, ctypes.byref(POINT(round(x), round(y))),
                                   ctypes.byref(SIZE(self.w, self.h)), self.mdc, ctypes.byref(POINT(0, 0)),
                                   0, ctypes.byref(blend), 2)
        if not self.shown:
            user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            self.shown = True

    def raise_top(self):
        if self.shown:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


# ---------------------------------------------------------------- overlay
class Overlay:
    def __init__(self):
        self.q = queue.Queue()
        self.ready = threading.Event()
        self.pos = None  # (x, y) de la punta, pixeles fisicos
        self.error = None
        self.stop_until = 0.0
        self.interrupt = None
        self.notice = None
        self.agent_hwnd = None  # ventana en la que trabaja el agente (la fija server.py)
        threading.Thread(target=self._run, name="agent-overlay", daemon=True).start()
        self.ready.wait(30)

    # --- API para otros hilos -------------------------------------------
    def _ok(self):
        return self.ready.is_set() and not self.error

    def move_to(self, x, y, timeout=3.0, wait=True):
        """Vuela hasta (x, y). Con wait=True bloquea hasta llegar; con False solo lo encola."""
        if not self._ok():
            return
        ev = threading.Event()
        self.q.put(("move", x, y, ev))
        if wait:
            ev.wait(timeout)

    def jump(self, x, y):
        self.q.put(("jump", x, y))

    def pulse(self):
        self.q.put(("pulse",))

    def activate(self):
        """Muestra el marco de sesion y el puntero (y empieza a vigilar al usuario)."""
        self.q.put(("activate",))

    def hide(self):
        self.q.put(("hide",))

    def position(self):
        return self.pos

    def stopped(self):
        return time.time() < self.stop_until

    def take_interrupt(self):
        """'stop' si el usuario pulso Esc, el motivo si intervino desde la ultima consulta, o None."""
        if self.stopped():
            return "stop"
        k, self.interrupt = self.interrupt, None
        return k

    def take_notice(self):
        n, self.notice = self.notice, None
        return n

    # --- hilo de las ventanas ---------------------------------------------
    def _run(self):
        try:
            self._setup()
        except Exception as e:  # sin overlay el servidor sigue funcionando
            self.error = e
            self.ready.set()
            return
        self.ready.set()
        self._loop()

    def _setup(self):
        s = _dpi_scale()
        self.sdc = user32.GetDC(None)
        self.sprite = CursorSprite(s)
        self.cursor = LayerWin(self.sdc, self.sprite.w, self.sprite.h)
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        self.edges = [(x, y, LayerWin(self.sdc, w, h, px)) for x, y, w, h, px in _edge_glow(sw, sh, s)]
        bw, bh, bpx = _banner(s)
        self.banner = (round((sw - bw) / 2), round(6 * s), LayerWin(self.sdc, bw, bh, bpx))
        self.cur_frame = -1
        self.alpha = self.target_alpha = 0.0  # cursor
        self.s_alpha = self.s_target = 0.0  # marco de sesion
        self.anim = None
        self.ripple_t0 = None
        self.last_active = time.perf_counter()
        self.last_topmost = 0.0
        self.hooks = []
        # referencias vivas a los callbacks (si el GC los libera, Windows llama a basura)
        self._kb_proc = HOOKPROC(self._on_key)
        self._ms_proc = HOOKPROC(self._on_mouse)

    # --- vigilancia del usuario (solo entrada fisica) ----------------------
    # Solo cuenta como intervencion si el usuario toca la ventana del agente (o la barra de
    # tareas, desde donde puede minimizarla). Si trabaja en otra ventana (p.ej. chateando con el
    # agente en la terminal) el agente sigue, y solo recibe un aviso.
    def _touches_agent(self, hwnd):
        if not self.agent_hwnd or not hwnd:
            return True
        root = user32.GetAncestor(hwnd, 2)  # GA_ROOT
        if root == self.agent_hwnd:
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(root, cls, 64)
        return cls.value in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")

    def _on_key(self, code, wparam, lparam):
        if code == 0 and wparam in KEY_DOWN_MSGS:
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if not k.flags & LLKHF_INJECTED:
                if k.vkCode == VK_ESCAPE and self._touches_agent(user32.GetForegroundWindow()):
                    self.stop_until = time.time() + STOP_HOLD
                    self.target_alpha = self.s_target = 0.0
                elif self._touches_agent(user32.GetForegroundWindow()):
                    self.interrupt = "pulso una tecla en tu ventana"
                else:
                    self.notice = "el usuario esta escribiendo en otra ventana"
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _on_mouse(self, code, wparam, lparam):
        if code == 0 and wparam in MOUSE_MSGS:
            m = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            if not m.flags & LLMHF_INJECTED:
                if self._touches_agent(user32.WindowFromPoint(m.pt)):
                    self.interrupt = MOUSE_MSGS[wparam]
                else:
                    self.notice = "el usuario esta usando otra ventana"
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _set_hooks(self, on):
        if on and not self.hooks and WATCH_USER:
            hinst = kernel32.GetModuleHandleW(None)
            for kind, proc in ((WH_KEYBOARD_LL, self._kb_proc), (WH_MOUSE_LL, self._ms_proc)):
                h = user32.SetWindowsHookExW(kind, proc, hinst, 0)
                if h:
                    self.hooks.append(h)
            self.interrupt = None
        elif not on and self.hooks:
            for h in self.hooks:
                user32.UnhookWindowsHookEx(h)
            self.hooks = []
            self.interrupt = None

    # --- ordenes ----------------------------------------------------------
    def _activate(self, cursor):
        if self.stopped():
            return
        self.s_target = 1.0
        self._set_hooks(True)
        if cursor:
            if self.pos is None:
                p = POINT()
                user32.GetCursorPos(ctypes.byref(p))
                self.pos = (p.x, p.y)
            self.target_alpha = 1.0

    def _command(self, cmd):
        now = time.perf_counter()
        self.last_active = now
        kind = cmd[0]
        if kind == "move":
            _, x, y, ev = cmd
            self._activate(True)
            if self.pos is None or self.stopped():
                ev.set()
                return
            x0, y0 = self.pos
            dist = math.hypot(x - x0, y - y0)
            if dist < 2:
                self.pos = (x, y)
                ev.set()
                return
            dur = (0.12 + 0.26 * min(dist, 1800) / 1800) / SPEED
            # punto de control desplazado en perpendicular: trayectoria en arco suave
            nx, ny = -(y - y0) / dist, (x - x0) / dist
            bend = 0.12 * dist * (1 if x >= x0 else -1)
            ctrl = ((x0 + x) / 2 + nx * bend, (y0 + y) / 2 + ny * bend)
            if self.anim:
                self.anim[-1].set()
            self.anim = ((x0, y0), ctrl, (x, y), now, dur, ev)
        elif kind == "jump":
            self._activate(True)
            self.pos = (cmd[1], cmd[2])
        elif kind == "pulse":
            self._activate(True)
            self.ripple_t0 = now
        elif kind == "activate":
            self._activate(True)  # el puntero del agente siempre visible durante la sesion
        elif kind == "hide":
            self.target_alpha = self.s_target = 0.0

    @staticmethod
    def _approach(v, target, per_tick):
        return min(target, v + per_tick) if v < target else max(target, v - per_tick)

    def _loop(self):
        msg = wt.MSG()
        last = time.perf_counter()
        while True:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            try:
                while True:
                    self._command(self.q.get_nowait())
            except queue.Empty:
                pass

            now = time.perf_counter()
            dt, last = now - last, now
            busy = False
            cursor_dirty = False
            if self.anim:
                p0, c, p1, t0, dur, ev = self.anim
                t = min(1.0, (now - t0) / dur)
                e = _ease_in_out(t)
                self.pos = tuple((1 - e) ** 2 * p0[i] + 2 * (1 - e) * e * c[i] + e * e * p1[i] for i in (0, 1))
                if t >= 1 or self.stopped():
                    self.pos = p1 if t >= 1 else self.pos
                    self.anim = None
                    ev.set()
                self.last_active = now
                busy = cursor_dirty = True
            frame = 0
            if self.ripple_t0 is not None:
                t = (now - self.ripple_t0) / RIPPLE_DUR
                if t >= 1:
                    self.ripple_t0 = None
                else:
                    frame = 1 + min(RIPPLE_FRAMES - 1, int(t * RIPPLE_FRAMES))
                    busy = True
            if frame != self.cur_frame:
                self.cursor.load(self.sprite.frames[frame])
                self.cur_frame = frame
                cursor_dirty = True
            if IDLE_HIDE > 0 and now - self.last_active > IDLE_HIDE:
                self.target_alpha = self.s_target = 0.0
            fade = dt / 0.2  # fundidos de ~200 ms
            if self.alpha != self.target_alpha:
                self.alpha = self._approach(self.alpha, self.target_alpha, fade)
                cursor_dirty = True
            if self.s_alpha != self.s_target:
                self.s_alpha = self._approach(self.s_alpha, self.s_target, fade)
                if self.s_alpha <= 0:
                    self._set_hooks(False)
                    for x, y, win in self.edges + [self.banner]:
                        win.present(x, y, 0)

            if cursor_dirty and self.pos is not None:
                tx, ty = self.sprite.tip
                self.cursor.present(self.pos[0] - tx, self.pos[1] - ty, self.alpha)
            if self.s_alpha > 0:  # el marco respira mientras la sesion esta activa
                glow = self.s_alpha * (0.62 + 0.38 * (0.5 + 0.5 * math.sin(now * math.pi)))
                for x, y, win in self.edges:
                    win.present(x, y, glow)
                bx, by, bwin = self.banner
                bwin.present(bx, by, self.s_alpha)
            if now - self.last_topmost > 1.0:
                for win in [self.cursor] + [w for _, _, w in self.edges] + [self.banner[2]]:
                    win.raise_top()
                self.last_topmost = now

            if busy:
                timeout = 8
            elif self.s_alpha > 0 or self.alpha > 0:
                timeout = 33
            else:
                timeout = 100
            # espera despertando con cualquier mensaje: los hooks LL no deben esperar a un sleep
            user32.MsgWaitForMultipleObjects(0, None, False, timeout, QS_ALLINPUT)
