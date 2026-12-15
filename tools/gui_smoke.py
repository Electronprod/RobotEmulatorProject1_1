"""Opens the emulator window, drives the robot via the built-in controller and
saves a screenshot of the window to build/gui_smoke.png, then closes."""
import os
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from emulator.app import App  # noqa: E402
from PIL import ImageGrab  # noqa: E402

try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

root = tk.Tk()
root.attributes("-topmost", True)
app = App(root)
out = ROOT / "build" / (sys.argv[1] if len(sys.argv) > 1 else "gui_smoke.png")


def connect():
    if app.link and app.link.alive():
        try:
            app.toggle_controller()
        except Exception as e:
            print("connect failed", e)
    root.after(500, lambda: (app.ctl_send("S 200"), app.ctl_send("F")))


def grab(path, win=None):
    win = win or root
    win.update()
    x, y = win.winfo_rootx(), win.winfo_rooty()
    w, h = win.winfo_width(), win.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(path)


def shot():
    print("saved", out, "robot at", round(app.robot.x, 1), round(app.robot.y, 1),
          "controller", app.controller.connected, "telemetry", app.telemetry,
          "plot series", app.plot_data.series, "samples", len(app.plot_data.samples))
    if os.environ.get("PLOT_POINTS"):
        for v in app.plot_views:
            v.window.set(int(os.environ["PLOT_POINTS"]))
    grab(out)
    for i, tab in enumerate(app.notebook.tabs()[1:], 1):  # every tab after "Serial"
        app.notebook.select(tab)
        grab(out.with_name(f"{out.stem}_tab{i}.png"))
    app.open_plot_window()
    top = app.plot_views[-1].winfo_toplevel()
    top.attributes("-topmost", True)
    root.after(400, lambda: (grab(out.with_name(f"{out.stem}_plotwin.png"), top), app.on_close()))


root.after(14000, connect)
root.after(int(sys.argv[2]) if len(sys.argv) > 2 else 17500, shot)
root.mainloop()
