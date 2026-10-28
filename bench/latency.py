"""Latencia por herramienta MCP (ms). Uso: python -I bench/latency.py [N]"""
import json
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
import ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(2)
SCALE = 1280 / ctypes.windll.user32.GetSystemMetrics(0)
app = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "bench", "task_app.py"), os.devnull])
time.sleep(1.5)
BX, BY = round((300 + 420) * SCALE), round((200 + 250) * SCALE)  # zona vacia de la ventana de prueba
srv = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "server.py")],
                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
n = [0]


def rpc(method, params=None):
    n[0] += 1
    srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}).encode() + b"\n")
    srv.stdin.flush()
    return json.loads(srv.stdout.readline())


def timed(name, **args):
    t = time.perf_counter()
    rpc("tools/call", {"name": name, "arguments": args})
    return (time.perf_counter() - t) * 1000


rpc("initialize")
time.sleep(1)
cases = [("screenshot", {}), ("cursor_position", {}), ("list_windows", {}),
         ("move", dict(x=BX, y=BY)), ("click", dict(x=BX, y=BY)), ("key", dict(keys="shift")),
         ("zoom", dict(x=100, y=100, width=200, height=120))]
try:
    for name, args in cases:
        try:
            xs = [timed(name, **args) for _ in range(N)]
            print(f"{name:16s} med={statistics.median(xs):7.0f}ms  min={min(xs):6.0f}  max={max(xs):6.0f}")
        except Exception as e:  # noqa: BLE001
            print(name, "ERR", e)
finally:
    srv.stdin.close()
    srv.wait(5)
    app.kill()
