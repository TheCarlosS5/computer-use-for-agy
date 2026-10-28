"""Prueba de extremo a extremo: abre una ventana Tk de prueba, maneja el servidor
MCP por stdio (click, type, key, drag, scroll) y comprueba que los eventos llegan.
Uso: python -I test_harness.py <carpeta_salida>"""
import base64
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1]
LOG = os.path.join(OUT, "events.log")

APP = r'''
import ctypes, sys, tkinter as tk
ctypes.windll.shcore.SetProcessDpiAwareness(2)
import time
log = open(sys.argv[1], "w", buffering=1, encoding="utf-8")
root_log = lambda s: log.write(f"{time.time():.3f} {s}\n")
root = tk.Tk(); root.title("CU test"); root.geometry("520x360+300+200"); root.attributes("-topmost", True)
e = tk.Entry(root, font=("Segoe UI", 14)); e.place(x=20, y=20, width=480, height=40)
tk.Button(root, text="Boton", command=lambda: log.write("button\n")).place(x=20, y=80, width=160, height=50)
c = tk.Canvas(root, bg="#eee"); c.place(x=20, y=150, width=480, height=190)
c.bind("<ButtonPress-1>", lambda ev: log.write(f"press {ev.x} {ev.y}\n"))
c.bind("<ButtonRelease-1>", lambda ev: log.write(f"release {ev.x} {ev.y}\n"))
c.bind("<MouseWheel>", lambda ev: log.write(f"wheel {ev.delta}\n"))
e.bind("<Return>", lambda ev: log.write("entry " + e.get() + "\n"))
root.after(100, lambda: (root.focus_force(), log.write(f"origin {root.winfo_rootx()} {root.winfo_rooty()}\n")))
root.bind_all("<ButtonPress>", lambda ev: root_log(f"ANY press b{ev.num} {ev.widget} root={ev.x_root},{ev.y_root}"))
root.mainloop()
'''


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    app =subprocess.Popen([sys.executable, "-I", "-c", APP, LOG])
    env = dict(os.environ, CU_OVERLAY_IN_CAPTURE="1")
    srv = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "server.py")], env=env,
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    n = [0]

    def rpc(method, params=None):
        n[0] += 1
        srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method,
                                    "params": params or {}}).encode() + b"\n")
        srv.stdin.flush()
        return json.loads(srv.stdout.readline())

    def tool(name, **args):
        print(f"{time.time():.3f} >> {name} {args}")
        r = rpc("tools/call", {"name": name, "arguments": args})["result"]
        if r.get("isError"):
            raise RuntimeError(r)
        return r["content"]

    try:
        rpc("initialize")
        time.sleep(1.5)
        ox, oy = map(int, open(LOG, encoding="utf-8").read().split("origin ")[1].split()[:2])
        shot = tool("screenshot")
        w = int(re.search(r"(\d+)x\d+", shot[0]["text"]).group(1))
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        scale = w / ctypes.windll.user32.GetSystemMetrics(0)
        S = lambda x, y: dict(x=round((ox + x) * scale), y=round((oy + y) * scale))  # noqa: E731

        user_before = json.loads(tool("cursor_position")[0]["text"])["user"]
        tool("click", **S(250, 40))
        tool("type", text="Hola ñandú ✓")
        tool("key", keys="enter")
        tool("click", **S(100, 105))
        p, q = S(60, 200), S(400, 300)
        tool("drag", x1=p["x"], y1=p["y"], x2=q["x"], y2=q["y"])
        tool("scroll", dy=2, **S(250, 250))
        tool("click", **S(450, 320))
        time.sleep(0.12)  # a mitad de la onda
        shot = tool("screenshot")
        open(os.path.join(OUT, "shot.png"), "wb").write(base64.b64decode(shot[1]["data"]))
        user_after = json.loads(tool("cursor_position")[0]["text"])["user"]
        time.sleep(0.3)
        print(open(LOG, encoding="utf-8").read())
        print("cursor del usuario antes/despues:", user_before, user_after)
    finally:
        srv.stdin.close()
        srv.wait(5)
        app.kill()


main()
