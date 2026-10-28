"""cu: CLI de computer-use para cualquier agente con terminal.

Habla con el daemon HTTP de server.py (lo arranca solo si no esta vivo), asi el
cursor virtual del agente persiste entre comandos.

  cu instructions               reglas de uso para el agente (leelas primero)
  cu screenshot [ruta.png] [--grid]   guarda la captura (con --grid: cuadricula con coordenadas)
  cu zoom X Y W H [ruta.png]    amplia una zona con cuadricula fina en coordenadas de captura
  cu open_app Paint             abre un programa buscandolo en Inicio
  cu list_windows | cu focus_window TITULO
  cu ui_elements [--window=X]   botones/campos/menus de la ventana activa (o X), en texto
  cu click_element NOMBRE [--window=X]   clic por nombre (X puede ser "barra de tareas")
  cu ocr [--window=X|pantalla]  texto visible (OCR) con coordenadas: para apps sin nombres UIA
  cu click_text TEXTO [--window=X] [--dx=N --dy=N]   clic en un texto visible (OCR)
  cu fill ETIQUETA TEXTO [--where=below] [--clear] [--submit] [--window=X]   escribe en el campo junto a una etiqueta
  cu wait_text TEXTO [--gone] [--timeout=S] [--window=X]   espera a que un texto aparezca/desaparezca
  cu batch pasos.json|-          varias acciones en una llamada: [{"tool":"click","x":1,"y":2}, ...]
  (cada accion imprime la ventana activa y guarda una captura nueva)
  cu click X Y [left|right|middle]
  cu double_click X Y | cu right_click X Y | cu move X Y
  cu drag X1 Y1 X2 Y2
  cu scroll X Y DY [DX]          DY>0 baja, DY<0 sube
  cu type "texto" [--window=Bloc]   (--window: solo si la ventana activa coincide)
  cu key ctrl+c [--window=Bloc]
  cu cursor_position | cu wait SEG | cu hide_cursor
  cu tools                       lista las herramientas (JSON)
  cu call NOMBRE '{"json":1}'    llamada generica
  cu stop                        apaga el daemon
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DAEMON_FILE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "computer-use", "daemon.json")


def _request(info, method, path, body=None, timeout=60):
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {info['token']}",
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _alive():
    try:
        with open(DAEMON_FILE) as f:
            info = json.load(f)
        _request(info, "GET", "/health", timeout=2)
        return info
    except (OSError, ValueError, urllib.error.URLError):
        return None


def daemon(start=True):
    info = _alive()
    if info or not start:
        return info
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(exe):
        exe = sys.executable
    subprocess.Popen([exe, "-I", os.path.join(HERE, "server.py"), "--http"],
                     creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | NEW_PROCESS_GROUP
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, cwd=HERE)
    for _ in range(100):
        time.sleep(0.1)
        info = _alive()
        if info:
            return info
    sys.exit("cu: el daemon no arranco")


def call(tool, /, **args):
    res = _request(daemon(), "POST", "/call", {"name": tool, "arguments": args})
    if res.get("isError"):
        print(res["content"][0]["text"], file=sys.stderr)
        sys.exit(2)
    return res["content"]


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, a = argv[0], argv[1:]
    n = lambda i: int(float(a[i]))  # noqa: E731
    if cmd == "stop":
        info = daemon(start=False)
        if info:
            _request(info, "POST", "/shutdown")
        print("ok")
        return
    if cmd == "tools":
        print(json.dumps(_request(daemon(), "GET", "/tools"), indent=2, ensure_ascii=False))
        return
    if cmd == "instructions":
        print(_request(daemon(), "GET", "/instructions")["instructions"])
        return
    if cmd == "screenshot":
        paths = [x for x in a if x != "--grid"]
        _print(call("screenshot", grid="--grid" in a), os.path.abspath(paths[0]) if paths else None)
        return
    if cmd == "zoom":
        paths = a[4:]
        _print(call("zoom", x=n(0), y=n(1), w=n(2), h=n(3)), os.path.abspath(paths[0]) if paths else None)
        return
    if cmd == "click":
        content = call("click", x=n(0), y=n(1), button=a[2] if len(a) > 2 else "left")
    elif cmd in ("double_click", "right_click", "move"):
        content = call(cmd, x=n(0), y=n(1))
    elif cmd == "drag":
        content = call("drag", x1=n(0), y1=n(1), x2=n(2), y2=n(3))
    elif cmd == "scroll":
        content = call("scroll", x=n(0), y=n(1), dy=n(2), dx=n(3) if len(a) > 3 else 0)
    elif cmd in ("type", "key"):
        # --window=TEXTO: solo actuar si la ventana activa coincide
        extra = {x.split("=", 1)[1]: None for x in a if x.startswith("--window=")}
        rest = [x for x in a if not x.startswith("--window=")]
        opts = {"window": next(iter(extra))} if extra else {}
        if cmd == "type":
            content = call("type", text=" ".join(rest), **opts)
        else:
            content = call("key", keys=rest[0], **opts)
    elif cmd == "open_app":
        content = call("open_app", name=" ".join(a))
    elif cmd == "focus_window":
        content = call("focus_window", title=" ".join(a))
    elif cmd == "wait":
        content = call("wait", seconds=float(a[0]))
    elif cmd in ("click_element", "ui_elements"):
        win = [x.split("=", 1)[1] for x in a if x.startswith("--window=")]
        rest = " ".join(x for x in a if not x.startswith("--window="))
        opts = {"window": win[0]} if win else {}
        content = call(cmd, name=rest, **opts) if cmd == "click_element" else call(cmd, **opts)
    elif cmd in ("ocr", "click_text", "fill", "wait_text"):
        opts = {}
        rest = []
        for x in a:
            if x.startswith("--") and "=" in x:
                k, v = x[2:].split("=", 1)
                opts[k] = float(v) if k in ("timeout",) else int(v) if k in ("dx", "dy", "nth") else v
            elif x.startswith("--"):
                opts[x[2:]] = True
            else:
                rest.append(x)
        if cmd == "ocr":
            content = call("ocr", **opts)
        elif cmd == "fill":
            content = call("fill", label=rest[0], text=" ".join(rest[1:]), **opts)
        else:
            content = call(cmd, text=" ".join(rest), **opts)
    elif cmd == "batch":
        raw = sys.stdin.read() if a[0] == "-" else open(a[0], encoding="utf-8").read()
        content = call("batch", steps=json.loads(raw))
    elif cmd in ("cursor_position", "hide_cursor", "list_windows"):
        content = call(cmd)
    elif cmd == "call":
        content = call(a[0], **(json.loads(a[1]) if len(a) > 1 else {}))
    else:
        sys.exit(f"cu: comando desconocido '{cmd}' (cu --help)")
    _print(content)


def _print(content, shot_path=None):
    """Imprime el texto; si viene una captura la guarda y muestra su ruta."""
    for block in content:
        if block["type"] == "text":
            print(block["text"])
        elif block["type"] == "image":
            path = shot_path or os.path.join(tempfile.gettempdir(), "cu_screenshot.png")
            with open(path, "wb") as f:
                f.write(base64.b64decode(block["data"]))
            print(f"Captura guardada en: {path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
