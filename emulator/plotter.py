"""Serial Plotter like the one in the Arduino IDE.

Every line printed to Serial is one step on the X axis. Values can be
  - plain numbers:      "12 34.5 -7"  or  "12,34.5,-7"  or tab separated
  - labelled:           "speed:120,error:-3"  or  "US raw: 189  IR L: 90 (0%)"
Fields are separated by commas, tabs, '|' or two+ spaces; plain text that is
not a number is ignored, so normal log lines do not create junk series.
"""
from __future__ import annotations

import math
import re
import time
import tkinter as tk
from collections import deque
from tkinter import font as tkfont
from tkinter import ttk

from .i18n import is_rtl, t
from .ui_platform import MONO, MONO_SIZE, SYMBOL

NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_FIELD_SPLIT = re.compile(r"\s*(?:,|\t|\||\s{2,})\s*")
_LABELED = re.compile(rf"^([^\s:\d+\-.][^:]{{0,29}}?)\s*[:=]\s*({NUM})(?![\w.:])")
_TOKEN_PAIR = re.compile(rf"^([^\s:\d+\-.][^\s:=]{{0,29}})[:=]({NUM})$")
_ONLY_NUMBERS =re.compile(rf"^(?:{NUM})(?:\s+{NUM})*$")

COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#8C564B", "#7F7F7F",
          "#BCBD22", "#17BECF", "#1F77B4", "#FF7F0E"]
MAX_SERIES = 12


def parse_line(line: str) -> list[tuple[str | None, float]]:
    """Returns [(label or None, value), ...] for one Serial line."""
    out: list[tuple[str | None, float]] = []
    line = line.strip()
    if not line:
        return out
    for field in _FIELD_SPLIT.split(line):
        if not field:
            continue
        tokens = field.split()
        pairs = [_TOKEN_PAIR.match(t) for t in tokens]
        if len(tokens) > 1 and all(pairs):  # "a:1 b:2" (single spaces)
            out.extend((p.group(1), float(p.group(2))) for p in pairs)
            continue
        m = _LABELED.match(field)
        if m:
            out.append((m.group(1).strip(), float(m.group(2))))
        elif _ONLY_NUMBERS.match(field):
            out.extend((None, float(v)) for v in field.split())
    return [(k, v) for k, v in out if math.isfinite(v)]


class PlotData:
    """All received samples, shared by every plot view."""

    def __init__(self, capacity: int = 50000):
        self.samples: deque[tuple[int, dict[str, float]]] = deque(maxlen=capacity)
        self.series: list[str] = []          # in order of appearance
        self.visible: dict[str, tk.BooleanVar] = {}
        self.index = 0
        self.version = 0
        self.paused = False
        self._partial = ""
        self.rate = 0.0                      # lines per second (plotted)
        self._rate_t0 = time.monotonic()
        self._rate_n = 0

    def feed_text(self, text: str):
        """Feed raw Serial output (may contain partial lines)."""
        self._partial += text.replace("\r", "")
        *lines, self._partial = self._partial.split("\n")
        if len(self._partial) > 4096:
            self._partial = ""
        for line in lines:
            self.add_line(line)

    def add_line(self, line: str):
        if self.paused:
            return
        values = parse_line(line)
        if not values:
            return
        row: dict[str, float] = {}
        unnamed = 0
        for label, v in values:
            if label is None:
                unnamed += 1
                label = f"value {unnamed}"
            if label in row:  # same label twice in one line: keep both
                k = 2
                while f"{label} ({k})" in row:
                    k += 1
                label = f"{label} ({k})"
            if label not in self.visible:
                if len(self.series) >= MAX_SERIES:
                    continue
                self.series.append(label)
                self.visible[label] = tk.BooleanVar(value=True)
            row[label] = v
        self.samples.append((self.index, row))
        self.index += 1
        self.version += 1
        self._rate_n += 1
        now = time.monotonic()
        if now - self._rate_t0 >= 1.0:
            self.rate = self._rate_n / (now - self._rate_t0)
            self._rate_t0, self._rate_n = now, 0

    def clear(self):
        self.samples.clear()
        self.series.clear()
        self.visible.clear()
        self.index = 0
        self.version += 1
        self.rate = 0.0
        self._rate_n = 0

    def color(self, label: str) -> str:
        return COLORS[self.series.index(label) % len(COLORS)] if label in self.series else "#000"


class PlotView(ttk.Frame):
    """Toolbar + legend + canvas. Several views can show the same PlotData."""

    def __init__(self, master, data: PlotData, on_detach=None):
        super().__init__(master)
        self.data = data
        self.window = tk.IntVar(value=200)
        self._drawn = (-1, -1, None)
        self._legend_series: list[str] = []

        side, end = (tk.RIGHT, tk.LEFT) if is_rtl() else (tk.LEFT, tk.RIGHT)
        bar = ttk.Frame(self)
        bar.pack(fill=tk.X, pady=(0, 4))
        self.pause_btn = ttk.Button(bar, text=t("resume" if data.paused else "pause"), command=self.toggle_pause)
        self.pause_btn.pack(side=side)
        ttk.Button(bar, text=t("clear"), command=self.clear).pack(side=side, padx=4)
        ttk.Label(bar, text=t("points")).pack(side=side, padx=(8, 2))
        cb = ttk.Combobox(bar, textvariable=self.window, values=[50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000],
                          width=6, state="readonly")
        cb.pack(side=side)
        cb.bind("<<ComboboxSelected>>", lambda e: self.redraw(force=True))
        if on_detach:
            ttk.Button(bar, text=t("detach"), command=on_detach).pack(side=end)
        self.rate_lbl = ttk.Label(self, foreground="#666")
        self.rate_lbl.pack(fill=tk.X)
        self.rate_lbl.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(50, e.width - 4)))
        self.legend = ttk.Frame(self)
        self.legend.pack(fill=tk.X)
        self.canvas = tk.Canvas(self, background="white", highlightthickness=1, highlightbackground="#ccc")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda e: self.redraw(force=True))
        self.empty_hint = (t("plot_hint") + "\n"
                           "Serial.print(\"left:\"); Serial.print(irLeftAnalog);\n"
                           "Serial.print(\",right:\"); Serial.println(irRightAnalog);")

    def _update_rate(self):
        rate = self.data.rate
        if rate < 1:
            self.rate_lbl.config(text="", foreground="#666")
            return
        span = self.window.get() / rate
        text = t("rate", rate=f"{rate:,.0f}".replace(",", " "), span=f"{span:.2g}")
        if span < 1:
            text += t("rate_hint")
        self.rate_lbl.config(text=text, foreground="#b35c00" if span < 1 else "#666")

    def toggle_pause(self):
        self.data.paused = not self.data.paused
        self.pause_btn.config(text=t("resume" if self.data.paused else "pause"))

    def clear(self):
        self.data.clear()
        self.redraw(force=True)

    def _sync_legend(self):
        if self._legend_series == self.data.series:
            return
        for w in self.legend.winfo_children():
            w.destroy()
        for label in self.data.series:
            f = tk.Frame(self.legend)
            f.pack(side=tk.LEFT, padx=(0, 10))
            tk.Label(f, text="■", fg=self.data.color(label), font=(SYMBOL, 12)).pack(side=tk.LEFT)
            ttk.Checkbutton(f, text=label, variable=self.data.visible[label],
                            command=lambda: self.redraw(force=True)).pack(side=tk.LEFT)
        self._legend_series = list(self.data.series)

    def redraw(self, force: bool = False):
        if not self.winfo_ismapped():
            return
        key = (self.data.version, self.window.get(), self.canvas.winfo_width())
        if not force and key == self._drawn:
            return
        self._drawn = key
        self._sync_legend()
        self._update_rate()
        c = self.canvas
        c.delete("all")
        W, H = c.winfo_width(), c.winfo_height()
        if W < 50 or H < 50:
            return
        n = max(2, int(self.window.get()))
        samples = list(self.data.samples)[-n:]
        shown = [s for s in self.data.series if self.data.visible[s].get()]
        if not samples or not shown:
            c.create_text(W / 2, H / 2, text=self.empty_hint, fill="#888", justify=tk.CENTER)
            return

        vals = [row[s] for _, row in samples for s in shown if s in row]
        if not vals:
            return
        lo, hi = min(vals), max(vals)
        if hi - lo < 1e-9:
            lo, hi = lo - 1, hi + 1
        pad = (hi - lo) * 0.08
        lo, hi = lo - pad, hi + pad
        ticks = _nice_ticks(lo, hi, max(3, H // 60))

        left, right, top, bottom = 64, 12, 10, 24
        pw, ph = W - left - right, H - top - bottom
        x0 = samples[0][0]
        span = max(1, n - 1)

        def sx(i):
            return left + (i - x0) / span * pw

        def sy(v):
            return top + (hi - v) / (hi - lo) * ph

        for tick in ticks:
            y = sy(tick)
            c.create_line(left, y, W - right, y, fill="#eee")
            c.create_text(left - 6, y, text=_fmt(tick), anchor=tk.E, fill="#555", font=(MONO, MONO_SIZE))
        if lo < 0 < hi:
            c.create_line(left, sy(0), W - right, sy(0), fill="#bbb")
        for tick in _nice_ticks(x0, x0 + span, max(3, pw // 110)):
            if tick != int(tick):
                continue
            x = sx(tick)
            c.create_line(x, top, x, top + ph, fill="#f4f4f4")
            c.create_text(x, top + ph + 4, text=str(int(tick)), fill="#777", font=(MONO, MONO_SIZE - 1),
                          anchor=tk.NE if x > left + pw - 20 else tk.N)
        c.create_rectangle(left, top, left + pw, top + ph, outline="#ccc")

        labels = []  # (y, x, text, colour) of the newest value of every series
        # more samples than pixels: draw min and max of every pixel column
        # (looks the same, but thousands of points stay fast)
        per_px = len(samples) / max(1, pw)
        for s in shown:
            col = self.data.color(s)
            if per_px > 2:
                self._poly(self._decimated(samples, s, per_px, sx, sy), col)
            else:
                seg: list[float] = []
                for i, row in samples:
                    if s in row:
                        seg += [sx(i), sy(row[s])]
                    elif seg:  # gap: this line did not contain the series
                        self._poly(seg, col)
                        seg = []
                self._poly(seg, col)
            last = next(((i, row[s]) for i, row in reversed(samples) if s in row), None)
            if last is not None:
                labels.append([sy(last[1]), sx(last[0]), _fmt(last[1]), col])
        # value labels next to the line ends, pushed apart so they do not overlap
        labels.sort()
        gap = tkfont.Font(font=(MONO, MONO_SIZE, "bold")).metrics("linespace")  # DPI-aware
        for k in range(1, len(labels)):
            labels[k][0] = max(labels[k][0], labels[k - 1][0] + gap)
        for y, x, text, col in labels:
            right_side = x > left + pw - 50
            c.create_text(x - 4 if right_side else x + 5, min(y, top + ph - 2), text=text, fill=col,
                          anchor=tk.E if right_side else tk.W, font=(MONO, MONO_SIZE, "bold"))

    @staticmethod
    def _decimated(samples, s, per_px, sx, sy) -> list[float]:
        out: list[float] = []
        x0 = samples[0][0]
        cur = None
        lo = hi = None
        lo_i = hi_i = 0
        for i, row in samples:
            v = row.get(s)
            if v is None:
                continue
            b = int((i - x0) / per_px)
            if b != cur:
                if cur is not None:
                    out += _minmax_pts(lo, lo_i, hi, hi_i, sx, sy)
                cur, lo, hi, lo_i, hi_i = b, v, v, i, i
            else:
                if v < lo:
                    lo, lo_i = v, i
                if v > hi:
                    hi, hi_i = v, i
        if cur is not None:
            out += _minmax_pts(lo, lo_i, hi, hi_i, sx, sy)
        return out

    def _poly(self, seg, col):
        if len(seg) >= 4:
            self.canvas.create_line(*seg, fill=col, width=2)
        elif len(seg) == 2:
            x, y = seg
            self.canvas.create_oval(x - 2, y - 2, x + 2, y + 2, fill=col, outline="")


def _minmax_pts(lo, lo_i, hi, hi_i, sx, sy) -> list[float]:
    if lo_i == hi_i:
        return [sx(lo_i), sy(lo)]
    first, second = ((lo_i, lo), (hi_i, hi)) if lo_i < hi_i else ((hi_i, hi), (lo_i, lo))
    return [sx(first[0]), sy(first[1]), sx(second[0]), sy(second[1])]


def _nice_ticks(lo: float, hi: float, count: int) -> list[float]:
    raw = (hi - lo) / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = math.ceil(lo / step) * step
    out = []
    v = start
    while v <= hi + 1e-9:
        out.append(round(v, 10))
        v += step
    return out


def _fmt(v: float) -> str:
    if abs(v) >= 1000 or v == int(v):
        return f"{v:.0f}"
    return f"{v:.2f}".rstrip("0").rstrip(".")
