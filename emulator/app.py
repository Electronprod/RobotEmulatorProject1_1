"""Robot emulator window: arena with the robot, line and obstacles, plus
sketch controls, a built-in TCP controller, pin table and serial monitor."""
from __future__ import annotations

import json
import math
import os
import queue
import socket
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from . import builder
from .i18n import LANGS, embed, is_rtl, language, set_language, t
from .paths import FROZEN, HOME, RES, STATE_PATH, WORLDS
from .plotter import PlotData, PlotView
from .sim import WHEELS, RobotSim, World, merged_robot_config
from .sim_link import MODE_NAMES, MODE_UNSET, NUM_PINS, SketchProcess
from .ui_platform import MONO, MONO_SIZE, RIGHT_BUTTONS, key_name, maximise, prepare_root


PIN_LABELS = {14: "A0", 15: "A1", 16: "A2", 17: "A3", 18: "A4", 19: "A5", 13: "LED"}

KEY_CMDS = {"w": "F", "s": "B", "a": "L", "d": "R", "q": "Q", "e": "E",
            "up": "F", "down": "B", "left": "Q", "right": "E"}

COL_FLOOR = "#f3f0e8"
COL_GRID = "#e4dfd3"
COL_LINE = "#111111"
COL_WALL = "#5b5650"
COL_OBST = "#8c7b6b"
COL_ROBOT = "#2f5f8f"
COL_ROBOT_BUMP = "#c0392b"


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------------------
#  Built-in controller: a TCP client that talks the same protocol as the
#  Java program (one command per line, keep-alive "P" every 300 ms).
# ---------------------------------------------------------------------------
class TcpController:
    def __init__(self, events: queue.Queue):
        self.events = events
        self.sock: socket.socket | None = None
        self.running = False

    @property
    def connected(self) -> bool:
        return self.sock is not None and self.running

    def connect(self, host: str, port: int):
        self.disconnect()
        s = socket.create_connection((host, port), timeout=2)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.settimeout(None)
        self.sock = s
        self.running = True
        threading.Thread(target=self._reader, args=(s,), daemon=True).start()
        threading.Thread(target=self._keepalive, args=(s,), daemon=True).start()
        self.events.put(("ctl_state", True))

    def _reader(self, s):
        buf = b""
        try:
            while self.running and self.sock is s:
                data = s.recv(4096)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self.events.put(("ctl_line", line.decode("utf-8", "replace").strip()))
        except OSError:
            pass
        if self.sock is s:
            self.running = False
            self.sock = None
            self.events.put(("ctl_state", False))

    def _keepalive(self, s):
        while self.running and self.sock is s:
            time.sleep(0.3)
            self.send("P")

    def send(self, cmd: str):
        s = self.sock
        if not s:
            return
        try:
            s.sendall((cmd + "\n").encode())
        except OSError:
            pass

    def disconnect(self):
        s, self.sock = self.sock, None
        self.running = False
        if s:
            try:
                s.close()
            except OSError:
                pass
            self.events.put(("ctl_state", False))


# ---------------------------------------------------------------------------
#  Main window
# ---------------------------------------------------------------------------
class App:
    def __init__(self, root: tk.Tk, sketch_arg: str | None = None):
        self.root = root
        # the built-in settings, then a config.json next to the program (if any)
        self.cfg = {**load_json(RES / "config.json", {}), **(load_json(HOME / "config.json", {}) if FROZEN else {})}
        self.state = load_json(STATE_PATH, {})
        set_language(self.state.get("language") or self.cfg.get("language"))
        self.sketch_dir = sketch_arg or self.state.get("sketch") or self.cfg.get("sketch", "")
        world_path = self.state.get("world") or self.cfg.get("world", "worlds/oval.json")
        self.world_path = self._abs(world_path)
        if not self.world_path.is_file() and (WORLDS / self.world_path.name).is_file():
            self.world_path = WORLDS / self.world_path.name  # the program was moved
        try:
            self.world = World.load(self.world_path)
        except (OSError, ValueError):
            self.world = World()
        self.robot = RobotSim(merged_robot_config(self.cfg.get("robot")), self.world)

        self.lock = threading.RLock()
        self.link: SketchProcess | None = None
        self.paused = False
        self.building = False
        self.last_exe: Path | None = None
        self.events: queue.Queue = queue.Queue()
        self.controller = TcpController(self.events)
        self.keys_down: set[str] = set()
        self.watch_mtimes: dict[str, float] = {}
        self.telemetry = ""
        self._emu_buf = ""
        self.loop_rate = 0.0
        self._last_loops = (0, time.perf_counter())

        # editor state
        self.mode = tk.StringVar(value="robot")
        self.drag = None
        self.draft_line: list[list[float]] = []
        self.rubber = None
        self.static_version = -1
        self.canvas_size = (0, 0)

        self._log_lines: list[tuple[str, bool]] = []
        self._setup_window()
        self._build_ui()
        self._physics_stop = False
        threading.Thread(target=self._physics_loop, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(30, self._render_tick)
        root.after(50, self._events_tick)
        root.after(250, self._info_tick)
        root.after(1000, self._watch_tick)
        if self.cfg.get("autostart", True) and self.sketch_dir:
            root.after(300, self.build_and_run)

    # ------------------------------------------------------------------ utils
    @staticmethod
    def _abs(p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else HOME / path

    def log(self, text: str):
        self.events.put(("log", text))

    def save_state(self):
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps({"sketch": self.sketch_dir, "world": str(self.world_path),
                                          "language": language()}, indent=1),
                              encoding="utf-8")

    # --------------------------------------------------------------------- UI
    def _setup_window(self):
        r = self.root
        r.title("Robot Emulator — Feather M0")
        r.geometry("1440x880")
        r.minsize(1000, 640)
        prepare_root(r, self.on_close)
        maximise(r)
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        # Treeview rows do not grow with Windows display scaling by themselves:
        # size them from the actual font height, otherwise rows overlap.
        line = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        style.configure("Treeview", rowheight=int(line * 1.4))

        self._ltr_layouts = {n: style.layout(n) for n in ("TCheckbutton", "TRadiobutton")}
        # state that must survive a language switch (the widgets are rebuilt)
        self.show_trail = tk.BooleanVar(value=True)
        self.watch_var = tk.BooleanVar(value=True)
        self.reset_pose_var = tk.BooleanVar(value=True)
        net = self.cfg.get("network", {})
        self.host_var = tk.StringVar(value=net.get("local_ip", "127.0.0.1"))
        self.port_var = tk.StringVar(value=str(net.get("port", 5000)))
        self.speed_var = tk.IntVar(value=120)
        self.cmd_var = tk.StringVar()
        self.serial_in = tk.StringVar()
        self.eol_var = tk.StringVar(value="\\n")
        self.world_choice = tk.StringVar(value=self._world_label(self.world_path))
        self.plot_data = PlotData()
        self.plot_windows: list[tk.Toplevel] = []
        self.status_args = ("st_idle", "#444", {})

    def _apply_direction(self):
        """Left-to-right or (Arabic) right-to-left widget defaults."""
        rtl = is_rtl()
        self.S, self.E = (tk.RIGHT, tk.LEFT) if rtl else (tk.LEFT, tk.RIGHT)
        self.A = tk.E if rtl else tk.W
        style = ttk.Style()
        style.configure("TNotebook", tabposition="ne" if rtl else "nw")
        for name, layout in self._ltr_layouts.items():
            kind = name[1:]
            if rtl and f"{kind}.indicator" in str(layout):  # the box goes to the right of its text
                layout = [(f"{kind}.padding", {"sticky": "nswe", "children": [
                    (f"{kind}.indicator", {"side": "right", "sticky": ""}),
                    (f"{kind}.focus", {"side": "right", "sticky": "", "children": [
                        (f"{kind}.label", {"sticky": "nswe"})]})]})]
            style.layout(name, layout)

    def set_language(self, code: str):
        """Rebuild the window in another language; the sketch keeps running."""
        if code == language():
            return
        serial, log_lines = self.serial_text.get("1.0", "end-1c"), self._log_lines
        tab = self._tabs.index(self.notebook.nametowidget(self.notebook.select()))
        points = self.plot_views[0].window.get()
        set_language(code)
        self.save_state()
        self._cancel_draft()
        for child in self.root.winfo_children():
            if not isinstance(child, tk.Toplevel):
                child.destroy()
        self.plot_views = []
        self._build_ui()
        self.plot_views[0].window.set(points)
        self.serial_text.insert("1.0", serial)
        self.serial_text.see(tk.END)
        self._log_lines = []
        for text, err in log_lines:
            self._append_log(text, err)
        self.notebook.select(self._tabs[tab])
        for top in self.plot_windows:
            self._fill_plot_window(top)

    def _set_status(self, key: str, color: str, **kw):
        self.status_args = (key, color, kw)
        self.status.config(text=t(key, **kw), foreground=color)

    def _build_ui(self):
        r = self.root
        self._apply_direction()
        rtl = is_rtl()
        gap = "\u00a0" if rtl else ""  # between a mirrored check box and its text
        # the fixed-width font has no Arabic: Tk would draw such text word by word, in the wrong order
        mono = "TkDefaultFont" if rtl else (MONO, MONO_SIZE)
        main = ttk.PanedWindow(r, orient=tk.HORIZONTAL)
        main.pack(fill=tk.BOTH, expand=True)

        # ---- left: toolbar + canvas
        left = ttk.Frame(main)
        right = ttk.Frame(main, padding=6)
        panes = [(left, 3), (right, 2)]
        for pane, weight in reversed(panes) if rtl else panes:
            main.add(pane, weight=weight)
        tb = ttk.Frame(left, padding=(6, 4))
        tb.pack(fill=tk.X)
        self.lang_var = tk.StringVar(value=LANGS[language()])
        lang = ttk.Combobox(tb, textvariable=self.lang_var, values=list(LANGS.values()), state="readonly", width=10)
        lang.pack(side=self.E)
        codes = {v: k for k, v in LANGS.items()}
        # after_idle: switching destroys the very combobox that sent the event
        lang.bind("<<ComboboxSelected>>", lambda e: self.root.after_idle(self.set_language, codes[lang.get()]))
        ttk.Label(tb, text=t("language")).pack(side=self.E, padx=4)
        ttk.Label(tb, text=t("tool")).pack(side=self.S)
        for val, txt in (("robot", t("tool_robot")), ("line", t("tool_line")), ("rect", t("tool_rect")),
                         ("circle", t("tool_circle")), ("erase", t("tool_erase"))):
            ttk.Radiobutton(tb, text=txt + gap, value=val, variable=self.mode, command=self._cancel_draft).pack(
                side=self.S, padx=3)
        tb = ttk.Frame(left, padding=(6, 0, 6, 4))
        tb.pack(fill=tk.X)
        ttk.Label(tb, text=t("world")).pack(side=self.S)
        self.world_combo = ttk.Combobox(tb, textvariable=self.world_choice, state="readonly", width=16,
                                        postcommand=self._fill_world_list)
        self.world_combo.pack(side=self.S, padx=2)
        self.world_combo.bind("<<ComboboxSelected>>", self._on_world_chosen)
        self._fill_world_list()
        ttk.Button(tb, text=t("open_world"), command=self.open_world).pack(side=self.S, padx=2)
        ttk.Button(tb, text=t("save_world"), command=self.save_world).pack(side=self.S, padx=2)
        ttk.Button(tb, text=t("clear"), command=self.clear_world).pack(side=self.S, padx=2)
        ttk.Button(tb, text=t("start_here"), command=self.set_start_here).pack(side=self.S, padx=2)
        ttk.Checkbutton(tb, text=t("trail") + gap, variable=self.show_trail).pack(side=self.S, padx=6)
        ttk.Button(tb, text=t("clear_trail"), command=lambda: self.robot.trail.clear()).pack(side=self.S)

        self.canvas = tk.Canvas(left, background="#cfc9bd", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.hint = ttk.Label(left, padding=(6, 2), foreground="#555", anchor=self.A)
        self.hint.pack(fill=tk.X)
        self.canvas.bind("<Configure>", lambda e: self._invalidate_static())
        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        for n in RIGHT_BUTTONS:
            self.canvas.bind(f"<ButtonPress-{n}>", self.on_right_press)
            self.canvas.bind(f"<B{n}-Motion>", self.on_right_drag)
            self.canvas.bind(f"<ButtonRelease-{n}>", lambda e: setattr(self, "drag", None))
        self.canvas.bind("<Double-Button-1>", lambda e: self.finish_line())
        self.canvas.bind("<MouseWheel>", self.on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self.turn_robot(5))   # wheel on Linux (X11)
        self.canvas.bind("<Button-5>", lambda e: self.turn_robot(-5))
        self.canvas.bind("<Motion>", self.on_motion)
        self.root.bind("<Escape>", lambda e: self._cancel_draft())
        self.root.bind("<KeyPress>", self.on_key)
        self.root.bind("<KeyRelease>", self.on_key_release)

        # ---- right: controls
        sk = ttk.LabelFrame(right, text=t("sketch"), labelanchor="ne" if rtl else "nw", padding=6)
        sk.pack(fill=tk.X)
        self.sketch_label = ttk.Label(sk, text="", anchor=self.A)
        self.sketch_label.pack(fill=tk.X)
        row = ttk.Frame(sk)
        row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(row, text=t("sketch_folder"), command=self.choose_sketch).pack(side=self.S)
        self.run_btn = ttk.Button(row, text=t("build_run"), command=self.build_and_run)
        self.run_btn.pack(side=self.S, padx=4)
        if self.building:
            self.run_btn.state(["disabled"])
        row = ttk.Frame(sk)
        row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(row, text=t("reset"), command=self.restart_sketch).pack(side=self.S)
        ttk.Button(row, text=t("stop"), command=self.stop_sketch).pack(side=self.S, padx=4)
        self.pause_btn = ttk.Button(row, text=t("resume" if self.paused else "pause"), command=self.toggle_pause)
        self.pause_btn.pack(side=self.S)
        ttk.Button(row, text=t("robot_to_start"), command=self.reset_robot).pack(side=self.S, padx=4)
        ttk.Checkbutton(sk, text=t("watch") + gap, variable=self.watch_var).pack(
            fill=tk.X, pady=(4, 0))
        ttk.Checkbutton(sk, text=t("reset_pose") + gap, variable=self.reset_pose_var).pack(fill=tk.X)
        key, color, kw = self.status_args
        self.status = ttk.Label(sk, text=t(key, **kw), foreground=color, anchor=self.A)
        self.status.pack(fill=tk.X, pady=(4, 0))

        sens = ttk.LabelFrame(right, text=t("robot"), labelanchor="ne" if rtl else "nw", padding=6)
        sens.pack(fill=tk.X, pady=(6, 0))
        # caption | value: the values are plain numbers, so they read the same in every language
        self.info_vals: dict[str, ttk.Label] = {}
        rows = [("pose", t("ri_pose")), ("heading", t("ri_heading")), ("w1", t("ri_wheels")), ("w2", "")]
        rows += [(f"ir{i}", sd["name"]) for i, sd in enumerate(self.robot.ir)]
        if self.robot.us:
            rows.append(("us", t("ri_us")))
        sens.columnconfigure(0 if rtl else 1, weight=1)
        for i, (key, caption) in enumerate(rows):
            ttk.Label(sens, text=caption).grid(row=i, column=1 if rtl else 0, sticky=self.A)
            val = ttk.Label(sens, text="", font=mono)
            val.grid(row=i, column=0 if rtl else 1, sticky=self.A, padx=10)
            self.info_vals[key] = val

        ctl = ttk.LabelFrame(right, text=t("controller"), labelanchor="ne" if rtl else "nw", padding=6)
        ctl.pack(fill=tk.X, pady=(6, 0))
        row = ttk.Frame(ctl)
        row.pack(fill=tk.X)
        ttk.Entry(row, textvariable=self.host_var, width=14).pack(side=self.S)
        ttk.Label(row, text=":").pack(side=self.S)
        ttk.Entry(row, textvariable=self.port_var, width=6).pack(side=self.S)
        self.ctl_btn = ttk.Button(row, text=t("disconnect" if self.controller.connected else "connect"), command=self.toggle_controller)
        self.ctl_btn.pack(side=self.S, padx=4)
        self.ctl_state = ttk.Label(row, text=t("connected" if self.controller.connected else "disconnected"),
                                   foreground="#1a7f37" if self.controller.connected else "#a33")
        self.ctl_state.pack(side=self.S, padx=4)
        row = ttk.Frame(ctl)
        row.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(row, text=t("speed")).pack(side=self.S)
        sc = ttk.Scale(row, from_=0, to=255, variable=self.speed_var, orient=tk.HORIZONTAL, length=160,
                       command=lambda v: self.speed_lbl.config(text=str(int(float(v)))))
        sc.pack(side=self.S, padx=4)
        sc.bind("<ButtonRelease-1>", lambda e: self.ctl_send(f"S {int(self.speed_var.get())}"))
        self.speed_lbl = ttk.Label(row, text=str(self.speed_var.get()), width=4)
        self.speed_lbl.pack(side=self.S)
        row = ttk.Frame(ctl)
        row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(row, text=t("btn_auto"), command=lambda: self.ctl_send("M 1")).pack(side=self.S, padx=2)
        ttk.Button(row, text=t("btn_manual"), command=lambda: self.ctl_send("M 0")).pack(side=self.S, padx=2)
        ttk.Button(row, text=t("btn_line"), command=lambda: self.ctl_send("G")).pack(side=self.S, padx=2)
        ttk.Button(row, text=t("btn_calib"), command=lambda: self.ctl_send("C")).pack(side=self.S, padx=2)
        row = ttk.Frame(ctl)
        row.pack(fill=tk.X, pady=(4, 0))
        e = ttk.Entry(row, textvariable=self.cmd_var)
        e.pack(side=self.S, fill=tk.X, expand=True)
        e.bind("<Return>", lambda ev: self._send_cmd_entry())
        ttk.Button(row, text=t("send"), command=self._send_cmd_entry).pack(side=self.S, padx=4)
        self.keys_lbl = ttk.Label(ctl, text=t("keys"), foreground="#555", anchor=self.A,
                                  justify=tk.RIGHT if rtl else tk.LEFT)
        self.keys_lbl.pack(fill=tk.X, pady=(4, 0))
        self.telemetry_lbl = ttk.Label(ctl, text=self._telemetry_text(), font=mono, anchor=self.A)
        self.telemetry_lbl.pack(fill=tk.X)

        nb = ttk.Notebook(right)
        nb.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        # serial
        ser = ttk.Frame(nb, padding=4)
        self.serial_text = tk.Text(ser, height=10, font=(MONO, MONO_SIZE), wrap=tk.CHAR, background="#fbfbfb",
                                   foreground="#111", insertbackground="#111")
        sb = ttk.Scrollbar(ser, command=self.serial_text.yview)
        self.serial_text.configure(yscrollcommand=sb.set)
        row = ttk.Frame(ser)
        row.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 0))
        sb.pack(side=self.E, fill=tk.Y)
        self.serial_text.pack(fill=tk.BOTH, expand=True)
        se = ttk.Entry(row, textvariable=self.serial_in)
        se.pack(side=self.S, fill=tk.X, expand=True)
        se.bind("<Return>", lambda ev: self._send_serial())
        if self.eol_var.get() not in ("\\n", "\\r\\n"):
            self.eol_var.set(t("eol_none"))
        ttk.Combobox(row, textvariable=self.eol_var, values=["\\n", "\\r\\n", t("eol_none")], width=7,
                     state="readonly").pack(side=self.S, padx=4)
        ttk.Button(row, text=t("send"), command=self._send_serial).pack(side=self.S)
        ttk.Button(row, text=t("clear"), command=lambda: self.serial_text.delete("1.0", tk.END)).pack(
            side=self.S, padx=4)
        # serial plotter
        self.plot_views: list[PlotView] = []
        plot_tab = PlotView(nb, self.plot_data, on_detach=self.open_plot_window)
        plot_tab.configure(padding=4)
        self.plot_views.append(plot_tab)
        # pins
        pins = ttk.Frame(nb, padding=4)
        self.pin_tree = ttk.Treeview(pins, columns=("pin", "mode", "value"), show="headings", height=10,
                                     displaycolumns=("value", "mode", "pin") if rtl else "#all")
        for col, txt, w, stretch in (("pin", t("pin"), 110, False), ("mode", t("pin_mode"), 90, False),
                                     ("value", t("pin_value"), 300, True)):
            self.pin_tree.heading(col, text=txt, anchor=self.A)
            w = max(w, tkfont.nametofont("TkHeadingFont").measure(txt) + 24)
            self.pin_tree.column(col, width=w, anchor=self.A, stretch=stretch)
        self.pin_tree.pack(fill=tk.BOTH, expand=True)
        self.pin_rows: dict[int, str] = {}
        # log
        logf = ttk.Frame(nb, padding=4)
        self.log_text = tk.Text(logf, height=10, font=mono, wrap=tk.WORD, background="#fbfbfb",
                                foreground="#111", insertbackground="#111")
        lsb = ttk.Scrollbar(logf, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=lsb.set)
        lsb.pack(side=self.E, fill=tk.Y)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        self.serial_text.tag_configure("note", font=mono)  # lines written by the emulator itself
        self.log_text.tag_configure("err", foreground="#b00020")
        self.notebook = nb
        self._tabs = [ser, plot_tab, pins, logf]  # in reading order
        named = list(zip(self._tabs, (t("tab_serial"), t("tab_plot"), t("tab_pins"), t("tab_log"))))
        for frame, title in reversed(named) if rtl else named:
            nb.add(frame, text=title)
        nb.select(ser)
        self.log_tab = logf
        self._update_sketch_label()
        self._update_hint()
        # wrap long labels to the width of the panel (works with any DPI scaling)
        for lbl in (self.sketch_label, self.status, self.keys_lbl, self.telemetry_lbl):
            lbl.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(50, e.width - 4)))

    def _update_sketch_label(self):
        self.sketch_label.config(text=self.sketch_dir or t("no_folder"))

    def _update_hint(self):
        self.hint.config(text=t("hint_" + self.mode.get()))

    def _telemetry_text(self) -> str:
        return t("telemetry", v=self.telemetry or "—")

    # -------------------------------------------------------------- transforms
    def _view(self):
        cw = max(1, self.canvas.winfo_width())
        ch = max(1, self.canvas.winfo_height())
        m = 16
        s = min((cw - 2 * m) / self.world.width, (ch - 2 * m) / self.world.height)
        s = max(s, 0.1)
        ox = (cw - self.world.width * s) / 2
        oy = (ch - self.world.height * s) / 2
        return s, ox, oy

    def w2s(self, x, y):
        s, ox, oy = self._view()
        return ox + x * s, oy + (self.world.height - y) * s

    def s2w(self, sx, sy):
        s, ox, oy = self._view()
        return (sx - ox) / s, self.world.height - (sy - oy) / s

    # ----------------------------------------------------------------- render
    def _invalidate_static(self):
        self.static_version = -1

    def _draw_static(self):
        c = self.canvas
        c.delete("static")
        w = self.world
        x0, y0 = self.w2s(0, w.height)
        x1, y1 = self.w2s(w.width, 0)
        c.create_rectangle(x0, y0, x1, y1, fill=COL_FLOOR, outline=COL_WALL if w.walls else "#aaa",
                           width=4 if w.walls else 1, tags="static")
        s, _, _ = self._view()
        step = 10
        for gx in range(step, int(w.width), step):
            a, b = self.w2s(gx, 0), self.w2s(gx, w.height)
            c.create_line(a[0], a[1], b[0], b[1], fill=COL_GRID if gx % 50 else "#d6cfbf", tags="static")
        for gy in range(step, int(w.height), step):
            a, b = self.w2s(0, gy), self.w2s(w.width, gy)
            c.create_line(a[0], a[1], b[0], b[1], fill=COL_GRID if gy % 50 else "#d6cfbf", tags="static")
        lw = max(1.0, w.line_width * s)
        for ln in w.lines:
            pts = ln.get("points", [])
            if len(pts) < 2:
                continue
            seq = pts + ([pts[0]] if ln.get("closed") and len(pts) > 2 else [])
            flat = [v for p in seq for v in self.w2s(*p)]
            c.create_line(*flat, fill=COL_LINE, width=lw, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags="static")
        for o in w.obstacles:
            if o.get("type") == "rect":
                a = self.w2s(o["x"], o["y"] + o["h"])
                b = self.w2s(o["x"] + o["w"], o["y"])
                c.create_rectangle(*a, *b, fill=COL_OBST, outline="#5e5145", width=2, tags="static")
            elif o.get("type") == "circle":
                a = self.w2s(o["x"] - o["r"], o["y"] + o["r"])
                b = self.w2s(o["x"] + o["r"], o["y"] - o["r"])
                c.create_oval(*a, *b, fill=COL_OBST, outline="#5e5145", width=2, tags="static")
        st = w.start
        sx, sy = self.w2s(st["x"], st["y"])
        h = math.radians(st.get("heading_deg", 0))
        ex, ey = self.w2s(st["x"] + 8 * math.cos(h), st["y"] + 8 * math.sin(h))
        c.create_line(sx, sy, ex, ey, arrow=tk.LAST, fill="#2a9d55", width=2, dash=(3, 2), tags="static")
        c.create_text(x0 + 6, y1 - 4, anchor=tk.SW, fill="#777", tags="static",
                      text=t("field", w=f"{w.width:.0f}", h=f"{w.height:.0f}"))
        c.tag_lower("static")
        self.static_version = w.version

    def _render_tick(self):
        try:
            if self.static_version != self.world.version:
                self._draw_static()
            self._draw_dynamic()
        finally:
            self.root.after(33, self._render_tick)

    def _draw_dynamic(self):
        c = self.canvas
        c.delete("dyn")
        rb = self.robot
        s, _, _ = self._view()
        with self.lock:
            trail = rb.trail[-1500:] if self.show_trail.get() else []
            corners = rb.corners()
            pose = (rb.x, rb.y, rb.theta)
            wheels = dict(rb.wheel_speed)
            ir_vals = list(rb.ir_values)
            dist = rb.us_distance
            bumped = rb.bumped
        if len(trail) >= 2:
            flat = [v for p in trail for v in self.w2s(*p)]
            c.create_line(*flat, fill="#e07b39", width=1.5, tags="dyn")

        # ultrasound beam
        if rb.us:
            u = rb.us
            ox, oy = rb.to_world(u["x_cm"], u["y_cm"])
            rng = dist if dist is not None else u["max_range_cm"]
            hb = math.radians(u["beam_deg"]) / 2
            pts = [self.w2s(ox, oy)]
            for a in (-hb, 0, hb):
                pts.append(self.w2s(ox + rng * math.cos(pose[2] + a), oy + rng * math.sin(pose[2] + a)))
            col = "#d1495b" if dist is not None else "#9fb8c9"
            c.create_line(*pts[0], *pts[1], fill=col, dash=(2, 3), tags="dyn")
            c.create_line(*pts[0], *pts[3], fill=col, dash=(2, 3), tags="dyn")
            if dist is not None:
                c.create_oval(pts[2][0] - 3, pts[2][1] - 3, pts[2][0] + 3, pts[2][1] + 3, fill=col, outline="",
                              tags="dyn")

        # body
        flat = [v for p in corners for v in self.w2s(*p)]
        c.create_polygon(*flat, fill=COL_ROBOT, outline=COL_ROBOT_BUMP if bumped else "#173653",
                         width=3 if bumped else 2, tags="dyn")
        # wheels
        hl, hw = rb.cfg["length_cm"] / 2, rb.cfg["width_cm"] / 2
        wl, ww = min(6.5, hl * 0.7), 2.6
        centers = {"FL": (hl - wl / 2, hw + ww / 2 - 0.3), "FR": (hl - wl / 2, -hw - ww / 2 + 0.3),
                   "BL": (-hl + wl / 2, hw + ww / 2 - 0.3), "BR": (-hl + wl / 2, -hw - ww / 2 + 0.3)}
        vmax = max(1.0, float(rb.cfg["max_wheel_speed_cm_s"]))
        for name, (cx, cy) in centers.items():
            v = wheels[name]
            k = min(1.0, abs(v) / vmax)
            if abs(v) < 0.3:
                col = "#3a3a3a"
            elif v > 0:
                col = _mix("#3a3a3a", "#27ae60", 0.35 + 0.65 * k)
            else:
                col = _mix("#3a3a3a", "#e74c3c", 0.35 + 0.65 * k)
            quad = [rb.to_world(cx + dx, cy + dy) for dx, dy in
                    ((wl / 2, ww / 2), (wl / 2, -ww / 2), (-wl / 2, -ww / 2), (-wl / 2, ww / 2))]
            c.create_polygon(*[v2 for p in quad for v2 in self.w2s(*p)], fill=col, outline="#111", tags="dyn")
            # direction arrow on the wheel
            if abs(v) >= 0.3:
                sgn = 1 if v > 0 else -1
                a = self.w2s(*rb.to_world(cx - sgn * wl * 0.3, cy))
                b = self.w2s(*rb.to_world(cx + sgn * wl * 0.3, cy))
                c.create_line(*a, *b, arrow=tk.LAST, fill="white", width=1, tags="dyn")
        # heading marker
        tip = self.w2s(*rb.to_world(hl - 1, 0))
        base1 = self.w2s(*rb.to_world(hl - 5, 3))
        base2 = self.w2s(*rb.to_world(hl - 5, -3))
        c.create_polygon(*tip, *base1, *base2, fill="#f4d35e", outline="", tags="dyn")
        # IR sensors
        rr = max(3, 0.9 * s)
        for sdef, (dig, ana) in zip(rb.ir, ir_vals):
            px, py = self.w2s(*rb.to_world(sdef["x_cm"], sdef["y_cm"]))
            lo, hi = float(rb.cfg["ir_model"]["white"]), float(rb.cfg["ir_model"]["black"])
            g = int(255 * (1 - min(1.0, max(0.0, (ana - lo) / ((hi - lo) or 1.0)))))
            fill = f"#{g:02x}{g:02x}{g:02x}"
            c.create_oval(px - rr, py - rr, px + rr, py + rr, fill=fill,
                          outline="#ff3b30" if dig else "#2ecc71", width=2, tags="dyn")
        # ultrasonic sensor body
        if rb.us:
            px, py = self.w2s(*rb.to_world(rb.us["x_cm"], rb.us["y_cm"]))
            c.create_rectangle(px - 3, py - 3, px + 3, py + 3, fill="#c0c0c0", outline="#333", tags="dyn")

        # editor drafts
        if self.draft_line:
            flat = [v for p in self.draft_line for v in self.w2s(*p)]
            if len(flat) >= 4:
                c.create_line(*flat, fill="#1f6feb", width=max(1.0, self.world.line_width * s), tags="dyn")
            for p in self.draft_line:
                x, y = self.w2s(*p)
                c.create_oval(x - 3, y - 3, x + 3, y + 3, outline="#1f6feb", tags="dyn")
        if self.rubber:
            kind, (ax, ay), (bx, by) = self.rubber
            if kind == "rect":
                c.create_rectangle(*self.w2s(ax, ay), *self.w2s(bx, by), outline="#1f6feb", dash=(4, 2), tags="dyn")
            else:
                r = math.hypot(bx - ax, by - ay)
                c.create_oval(*self.w2s(ax - r, ay + r), *self.w2s(ax + r, ay - r), outline="#1f6feb",
                              dash=(4, 2), tags="dyn")

    # ---------------------------------------------------------------- physics
    def _physics_loop(self):
        last = time.perf_counter()
        while not self._physics_stop:
            time.sleep(0.004)
            now = time.perf_counter()
            dt = min(0.05, now - last)
            last = now
            with self.lock:
                if self.paused or self.drag is not None:
                    continue
                link = self.link
                shm = link.shm if (link is not None and link.alive()) else None
                try:
                    self.robot.step(dt, shm)
                except Exception as e:  # never let the physics thread die
                    self.log(f"physics error: {e!r}")
                    time.sleep(0.5)

    # ------------------------------------------------------------- periodic UI
    def _events_tick(self):
        try:
            serial_chunks = []
            while True:
                try:
                    kind, data = self.events.get_nowait()
                except queue.Empty:
                    break
                if kind == "log":
                    self._append_log(data)
                elif kind == "log_err":
                    self._append_log(data, err=True)
                elif kind == "built":
                    self._on_built(data)
                elif kind == "build_failed":
                    self.building = False
                    self.run_btn.state(["!disabled"])
                    self._set_status("st_build_failed", "#b00020")
                    self._append_log(data, err=True)
                    self.notebook.select(self.log_tab)
                elif kind == "ctl_state":
                    self.ctl_state.config(text=t("connected" if data else "disconnected"),
                                          foreground="#1a7f37" if data else "#a33")
                    self.ctl_btn.config(text=t("disconnect" if data else "connect"))
                elif kind == "ctl_line":
                    if data.startswith("T "):
                        self.telemetry = data
                        self.telemetry_lbl.config(text=self._telemetry_text())
            link = self.link
            if link is not None:
                while True:
                    try:
                        kind, text = link.output.get_nowait()
                    except queue.Empty:
                        break
                    if kind == "serial":
                        serial_chunks.append(text)
                    elif kind == "emu":
                        # only complete lines go to the log; keep the tail for later
                        self._emu_buf += text.replace("\r", "")
                        *done, self._emu_buf = self._emu_buf.split("\n")
                        for line in done:
                            self._append_log(line)
                    elif kind == "exit":
                        code = link.proc.poll()
                        if link is self.link and code is not None:
                            self._set_status("st_exited", "#b00020", code=code)
            if serial_chunks:
                text = "".join(serial_chunks)
                self.plot_data.feed_text(text)  # the plot gets every line
                text = text.replace("\r\n", "\n").replace("\r", "")
                # A sketch printing every loop() sends hundreds of KB/s; a Text
                # widget cannot keep up and the whole window would freeze. Show
                # only the newest part and say how much was skipped.
                limit = 6000
                if len(text) > limit:
                    cut = text.find("\n", len(text) - limit)
                    cut = len(text) - limit if cut < 0 else cut + 1
                    skipped = text.count("\n", 0, cut)
                    text = text[cut:]
                    self.serial_text.insert(tk.END, t("skipped", n=skipped) + "\n", ("note",))
                self.serial_text.insert(tk.END, text)
                if int(self.serial_text.index("end-1c").split(".")[0]) > 3000:
                    self.serial_text.delete("1.0", "1000.0")
                self.serial_text.see(tk.END)
            for view in self.plot_views:
                view.redraw()  # cheap when nothing changed or the view is hidden
        finally:
            self.root.after(50, self._events_tick)

    def open_plot_window(self):
        """Arduino-style plotter in its own resizable window."""
        top = tk.Toplevel(self.root)
        top.title("Serial Plotter")
        top.geometry("900x500")
        self.plot_windows.append(top)
        self._fill_plot_window(top)

        def closed():
            self.plot_windows.remove(top)
            self.plot_views.remove(top.view)
            top.destroy()

        top.protocol("WM_DELETE_WINDOW", closed)

    def _fill_plot_window(self, top):
        old = getattr(top, "view", None)
        view = PlotView(top, self.plot_data)
        if old is not None:  # language switch
            view.window.set(old.window.get())
            old.destroy()
        view.configure(padding=6)
        view.pack(fill=tk.BOTH, expand=True)
        top.view = view
        self.plot_views.append(view)

    def _append_log(self, text: str, err: bool = False):
        self._log_lines = self._log_lines[-2000:] + [(text, err)]  # to refill after a language switch
        self.log_text.insert(tk.END, text + "\n", ("err",) if err else ())
        self.log_text.see(tk.END)

    def _info_tick(self):
        try:
            rb = self.robot
            ws = rb.wheel_speed
            vals = {"pose": f"x={rb.x:.1f}  y={rb.y:.1f}",
                    "heading": f"{math.degrees(rb.theta):.1f}°" + (f"   {t('ri_bump')}" if rb.bumped else ""),
                    "w1": f"FL={ws['FL']:+5.1f}  FR={ws['FR']:+5.1f}",
                    "w2": f"BL={ws['BL']:+5.1f}  BR={ws['BR']:+5.1f}"}
            for i, (dig, ana) in enumerate(rb.ir_values):
                vals[f"ir{i}"] = f"D={dig}  A={ana}"
            if rb.us:
                d = rb.us_distance
                vals["us"] = t("no_echo") if d is None else f"{d:.1f}"
            for key, lbl in self.info_vals.items():
                lbl.config(text=vals[key])

            link = self.link
            if link is not None and link.alive():
                shm = link.shm
                loops, now = shm.loop_count, time.perf_counter()
                l0, t0 = self._last_loops
                if now > t0 and loops >= l0:
                    self.loop_rate = (loops - l0) / (now - t0)
                self._last_loops = (loops, now)
                state = {0: t("state_starting"), 1: "setup()", 2: "loop()"}.get(shm.state, "?") + ("\u200e" if is_rtl() else "")  # keeps "loop()" intact
                line = t("st_paused" if self.paused else "st_running", state=state)
                rate = t("loops", rate=f"{self.loop_rate:,.0f}".replace(",", " "))
                self.status.config(foreground="#a66b00" if self.paused else "#1a7f37",
                                   text=embed(f"{line}   millis={shm.sketch_ms}   {rate}"))
                self._update_pins(shm)
        finally:
            self.root.after(250, self._info_tick)

    def _update_pins(self, shm):
        for pin in range(NUM_PINS):
            mode = shm.pin_mode[pin]
            driven = shm.in_driven[pin]
            servo = shm.servo_us[pin]
            if mode == MODE_UNSET and not driven and not servo:
                continue
            name = f"{pin}" + (f" ({PIN_LABELS[pin]})" if pin in PIN_LABELS else "")
            if mode == 1:
                lvl = shm.out_level[pin]
                if servo:
                    val = f"servo {servo} {t('us_unit')}"
                elif 0.0 < lvl < 1.0:
                    val = f"PWM {lvl * 100:5.1f}%  (≈{round(lvl * 255)}/255)"
                else:
                    val = "HIGH" if lvl >= 0.5 else "LOW"
            else:
                parts = []
                if driven:
                    parts.append(f"{t('digital')}={shm.in_digital[pin]}  {t('analog')}={shm.in_analog[pin]}")
                    if shm.in_pulse_us[pin]:
                        parts.append(f"{t('echo')}={shm.in_pulse_us[pin]} {t('us_unit')}")
                else:
                    parts.append(t("not_connected"))
                val = "   ".join(parts)
            # analogRead() needs no pinMode(), so such pins have no mode set
            mode_txt = t("adc") if mode == MODE_UNSET and driven else MODE_NAMES.get(mode, str(mode))
            values = (name, mode_txt, val)
            if pin in self.pin_rows:
                self.pin_tree.item(self.pin_rows[pin], values=values)
            else:
                # keep rows sorted by pin number
                index = sum(1 for p in self.pin_rows if p < pin)
                self.pin_rows[pin] = self.pin_tree.insert("", index, values=values)

    def _watch_tick(self):
        try:
            if self.watch_var.get() and self.sketch_dir and not self.building and self.last_exe is not None:
                changed = False
                d = Path(self.sketch_dir)
                current = builder.watched_files(d)
                if self.watch_mtimes and current != self.watch_mtimes:
                    changed = True
                self.watch_mtimes = current
                if changed:
                    self.log(t("log_changed"))
                    self.build_and_run()
        except OSError:
            pass
        finally:
            self.root.after(1000, self._watch_tick)

    # ---------------------------------------------------------------- sketch
    def choose_sketch(self):
        d = filedialog.askdirectory(title=t("dlg_folder"), initialdir=self.sketch_dir or str(Path.home()))
        if d:
            self.sketch_dir = d
            self.watch_mtimes = {}
            self._update_sketch_label()
            self.save_state()
            self.build_and_run()

    def build_and_run(self):
        if self.building:
            return
        if not self.sketch_dir:
            self.choose_sketch()
            return
        self.building = True
        self.run_btn.state(["disabled"])
        self._set_status("st_building", "#444")
        self.log("—" * 40)
        self.log(t("log_build", path=self.sketch_dir))
        sketch, cfg = self.sketch_dir, dict(self.cfg)

        def work():
            t0 = time.perf_counter()
            try:
                exe = builder.build(sketch, cfg, log=self.log)
                self.events.put(("built", (exe, time.perf_counter() - t0)))
            except builder.BuildError as e:
                self.events.put(("build_failed", str(e)))
            except Exception as e:  # unexpected
                self.events.put(("build_failed", f"{type(e).__name__}: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _on_built(self, data):
        exe, secs = data
        self.building = False
        self.run_btn.state(["!disabled"])
        self.log(t("log_done", s=f"{secs:.1f}"))
        self.last_exe = exe
        d = Path(self.sketch_dir)
        self.watch_mtimes = builder.watched_files(d)
        self.start_sketch(exe)

    def start_sketch(self, exe: Path):
        self.stop_sketch(quiet=True)
        if self.reset_pose_var.get():
            with self.lock:
                self.robot.reset_pose()
        net = self.cfg.get("network", {})
        env = {"EMU_BIND": net.get("bind", "127.0.0.1"),
               "EMU_LOCAL_IP": net.get("local_ip", "127.0.0.1"),
               "EMU_MAX_LOOP_HZ": str(self.cfg.get("max_loop_hz", 20000))}
        self.serial_text.insert(tk.END, f"\n—— {t('sketch_start')} ——\n", ("note",))
        self.plot_data.clear()
        try:
            link = SketchProcess(exe, env)
        except OSError as e:
            messagebox.showerror(t("dlg_launch"), t("err_launch", e=e))
            return
        if self.paused:
            link.set_paused(True)
        with self.lock:
            self.link = link
        self.pin_tree.delete(*self.pin_tree.get_children())
        self.pin_rows.clear()
        self._last_loops = (0, time.perf_counter())
        if self.controller.connected:
            self.controller.disconnect()
        if self.cfg.get("auto_connect_controller", False):
            self.root.after(5000, self._try_auto_connect)

    def _try_auto_connect(self):
        if self.link and self.link.alive() and not self.controller.connected:
            self.toggle_controller()

    def restart_sketch(self):
        if self.last_exe and self.last_exe.exists():
            self.start_sketch(self.last_exe)
        else:
            self.build_and_run()

    def stop_sketch(self, quiet: bool = False):
        with self.lock:
            link, self.link = self.link, None
        if link is not None:
            link.close()
            if not quiet:
                self._set_status("st_stopped", "#444")
        with self.lock:
            for w in WHEELS:
                self.robot.wheel_cmd[w] = 0.0

    def toggle_pause(self):
        self.paused = not self.paused
        if self.link:
            self.link.set_paused(self.paused)
        self.pause_btn.config(text=t("resume" if self.paused else "pause"))

    def reset_robot(self):
        with self.lock:
            self.robot.reset_pose()

    def _send_serial(self):
        text = self.serial_in.get()
        eol = {"\\n": "\n", "\\r\\n": "\r\n"}.get(self.eol_var.get(), "")
        if self.link:
            self.link.send_serial(text + eol)
        self.serial_in.set("")

    # ------------------------------------------------------------ controller
    def toggle_controller(self):
        if self.controller.connected:
            self.controller.disconnect()
            return
        try:
            self.controller.connect(self.host_var.get().strip(), int(self.port_var.get()))
        except (OSError, ValueError) as e:
            messagebox.showwarning(t("dlg_controller"), t("err_connect", e=e))

    def ctl_send(self, cmd: str):
        if self.controller.connected:
            self.controller.send(cmd)

    def _send_cmd_entry(self):
        cmd = self.cmd_var.get().strip()
        if cmd:
            self.ctl_send(cmd)
            self.cmd_var.set("")

    def _typing(self) -> bool:
        w = self.root.focus_get()
        return isinstance(w, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox))

    def on_key(self, e):
        key = key_name(e)
        if self._typing() or not self.controller.connected:
            return
        if key == "space":
            self.keys_down.clear()
            self.ctl_send("X")
            return
        cmd = KEY_CMDS.get(key)
        if cmd and key not in self.keys_down:
            self.keys_down.add(key)
            self.ctl_send(cmd)

    def on_key_release(self, e):
        key = key_name(e)
        if key not in self.keys_down:
            return
        self.keys_down.discard(key)
        if not self.controller.connected:
            return
        if self.keys_down:
            self.ctl_send(KEY_CMDS[next(iter(self.keys_down))])
        else:
            self.ctl_send("X")

    # ---------------------------------------------------------------- editing
    def _cancel_draft(self):
        self.draft_line = []
        self.rubber = None
        self._update_hint()

    def on_motion(self, e):
        x, y = self.s2w(e.x, e.y)
        if 0 <= x <= self.world.width and 0 <= y <= self.world.height:
            self.hint.config(text=embed(f"({x:.1f}, {y:.1f}) {t('cm')}   —   " + t("hint_" + self.mode.get())))

    def on_press(self, e):
        self.canvas.focus_set()
        x, y = self.s2w(e.x, e.y)
        mode = self.mode.get()
        if mode in ("robot", "rect", "circle") and self.robot.contains(x, y):
            with self.lock:
                self.drag = ("move", x - self.robot.x, y - self.robot.y)
            return
        if mode == "robot":
            with self.lock:
                self.drag = ("move", 0.0, 0.0)
                self.robot.x, self.robot.y = x, y
        elif mode == "line":
            self.draft_line.append([round(x, 1), round(y, 1)])
        elif mode in ("rect", "circle"):
            self.rubber = (mode, (x, y), (x, y))
        elif mode == "erase":
            self.erase_at(x, y)

    def on_drag(self, e):
        x, y = self.s2w(e.x, e.y)
        if self.drag and self.drag[0] == "move":
            _, dx, dy = self.drag
            with self.lock:
                self.robot.x, self.robot.y = x - dx, y - dy
        elif self.rubber:
            self.rubber = (self.rubber[0], self.rubber[1], (x, y))

    def on_release(self, e):
        if self.drag:
            with self.lock:
                self.drag = None
            return
        if self.rubber:
            kind, (ax, ay), (bx, by) = self.rubber
            self.rubber = None
            with self.lock:
                if kind == "rect" and abs(bx - ax) > 1 and abs(by - ay) > 1:
                    self.world.obstacles.append({"type": "rect", "x": round(min(ax, bx), 1),
                                                 "y": round(min(ay, by), 1), "w": round(abs(bx - ax), 1),
                                                 "h": round(abs(by - ay), 1)})
                elif kind == "circle" and math.hypot(bx - ax, by - ay) > 1:
                    self.world.obstacles.append({"type": "circle", "x": round(ax, 1), "y": round(ay, 1),
                                                 "r": round(math.hypot(bx - ax, by - ay), 1)})
                self.world.touch()

    def on_right_press(self, e):
        if self.mode.get() == "line":
            self.finish_line()
            return
        with self.lock:
            self.drag = ("rotate",)
        self.on_right_drag(e)

    def on_right_drag(self, e):
        if self.drag and self.drag[0] == "rotate":
            x, y = self.s2w(e.x, e.y)
            with self.lock:
                if math.hypot(x - self.robot.x, y - self.robot.y) > 2:
                    self.robot.theta = math.atan2(y - self.robot.y, x - self.robot.x)

    def on_wheel(self, e):
        if e.delta:
            self.turn_robot(5 if e.delta > 0 else -5)

    def turn_robot(self, degrees: float):
        with self.lock:
            self.robot.theta += math.radians(degrees)

    def finish_line(self):
        pts = self.draft_line
        # a double click adds the same point twice
        dedup = [p for i, p in enumerate(pts) if i == 0 or math.hypot(p[0] - pts[i - 1][0], p[1] - pts[i - 1][1]) > 0.5]
        self.draft_line = []
        if len(dedup) < 2:
            return
        closed = len(dedup) >= 3 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) < 5
        if closed:
            dedup = dedup[:-1]
        with self.lock:
            self.world.lines.append({"points": dedup, "closed": closed})
            self.world.touch()

    def erase_at(self, x, y):
        with self.lock:
            for o in reversed(self.world.obstacles):
                if o["type"] == "rect" and o["x"] <= x <= o["x"] + o["w"] and o["y"] <= y <= o["y"] + o["h"]:
                    self.world.obstacles.remove(o)
                    self.world.touch()
                    return
                if o["type"] == "circle" and math.hypot(x - o["x"], y - o["y"]) <= o["r"]:
                    self.world.obstacles.remove(o)
                    self.world.touch()
                    return
            import numpy as np
            from .sim import point_segment_distance
            for ln in reversed(self.world.lines):
                pts = ln["points"]
                seq = pts + ([pts[0]] if ln.get("closed") and len(pts) > 2 else [])
                if len(seq) < 2:
                    continue
                a = np.array(seq[:-1], dtype=float)
                b = np.array(seq[1:], dtype=float)
                if point_segment_distance(np.array([x, y]), a, b) < 3:
                    self.world.lines.remove(ln)
                    self.world.touch()
                    return

    # worlds in the worlds folder are listed by file name; any other file shows its full path
    def _world_label(self, path) -> str:
        p = Path(path)
        return p.stem if p.parent.resolve() == WORLDS.resolve() else str(p)

    def _fill_world_list(self):
        self.world_combo["values"] = sorted(p.stem for p in WORLDS.glob("*.json"))

    def _on_world_chosen(self, _e=None):
        name = self.world_choice.get()
        path = WORLDS / f"{name}.json"
        if path.resolve() != Path(self.world_path).resolve():
            self.load_world_file(path)
        self.canvas.focus_set()

    def open_world(self):
        f = filedialog.askopenfilename(title=t("dlg_open"), initialdir=str(WORLDS),
                                       filetypes=[("World JSON", "*.json")])
        if f:
            self.load_world_file(f)

    def load_world_file(self, f):
        try:
            w = World.load(f)
        except (OSError, ValueError) as e:
            messagebox.showerror(t("dlg_world"), t("err_read", e=e))
            return
        with self.lock:
            self.world = w
            self.robot.world = w
            self.robot.reset_pose()
        self.world_path = Path(f)
        self.world_choice.set(self._world_label(f))
        self._invalidate_static()
        self.save_state()

    def save_world(self):
        f = filedialog.asksaveasfilename(title=t("dlg_save"), initialdir=str(WORLDS),
                                         defaultextension=".json", filetypes=[("World JSON", "*.json")])
        if f:
            with self.lock:
                self.world.save(f)
            self.world_path = Path(f)
            self.world_choice.set(self._world_label(f))
            self.save_state()

    def clear_world(self):
        if messagebox.askyesno(t("clear"), t("ask_clear")):
            with self.lock:
                self.world.lines.clear()
                self.world.obstacles.clear()
                self.world.touch()

    def set_start_here(self):
        with self.lock:
            self.world.start = {"x": round(self.robot.x, 1), "y": round(self.robot.y, 1),
                                "heading_deg": round(math.degrees(self.robot.theta), 1)}
            self.world.touch()

    # ------------------------------------------------------------------ close
    def on_close(self):
        self._physics_stop = True
        self.controller.disconnect()
        self.stop_sketch(quiet=True)
        try:
            self.save_state()
        except OSError:
            pass
        self.root.destroy()


def _mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def main():
    if FROZEN and os.name == "nt":
        # PyInstaller makes its own folder a DLL search path, and the compiler
        # we start would inherit it and load the wrong zlib1.dll.
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
