"""Tarea de CU Bench guionizada contra server.py (techo de velocidad sin modelo de por medio).
Modo texto (CU_AUTO_SCREENSHOT=0), como lo usa agy. Uso: python -I bench/scripted_task.py <log>"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = sys.argv[1]
app = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "bench", "task_app.py"), LOG])
srv = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "server.py")], stdin=subprocess.PIPE,
                       stdout=subprocess.PIPE, env=dict(os.environ, CU_AUTO_SCREENSHOT="0"))
n = [0]


def tool(name, **args):
    n[0] += 1
    t = time.perf_counter()
    msg = {"jsonrpc": "2.0", "id": n[0], "method": "tools/call", "params": {"name": name, "arguments": args}}
    srv.stdin.write(json.dumps(msg).encode() + b"\n")
    srv.stdin.flush()
    res = json.loads(srv.stdout.readline())["result"]
    text = res["content"][0]["text"]
    print(f"[{(time.perf_counter() - t) * 1000:6.0f} ms] {name}: {text.splitlines()[0][:110]}"
          + (" ERROR" if res.get("isError") else ""))
    if "interrumpido" in text or res.get("isError"):
        print(text)
    return text


try:
    srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}).encode() + b"\n")
    srv.stdin.flush()
    srv.stdout.readline()
    time.sleep(1.5)
    T0 = time.perf_counter()
    print(tool("ui_elements", window="CU Bench"))  # arranque en frio de UIA + OCR
    t1 = time.perf_counter()
    tool("batch", steps=[{"tool": "click_text", "text": "Nombre:"},
                         {"tool": "click", "x": 405, "y": 183},
                         {"tool": "type", "text": "Ana", "window": "CU Bench"},
                         {"tool": "click_text", "text": "Acepto"},
                         {"tool": "click_text", "text": "Enviar"}])
    t2 = time.perf_counter()
    print(f"observar {t1 - T0:.2f}s · batch {t2 - t1:.2f}s · total {t2 - T0:.2f}s")
    time.sleep(0.3)
finally:
    srv.stdin.close()
    srv.wait(5)
    app.kill()
print(open(LOG, encoding="utf-8").read())
