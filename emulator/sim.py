"""World model and robot physics: mecanum drive, IR line sensors, ultrasound.

Coordinates are centimetres, x to the right, y up, heading in radians
(0 = facing +x, counter-clockwise positive). Robot frame: x forward, y left.
"""
from __future__ import annotations

import copy
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .sim_link import MODE_OUTPUT

PIN_ALIASES = {"A0": 14, "A1": 15, "A2": 16, "A3": 17, "A4": 18, "A5": 19, "LED_BUILTIN": 13}


def pin_number(p) -> int:
    if isinstance(p, int):
        return p
    s = str(p).strip().upper()
    if s in PIN_ALIASES:
        return PIN_ALIASES[s]
    return int(s)


# ---------------------------------------------------------------------------
#  World
# ---------------------------------------------------------------------------
@dataclass
class World:
    width: float = 300.0
    height: float = 200.0
    walls: bool = True
    line_width: float = 1.9
    lines: list = field(default_factory=list)       # [{"points": [[x,y],..], "closed": bool}]
    obstacles: list = field(default_factory=list)   # [{"type":"rect","x","y","w","h"} | {"type":"circle","x","y","r"}]
    start: dict = field(default_factory=lambda: {"x": 40.0, "y": 40.0, "heading_deg": 0.0})
    version: int = 0  # bumped on every edit, so caches can be refreshed

    @staticmethod
    def load(path: str | Path) -> "World":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        a = d.get("arena", {})
        return World(width=float(a.get("width_cm", 300)), height=float(a.get("height_cm", 200)),
                     walls=bool(a.get("walls", True)), line_width=float(d.get("line_width_cm", 1.9)),
                     lines=d.get("lines", []), obstacles=d.get("obstacles", []),
                     start=d.get("start", {"x": 40, "y": 40, "heading_deg": 0}))

    def to_json(self) -> dict:
        return {"arena": {"width_cm": self.width, "height_cm": self.height, "walls": self.walls},
                "line_width_cm": self.line_width, "start": self.start,
                "lines": self.lines, "obstacles": self.obstacles}

    def save(self, path: str | Path):
        Path(path).write_text(json.dumps(self.to_json(), indent=1), encoding="utf-8")

    def touch(self):
        self.version += 1

    # --- geometry caches -----------------------------------------------------
    def line_segments(self) -> tuple[np.ndarray, np.ndarray]:
        a, b = [], []
        for ln in self.lines:
            pts = ln.get("points", [])
            seq = pts + ([pts[0]] if ln.get("closed") and len(pts) > 2 else [])
            for p, q in zip(seq, seq[1:]):
                a.append(p)
                b.append(q)
        if not a:
            return np.zeros((0, 2)), np.zeros((0, 2))
        return np.array(a, dtype=float), np.array(b, dtype=float)

    def wall_segments(self) -> tuple[np.ndarray, np.ndarray]:
        a, b = [], []

        def poly(corners):
            for i in range(len(corners)):
                a.append(corners[i])
                b.append(corners[(i + 1) % len(corners)])

        if self.walls:
            poly([(0, 0), (self.width, 0), (self.width, self.height), (0, self.height)])
        for o in self.obstacles:
            if o.get("type") == "rect":
                x, y, w, h = o["x"], o["y"], o["w"], o["h"]
                poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
        if not a:
            return np.zeros((0, 2)), np.zeros((0, 2))
        return np.array(a, dtype=float), np.array(b, dtype=float)

    def circles(self) -> np.ndarray:
        c = [(o["x"], o["y"], o["r"]) for o in self.obstacles if o.get("type") == "circle"]
        return np.array(c, dtype=float) if c else np.zeros((0, 3))


def point_segment_distance(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    if len(a) == 0:
        return float("inf")
    ab = b - a
    ap = p - a
    denom = np.einsum("ij,ij->i", ab, ab)
    denom[denom == 0] = 1e-9
    t = np.clip(np.einsum("ij,ij->i", ap, ab) / denom, 0.0, 1.0)
    closest = a + ab * t[:, None]
    d = closest - p
    return float(np.sqrt(np.min(np.einsum("ij,ij->i", d, d))))


def ray_cast(origin: np.ndarray, direction: np.ndarray, seg_a: np.ndarray, seg_b: np.ndarray,
             circles: np.ndarray, max_dist: float) -> float:
    best = max_dist
    if len(seg_a):
        e = seg_b - seg_a
        denom = direction[0] * e[:, 1] - direction[1] * e[:, 0]
        ok = np.abs(denom) > 1e-12
        diff = seg_a - origin
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (diff[:, 0] * e[:, 1] - diff[:, 1] * e[:, 0]) / denom
            u = (diff[:, 0] * direction[1] - diff[:, 1] * direction[0]) / denom
        hit = ok & (t > 0) & (u >= 0) & (u <= 1)
        if np.any(hit):
            best = min(best, float(np.min(t[hit])))
    for cx, cy, r in circles:
        oc = origin - (cx, cy)
        bq = float(np.dot(oc, direction))
        cq = float(np.dot(oc, oc)) - r * r
        disc = bq * bq - cq
        if disc >= 0:
            t = -bq - math.sqrt(disc)
            if t > 0:
                best = min(best, t)
    return best


# ---------------------------------------------------------------------------
#  Robot
# ---------------------------------------------------------------------------
DEFAULT_ROBOT = {
    "length_cm": 20.0, "width_cm": 16.0,
    "wheelbase_cm": 13.0, "track_cm": 15.0,
    "drive": "mecanum",                 # "mecanum" or "differential"
    "max_wheel_speed_cm_s": 45.0,       # wheel surface speed at PWM 255
    "pwm_deadband": 30,                 # PWM below this does not turn the motor
    "motor_time_constant_s": 0.12,
    "motors": {
        "FL": {"pwm": 6, "dir": 5, "invert": False},
        "FR": {"pwm": 9, "dir": 10, "invert": False},
        "BL": {"pwm": "A4", "dir": "A5", "invert": False},
        "BR": {"pwm": 11, "dir": 12, "invert": False},
    },
    "ir_sensors": [
        {"name": "IR L", "x_cm": 9.0, "y_cm": 2.5, "digital_pin": "A0", "analog_pin": "A1"},
        {"name": "IR R", "x_cm": 9.0, "y_cm": -2.5, "digital_pin": "A2", "analog_pin": "A3"},
    ],
    "ir_model": {"white": 27, "black": 200, "noise": 2, "spot_radius_cm": 0.7,
                 "digital_threshold": 113, "digital_high_on_black": True},
    "ultrasonic": {"trig_pin": 0, "echo_pin": 1, "x_cm": 10.0, "y_cm": 0.0, "min_range_cm": 2.0,
                   "max_range_cm": 400.0, "beam_deg": 15.0, "noise_cm": 0.3},
}


def merged_robot_config(user: dict | None) -> dict:
    cfg = copy.deepcopy(DEFAULT_ROBOT)
    for k, v in (user or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict) and k != "motors":
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


WHEELS = ("FL", "FR", "BL", "BR")


class RobotSim:
    def __init__(self, cfg: dict, world: World):
        self.cfg = cfg
        self.world = world
        self.motors = {}
        for name in WHEELS:
            m = cfg["motors"][name]
            self.motors[name] = (pin_number(m["pwm"]), pin_number(m["dir"]), bool(m.get("invert", False)))
        self.ir = [dict(s, dpin=pin_number(s["digital_pin"]), apin=pin_number(s["analog_pin"]))
                   for s in cfg["ir_sensors"]]
        us = cfg.get("ultrasonic")
        self.us = dict(us, tpin=pin_number(us["trig_pin"]), epin=pin_number(us["echo_pin"])) if us else None

        self.wheel_speed = {w: 0.0 for w in WHEELS}   # cm/s, actual
        self.wheel_cmd = {w: 0.0 for w in WHEELS}     # cm/s, commanded
        self.ir_values = [(0, 0) for _ in self.ir]    # (digital, analog)
        self.us_distance = None                       # cm or None (no echo)
        self.bumped = False
        self.trail: list[tuple[float, float]] = []
        self._cache_key = None
        self._us_timer = 0.0
        self.reset_pose()

    # --- pose ---------------------------------------------------------------
    def reset_pose(self):
        s = self.world.start
        self.x, self.y = float(s.get("x", 40)), float(s.get("y", 40))
        self.theta = math.radians(float(s.get("heading_deg", 0)))
        for w in WHEELS:
            self.wheel_speed[w] = 0.0
        self.trail.clear()
        self._us_timer = 0.0  # measure again right away (new pose or new world)

    def to_world(self, lx: float, ly: float, x=None, y=None, th=None) -> tuple[float, float]:
        x = self.x if x is None else x
        y = self.y if y is None else y
        th = self.theta if th is None else th
        c, s = math.cos(th), math.sin(th)
        return x + lx * c - ly * s, y + lx * s + ly * c

    def corners(self, x=None, y=None, th=None):
        hl, hw = self.cfg["length_cm"] / 2, self.cfg["width_cm"] / 2
        return [self.to_world(px, py, x, y, th) for px, py in ((hl, hw), (hl, -hw), (-hl, -hw), (-hl, hw))]

    def contains(self, px: float, py: float) -> bool:
        dx, dy = px - self.x, py - self.y
        c, s = math.cos(-self.theta), math.sin(-self.theta)
        lx, ly = dx * c - dy * s, dx * s + dy * c
        return abs(lx) <= self.cfg["length_cm"] / 2 and abs(ly) <= self.cfg["width_cm"] / 2

    # --- collision --------------------------------------------------------------
    def collides(self, x: float, y: float, th: float) -> bool:
        poly = self.corners(x, y, th)
        w = self.world
        if w.walls:
            for px, py in poly:
                if px < 0 or py < 0 or px > w.width or py > w.height:
                    return True
        bx0 = min(px for px, _ in poly); bx1 = max(px for px, _ in poly)
        by0 = min(py for _, py in poly); by1 = max(py for _, py in poly)
        for o in w.obstacles:
            if o.get("type") == "rect":
                # bounding-box reject first: mazes have dozens of wall rectangles
                if o["x"] > bx1 or o["x"] + o["w"] < bx0 or o["y"] > by1 or o["y"] + o["h"] < by0:
                    continue
                rect = [(o["x"], o["y"]), (o["x"] + o["w"], o["y"]),
                        (o["x"] + o["w"], o["y"] + o["h"]), (o["x"], o["y"] + o["h"])]
                if _polys_overlap(poly, rect):
                    return True
            elif o.get("type") == "circle":
                r = o["r"]
                if o["x"] - r > bx1 or o["x"] + r < bx0 or o["y"] - r > by1 or o["y"] + r < by0:
                    continue
                if _poly_circle_overlap(poly, (o["x"], o["y"]), o["r"]):
                    return True
        return False

    # --- simulation step ------------------------------------------------------
    def read_motors(self, shm):
        c = self.cfg
        vmax = float(c["max_wheel_speed_cm_s"])
        dead = float(c["pwm_deadband"])
        for name, (ppin, dpin, inv) in self.motors.items():
            duty = float(shm.out_level[ppin]) if shm.pin_mode[ppin] == MODE_OUTPUT else 0.0
            pwm = duty * 255.0
            forward = (shm.out_level[dpin] >= 0.5) if shm.pin_mode[dpin] == MODE_OUTPUT else False
            if inv:
                forward = not forward
            mag = 0.0 if pwm <= dead else vmax * (pwm - dead) / (255.0 - dead)
            self.wheel_cmd[name] = mag if forward else -mag

    def step(self, dt: float, shm=None):
        if shm is not None:
            self.read_motors(shm)
        else:
            for w in WHEELS:
                self.wheel_cmd[w] = 0.0
        tau = max(1e-3, float(self.cfg["motor_time_constant_s"]))
        k = min(1.0, dt / tau)
        for w in WHEELS:
            self.wheel_speed[w] += (self.wheel_cmd[w] - self.wheel_speed[w]) * k

        fl, fr, bl, br = (self.wheel_speed[w] for w in WHEELS)
        lx = self.cfg["wheelbase_cm"] / 2
        ly = self.cfg["track_cm"] / 2
        vx = (fl + fr + bl + br) / 4.0
        if self.cfg.get("drive", "mecanum") == "mecanum":
            vy = (-fl + fr + bl - br) / 4.0
            wz = (-fl + fr - bl + br) / (4.0 * (lx + ly))
        else:
            vy = 0.0
            wz = ((fr + br) / 2 - (fl + bl) / 2) / (2 * ly)

        c, s = math.cos(self.theta), math.sin(self.theta)
        nx = self.x + (vx * c - vy * s) * dt
        ny = self.y + (vx * s + vy * c) * dt
        nth = self.theta + wz * dt
        self.bumped = False
        if not self.collides(nx, ny, nth):
            self.x, self.y, self.theta = nx, ny, nth
        else:
            self.bumped = True
            # try sliding along one axis, then rotating only
            if not self.collides(nx, self.y, self.theta):
                self.x = nx
            elif not self.collides(self.x, ny, self.theta):
                self.y = ny
            if not self.collides(self.x, self.y, nth):
                self.theta = nth
        self.theta = (self.theta + math.pi) % (2 * math.pi) - math.pi

        if not self.trail or math.hypot(self.trail[-1][0] - self.x, self.trail[-1][1] - self.y) > 1.0:
            self.trail.append((self.x, self.y))
            if len(self.trail) > 3000:
                del self.trail[:500]

        self.update_sensors(dt)
        if shm is not None:
            self.write_sensors(shm)

    def _refresh_cache(self):
        # Keyed by the World object too: a freshly loaded world starts at version 0,
        # same as the one it replaces, so the version alone would keep the old geometry.
        key = (id(self.world), self.world.version)
        if self._cache_key != key:
            self._cache_world = self.world  # keeps id() unique while cached
            self._line_a, self._line_b = self.world.line_segments()
            self._wall_a, self._wall_b = self.world.wall_segments()
            self._circles = self.world.circles()
            self._cache_key = key

    def update_sensors(self, dt: float):
        self._refresh_cache()
        m = self.cfg["ir_model"]
        half = self.world.line_width / 2
        r = max(0.05, float(m["spot_radius_cm"]))
        vals = []
        for s in self.ir:
            p = np.array(self.to_world(s["x_cm"], s["y_cm"]))
            d = point_segment_distance(p, self._line_a, self._line_b)
            coverage = min(1.0, max(0.0, (half + r - d) / (2 * r)))
            analog = m["white"] + (m["black"] - m["white"]) * coverage + random.gauss(0, m["noise"])
            analog = int(max(0, min(1023, round(analog))))
            on_black = analog >= m["digital_threshold"]
            digital = int(on_black == bool(m["digital_high_on_black"]))
            vals.append((digital, analog))
        self.ir_values = vals

        if self.us:
            self._us_timer -= dt
            if self._us_timer <= 0:
                self._us_timer = 0.02
                self.us_distance = self.measure_distance()

    def measure_distance(self) -> float | None:
        u = self.us
        origin = np.array(self.to_world(u["x_cm"], u["y_cm"]))
        half_beam = math.radians(u["beam_deg"]) / 2
        best = u["max_range_cm"] + 1
        for i in range(7):
            a = self.theta - half_beam + 2 * half_beam * i / 6
            dvec = np.array([math.cos(a), math.sin(a)])
            best = min(best, ray_cast(origin, dvec, self._wall_a, self._wall_b, self._circles, best))
        if best > u["max_range_cm"]:
            return None
        best = max(u["min_range_cm"], best + random.gauss(0, u["noise_cm"]))
        return best

    def write_sensors(self, shm):
        for s, (dig, ana) in zip(self.ir, self.ir_values):
            shm.in_driven[s["dpin"]] = 1
            shm.in_digital[s["dpin"]] = dig
            shm.in_driven[s["apin"]] = 1
            shm.in_analog[s["apin"]] = ana
        if self.us:
            e = self.us["epin"]
            shm.in_driven[e] = 1
            shm.in_digital[e] = 0
            d = self.us_distance
            shm.in_pulse_us[e] = 0 if d is None else int(round(d * 2 / 0.0343))


def _project(poly, axis):
    dots = [p[0] * axis[0] + p[1] * axis[1] for p in poly]
    return min(dots), max(dots)


def _polys_overlap(p1, p2) -> bool:
    for poly in (p1, p2):
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            axis = (y1 - y2, x2 - x1)
            a0, a1 = _project(p1, axis)
            b0, b1 = _project(p2, axis)
            if a1 < b0 or b1 < a0:
                return False
    return True


def _poly_circle_overlap(poly, c, r) -> bool:
    cx, cy = c
    # centre inside polygon?
    inside = True
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        if (x2 - x1) * (cy - y1) - (y2 - y1) * (cx - x1) > 0:
            inside = False
            break
    if inside:
        return True
    a = np.array(poly, dtype=float)
    b = np.roll(a, -1, axis=0)
    return point_segment_distance(np.array([cx, cy]), a, b) < r
