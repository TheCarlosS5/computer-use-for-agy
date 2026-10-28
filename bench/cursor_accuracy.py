"""Precision del cursor del agente: tras cada click/move, `cursor_position.agent` debe coincidir con el
objetivo (tolerancia 2 px de captura) y el raton real del usuario debe volver a donde estaba tras un click.
Uso: python -I bench/cursor_accuracy.py"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "bench", "task_app.py"), os.devnull])
srv = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "server.py")], stdin=subprocess.PIPE,
                       stdout=subprocess.PIPE, env=dict(os.environ, CU_AUTO_SCREENSHOT="0"))
n = [0]


def rpc(method, params=None):
    n[0] += 1
    srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}).encode() + b"\n")
    srv.stdin.flush()
    return json.loads(srv.stdout.readline())


def tool(name, **args):
    res = rpc("tools/call", {"name": name, "arguments": args})["result"]
    return res["content"][0]["text"]


bad = 0
try:
    rpc("initialize")
    time.sleep(1.5)
    # puntos dentro de la ventana de prueba (zona vacia): esquinas, centro y un salto largo
    targets = [(300, 330), (520, 330), (520, 380), (300, 380), (410, 355), (230, 230), (540, 200)]
    for x, y in targets:
        before = json.loads(tool("cursor_position"))["user"]
        t = time.perf_counter()
        tool("click", x=x, y=y)
        ms = (time.perf_counter() - t) * 1000
        pos = json.loads(tool("cursor_position"))
        ax, ay = pos["agent"]
        err = max(abs(ax - x), abs(ay - y))
        restored = pos["user"] == before
        ok = err <= 2 and restored
        bad += not ok
        print(f"({x:4d},{y:4d}) -> agente ({ax:4d},{ay:4d}) error {err:2d}px · usuario restaurado={restored} · "
              f"{ms:5.0f} ms {'OK' if ok else 'FALLO'}")
finally:
    srv.stdin.close()
    srv.wait(5)
    app.kill()
print("TODO OK" if not bad else f"{bad} fallos")
sys.exit(1 if bad else 0)
