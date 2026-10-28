"""Captura de pantalla con DXGI Desktop Duplication (via COM con ctypes).

BitBlt sobre el DC del escritorio no ve los paneles modernos de Windows 11 (menu Inicio,
busqueda, centro de notificaciones...). Desktop Duplication captura lo mismo que ve el
usuario, y respeta WDA_EXCLUDEFROMCAPTURE (el overlay del agente no sale).

`Duplicator.grab(out_w, out_h)` devuelve BGRA top-down ya escalado (HALFTONE de GDI) o lanza
excepcion; el llamador cae a BitBlt si falla.
"""
import ctypes
import time
import uuid
from ctypes import wintypes as wt

HRESULT = ctypes.c_long
DXGI_ERROR_WAIT_TIMEOUT = 0x887A0027 - (1 << 32)
DXGI_ERROR_ACCESS_LOST = 0x887A0026 - (1 << 32)

gdi32 = ctypes.WinDLL("gdi32")
user32 = ctypes.WinDLL("user32")
d3d11 = ctypes.WinDLL("d3d11")


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, s):
        return cls.from_buffer_copy(uuid.UUID(s).bytes_le)


IID_IDXGIDevice = GUID.of("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
IID_IDXGIOutput1 = GUID.of("00cddea8-939b-4b83-a340-a685226666cc")
IID_ID3D11Texture2D = GUID.of("6f15aaf2-d208-4e89-9ab4-489535d34f9c")


class DXGI_OUTPUT_DESC(ctypes.Structure):
    _fields_ = [("DeviceName", wt.WCHAR * 32), ("DesktopCoordinates", wt.RECT), ("AttachedToDesktop", wt.BOOL),
                ("Rotation", ctypes.c_uint), ("Monitor", wt.HMONITOR)]


class DXGI_OUTDUPL_FRAME_INFO(ctypes.Structure):
    _fields_ = [("LastPresentTime", ctypes.c_longlong), ("LastMouseUpdateTime", ctypes.c_longlong),
                ("AccumulatedFrames", wt.UINT), ("RectsCoalesced", wt.BOOL),
                ("ProtectedContentMaskedOut", wt.BOOL), ("PointerPosition", ctypes.c_byte * 12),
                ("TotalMetadataBufferSize", wt.UINT), ("PointerShapeBufferSize", wt.UINT)]


class D3D11_TEXTURE2D_DESC(ctypes.Structure):
    _fields_ = [("Width", wt.UINT), ("Height", wt.UINT), ("MipLevels", wt.UINT), ("ArraySize", wt.UINT),
                ("Format", wt.UINT), ("SampleCount", wt.UINT), ("SampleQuality", wt.UINT),
                ("Usage", wt.UINT), ("BindFlags", wt.UINT), ("CPUAccessFlags", wt.UINT), ("MiscFlags", wt.UINT)]


class D3D11_MAPPED_SUBRESOURCE(ctypes.Structure):
    _fields_ = [("pData", ctypes.c_void_p), ("RowPitch", wt.UINT), ("DepthPitch", wt.UINT)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, list(args)


_sig(d3d11.D3D11CreateDevice, HRESULT, ctypes.c_void_p, wt.UINT, ctypes.c_void_p, wt.UINT, ctypes.c_void_p,
     wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.UINT), ctypes.POINTER(ctypes.c_void_p))
_sig(user32.GetDC, wt.HDC, wt.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, wt.HWND, wt.HDC)
_sig(gdi32.CreateCompatibleDC, wt.HDC, wt.HDC)
_sig(gdi32.CreateCompatibleBitmap, wt.HBITMAP, wt.HDC, ctypes.c_int, ctypes.c_int)
_sig(gdi32.SelectObject, wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
_sig(gdi32.DeleteObject, wt.BOOL, wt.HGDIOBJ)
_sig(gdi32.DeleteDC, wt.BOOL, wt.HDC)
_sig(gdi32.SetStretchBltMode, ctypes.c_int, wt.HDC, ctypes.c_int)
_sig(gdi32.SetBrushOrgEx, wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
_sig(gdi32.StretchDIBits, ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.DWORD)
_sig(gdi32.GetDIBits, ctypes.c_int, wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
     ctypes.c_void_p, wt.UINT)


def _method(obj, index, *argtypes):
    """Metodo `index` de la vtable del objeto COM `obj` (puntero como int)."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0]
    fn = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *argtypes)(ctypes.cast(vtbl, ctypes.POINTER(ctypes.c_void_p))[index])
    return lambda *a: fn(obj, *a)


def _release(obj):
    if obj:
        vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0]
        ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(ctypes.cast(vtbl, ctypes.POINTER(ctypes.c_void_p))[2])(obj)


def _check(hr, what):
    if hr < 0:
        raise OSError(f"{what} fallo: 0x{hr & 0xFFFFFFFF:08X}")


PP = ctypes.POINTER(ctypes.c_void_p)


class Duplicator:
    """Duplica la salida cuyo origen es (left, top) (el monitor principal por defecto)."""

    def __init__(self, left=0, top=0):
        self.origin = (left, top)
        self.device = self.context = self.dup = self.staging = None
        self.size = None
        self.have_frame = False
        self._open()

    def _open(self):
        dev, ctx, fl = ctypes.c_void_p(), ctypes.c_void_p(), wt.UINT()
        _check(d3d11.D3D11CreateDevice(None, 1, None, 0, None, 0, 7, ctypes.byref(dev), ctypes.byref(fl),
                                       ctypes.byref(ctx)), "D3D11CreateDevice")
        self.device, self.context = dev.value, ctx.value
        dxgi_dev, adapter = ctypes.c_void_p(), ctypes.c_void_p()
        _check(_method(self.device, 0, ctypes.POINTER(GUID), PP)(ctypes.byref(IID_IDXGIDevice),
                                                                 ctypes.byref(dxgi_dev)), "QI IDXGIDevice")
        try:
            _check(_method(dxgi_dev.value, 7, PP)(ctypes.byref(adapter)), "GetAdapter")
        finally:
            _release(dxgi_dev.value)
        try:
            i = 0
            while True:
                out = ctypes.c_void_p()
                if _method(adapter.value, 7, wt.UINT, PP)(i, ctypes.byref(out)) < 0:
                    raise OSError("no se encontro la salida del monitor en el adaptador D3D")
                desc = DXGI_OUTPUT_DESC()
                _method(out.value, 7, ctypes.POINTER(DXGI_OUTPUT_DESC))(ctypes.byref(desc))
                r = desc.DesktopCoordinates
                if (r.left, r.top) == self.origin:
                    out1 = ctypes.c_void_p()
                    try:
                        _check(_method(out.value, 0, ctypes.POINTER(GUID), PP)(ctypes.byref(IID_IDXGIOutput1),
                                                                              ctypes.byref(out1)), "QI IDXGIOutput1")
                    finally:
                        _release(out.value)
                    try:
                        dup = ctypes.c_void_p()
                        _check(_method(out1.value, 22, ctypes.c_void_p, PP)(self.device, ctypes.byref(dup)),
                               "DuplicateOutput")
                        self.dup = dup.value
                    finally:
                        _release(out1.value)
                    self.size = (r.right - r.left, r.bottom - r.top)
                    return
                _release(out.value)
                i += 1
        finally:
            _release(adapter.value)

    def close(self):
        for name in ("staging", "dup", "context", "device"):
            _release(getattr(self, name))
            setattr(self, name, None)
        self.have_frame = False

    def _acquire(self, timeout_ms):
        """Copia el ultimo fotograma a la textura de staging. False si no hubo fotograma nuevo."""
        info, res = DXGI_OUTDUPL_FRAME_INFO(), ctypes.c_void_p()
        hr = _method(self.dup, 8, wt.UINT, ctypes.POINTER(DXGI_OUTDUPL_FRAME_INFO), PP)(
            timeout_ms, ctypes.byref(info), ctypes.byref(res))
        if hr == DXGI_ERROR_WAIT_TIMEOUT:
            return False
        _check(hr, "AcquireNextFrame")
        tex = ctypes.c_void_p()
        try:
            if info.LastPresentTime == 0:  # solo cambio el puntero: la imagen no es valida
                return False
            _check(_method(res.value, 0, ctypes.POINTER(GUID), PP)(ctypes.byref(IID_ID3D11Texture2D),
                                                                  ctypes.byref(tex)), "QI Texture2D")
            if not self.staging:
                desc = D3D11_TEXTURE2D_DESC()
                _method(tex.value, 10, ctypes.POINTER(D3D11_TEXTURE2D_DESC))(ctypes.byref(desc))
                desc.MipLevels = desc.ArraySize = desc.SampleCount = 1
                desc.SampleQuality = desc.BindFlags = desc.MiscFlags = 0
                desc.Usage, desc.CPUAccessFlags = 3, 0x20000  # STAGING, CPU_ACCESS_READ
                st = ctypes.c_void_p()
                _check(_method(self.device, 5, ctypes.POINTER(D3D11_TEXTURE2D_DESC), ctypes.c_void_p, PP)(
                    ctypes.byref(desc), None, ctypes.byref(st)), "CreateTexture2D")
                self.staging = st.value
            _method(self.context, 47, ctypes.c_void_p, ctypes.c_void_p)(self.staging, tex.value)  # CopyResource
            self.have_frame = True
            return True
        finally:
            _release(tex.value)
            _release(res.value)
            _method(self.dup, 14)()  # ReleaseFrame

    def wait_quiet(self, quiet_ms, max_ms):
        """Espera a que la pantalla deje de cambiar: devuelve cuando pasan `quiet_ms` sin fotogramas
        nuevos o al llegar a `max_ms`. Devuelve los ms esperados."""
        t0 = time.perf_counter()
        while (time.perf_counter() - t0) * 1000 < max_ms:
            left = max_ms - (time.perf_counter() - t0) * 1000
            if not self._acquire(int(max(1, min(quiet_ms, left)))):
                break
        return (time.perf_counter() - t0) * 1000

    def _refresh(self):
        # vaciar los fotogramas pendientes para quedarnos con el mas reciente
        got = self._acquire(0 if self.have_frame else 300)
        for _ in range(4):
            if not got or not self._acquire(0):
                break
        for _ in range(10):  # aun sin imagen: esperar a que algo se dibuje (max ~2 s)
            if self.have_frame:
                break
            self._acquire(200)
        if not self.have_frame:
            raise OSError("Desktop Duplication no entrego ningun fotograma")

    def grab(self, out_w, out_h, src=None):
        """src = (x, y, w, h) en pixeles fisicos del monitor; None = monitor completo."""
        try:
            self._refresh()
        except OSError as e:
            if "887A0026" not in str(e):  # ACCESS_LOST: cambio de escritorio/modo -> reabrir
                raise
            self.close()
            self._open()
            self._refresh()
        mapped = D3D11_MAPPED_SUBRESOURCE()
        _check(_method(self.context, 14, ctypes.c_void_p, wt.UINT, wt.UINT, wt.UINT,
                       ctypes.POINTER(D3D11_MAPPED_SUBRESOURCE))(self.staging, 0, 1, 0, ctypes.byref(mapped)), "Map")
        try:
            sx, sy, w, h = src or (0, 0, *self.size)
            # en vez de pelear con el origen de StretchDIBits en DIBs top-down, se apunta
            # directamente a la primera fila/columna de la region
            bits = mapped.pData + sy * mapped.RowPitch + sx * 4
            src = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), mapped.RowPitch // 4, -h, 1, 32, 0)
            sdc = user32.GetDC(None)
            mdc = gdi32.CreateCompatibleDC(sdc)
            bmp = gdi32.CreateCompatibleBitmap(sdc, out_w, out_h)
            old = gdi32.SelectObject(mdc, bmp)
            gdi32.SetStretchBltMode(mdc, 4)  # HALFTONE
            gdi32.SetBrushOrgEx(mdc, 0, 0, None)
            gdi32.StretchDIBits(mdc, 0, 0, out_w, out_h, 0, 0, w, h, bits, ctypes.byref(src), 0, 0x00CC0020)
            gdi32.SelectObject(mdc, old)
            dst = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), out_w, -out_h, 1, 32, 0)
            buf = (ctypes.c_ubyte * (out_w * out_h * 4))()
            gdi32.GetDIBits(mdc, bmp, 0, out_h, buf, ctypes.byref(dst), 0)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mdc)
            user32.ReleaseDC(None, sdc)
            return bytes(buf)
        finally:
            _method(self.context, 15, ctypes.c_void_p, wt.UINT)(self.staging, 0)  # Unmap
