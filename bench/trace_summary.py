"""Resume una traza `agy --output-format stream-json`: pasos, herramienta, duracion, parametros."""
import json
import sys

total = 0.0
for ln in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        e = json.loads(ln)
    except ValueError:
        continue
    su = e.get("step_update")
    if not su or su.get("state") != "DONE":
        continue
    d = su.get("duration_seconds") or 0
    total += d
    ti = su.get("tool_info") or {}
    p = json.dumps(ti.get("parameters", ""), ensure_ascii=False)[:150]
    print(f"{su['step_index']:3d} {su['step_type']:15s} {su.get('tool_name',''):18s} {d:6.2f}s {p}")
print(f"suma de duraciones: {total:.1f}s")
