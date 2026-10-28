"""Ventana de tarea para benchmarks. Registra en <log> cada hito con tiempo.
Tarea: escribir un nombre en el campo, marcar la casilla, pulsar 'Enviar'.
Termina (escribe DONE) cuando el formulario se envia con nombre + casilla."""
import ctypes
import sys
import time
import tkinter as tk

ctypes.windll.shcore.SetProcessDpiAwareness(2)
log = open(sys.argv[1], "w", buffering=1, encoding="utf-8")
t0 = time.time()
L = lambda s: log.write(f"{time.time() - t0:7.2f}s {s}\n")  # noqa: E731

root = tk.Tk()
root.title("CU Bench")
root.geometry("520x300+300+200")
root.attributes("-topmost", True)
tk.Label(root, text="Nombre:", font=("Segoe UI", 13)).place(x=20, y=20)
name = tk.Entry(root, font=("Segoe UI", 14))
name.place(x=120, y=18, width=360, height=36)
chk = tk.IntVar()
tk.Checkbutton(root, text="Acepto", variable=chk, font=("Segoe UI", 13),
               command=lambda: L(f"check={chk.get()}")).place(x=20, y=80)
status = tk.Label(root, text="", font=("Segoe UI", 13), fg="#0a0")
status.place(x=20, y=220)


def send():
    ok = name.get().strip() == "Ana" and chk.get() == 1
    L(f"send name={name.get()!r} check={chk.get()} ok={ok}")
    if ok:
        status.config(text="Enviado")
        L("DONE")


tk.Button(root, text="Enviar", font=("Segoe UI", 13), command=send).place(x=20, y=140, width=140, height=50)
name.bind("<KeyRelease>", lambda e: L(f"name={name.get()!r}"))
root.after(100, lambda: (root.focus_force(), L("ready")))
root.mainloop()
