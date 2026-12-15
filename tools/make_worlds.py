"""Generates the preset worlds in ../worlds (run once; the JSON files are what the emulator loads).

    python tools/make_worlds.py

Robot: 20 x 16 cm, IR sensors 9 cm ahead of the centre and 2.5 cm to each side, line 1.9 cm wide.
Mazes are random but seeded, so every run writes the same files.
"""
import json
import math
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "worlds"
OUT.mkdir(exist_ok=True)


# --------------------------------------------------------------------- helpers
def rounded_rect(cx, cy, w, h, r, n_arc=14):
    pts = []
    corners = [(cx + w / 2 - r, cy - h / 2 + r, -90), (cx + w / 2 - r, cy + h / 2 - r, 0),
               (cx - w / 2 + r, cy + h / 2 - r, 90), (cx - w / 2 + r, cy - h / 2 + r, 180)]
    for ox, oy, a0 in corners:
        for i in range(n_arc + 1):
            a = math.radians(a0 + 90 * i / n_arc)
            pts.append([round(ox + r * math.cos(a), 2), round(oy + r * math.sin(a), 2)])
    return pts


def start_on(pts, i, back=9.0):
    """Robot pose so that its IR sensors (9 cm ahead) sit on point i of the line."""
    (x0, y0), (x1, y1) = pts[i], pts[i + 1]
    h = math.atan2(y1 - y0, x1 - x0)
    return {"x": round(x0 - back * math.cos(h), 2), "y": round(y0 - back * math.sin(h), 2),
            "heading_deg": round(math.degrees(h), 2)}


def pose(x, y, heading_deg):
    return {"x": round(x, 2), "y": round(y, 2), "heading_deg": round(heading_deg, 2)}


def rnd(pts):
    return [[round(x, 2), round(y, 2)] for x, y in pts]


def resample(pts, closed, step=1.0):
    """Points every `step` cm along a polyline (used to cut gaps)."""
    seq = pts + ([pts[0]] if closed else [])
    out = [tuple(seq[0])]
    for (x0, y0), (x1, y1) in zip(seq, seq[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        out += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(1, n + 1)]
    return out


def filled_square(cx, cy, size=10.0, lw=1.9):
    """A solid black square drawn as touching parallel strokes (finish marker)."""
    n = max(2, int(size / (lw * 0.8)))
    lines = []
    for k in range(n + 1):
        y = cy - size / 2 + size * k / n
        lines.append({"points": rnd([(cx - size / 2, y), (cx + size / 2, y)]), "closed": False})
    return lines


def world(lines, obstacles, start, w=300, h=200, line_width=1.9):
    return {"arena": {"width_cm": w, "height_cm": h, "walls": True}, "line_width_cm": line_width,
            "start": start, "lines": lines, "obstacles": obstacles}


def write(name, data):
    (OUT / f"{name}.json").write_text(json.dumps(data, indent=1))
    print(f"  {name}.json: {len(data['lines'])} lines, {len(data['obstacles'])} obstacles,"
          f" {data['arena']['width_cm']}x{data['arena']['height_cm']} cm")


# --------------------------------------------------------------------- basic worlds
# 1. oval with one box on the far straight
oval_pts = rounded_rect(150, 100, 220, 120, 45)
write("oval", world(
    [{"points": oval_pts, "closed": True}],
    [{"type": "rect", "x": 145, "y": 151, "w": 10, "h": 18}],
    {"x": 100.0, "y": 40.0, "heading_deg": 0.0}))

# 2. curvy closed track
curvy = []
N = 120
for k in range(N):
    t = 2 * math.pi * k / N
    x = 150 + 115 * math.cos(t) + 10 * math.cos(3 * t)
    y = 100 + 62 * math.sin(t) + 14 * math.sin(2 * t)
    curvy.append([round(x, 2), round(y, 2)])
write("curvy", world(
    [{"points": curvy, "closed": True}],
    [{"type": "circle", "x": 150, "y": 100, "r": 12}],
    start_on(curvy, 90)))

# 3. straight line with obstacles, for emergency-stop tests
write("straight", world(
    [{"points": [[20, 100], [280, 100]], "closed": False}],
    [{"type": "rect", "x": 200, "y": 85, "w": 8, "h": 30},
     {"type": "circle", "x": 120, "y": 150, "r": 10}],
    {"x": 30.0, "y": 100.0, "heading_deg": 0.0}))

# 4. empty arena
write("empty", world([], [], {"x": 150.0, "y": 100.0, "heading_deg": 90.0}))

# --------------------------------------------------------------------- line following
# lf_corners: sharp corners, no rounding. 45° and 90° turns, both left and right
# (the notch on top makes the robot turn right twice).
corners = [(40, 40), (100, 40), (200, 40), (260, 100), (260, 160), (180, 160), (180, 100),
           (120, 100), (120, 160), (40, 160)]
write("lf_corners", world([{"points": rnd(corners), "closed": True}], [], start_on(corners, 1)))

# lf_zigzag: open zigzag, every corner sharper than the one before (51° down to 14°)
zig = [(15, 100), (45, 100)]
x, up = 45, True
for dx in (45, 38, 32, 27, 23, 20, 17, 14):
    x += dx
    zig.append((x, 165 if up else 35))
    up = not up
zig.append((x + 20, zig[-1][1]))
write("lf_zigzag", world([{"points": rnd(zig), "closed": False}], [], start_on(zig, 0, back=0)))

# lf_waves: closed track whose bottom edge is a wave that gets shorter (and tighter) to the right
waves = []
L, x0 = 180, 60
for k in range(181):
    u = k / 180
    phase = 2 * math.pi * (1.2 * u + 1.6 * u * u)   # wavelength 150 cm → ≈40 cm
    env = min(1.0, u / 0.08, (1 - u) / 0.08)
    waves.append((x0 + L * u, 60 + 18 * env * math.sin(phase)))
for k in range(1, 30):                                   # right end: half circle
    a = -math.pi / 2 + math.pi * k / 30
    waves.append((240 + 50 * math.cos(a), 110 + 50 * math.sin(a)))
waves.append((240, 160))
waves.append((60, 160))
for k in range(1, 30):                                   # left end: half circle
    a = math.pi / 2 + math.pi * k / 30
    waves.append((60 + 50 * math.cos(a), 110 + 50 * math.sin(a)))
write("lf_waves", world([{"points": rnd(waves), "closed": True}], [], start_on(waves, 2)))

# lf_spiral: open spiral, radius 85 → 15 cm; find the tightest turn your PID can hold
spiral = []
turns = 2.25
for k in range(int(turns * 120) + 1):
    t = 2 * math.pi * k / 120
    r = 85 - 70 * k / (turns * 120)
    spiral.append((150 + r * math.cos(-t), 100 + r * math.sin(-t)))
write("lf_spiral", world([{"points": rnd(spiral), "closed": False}], [], start_on(spiral, 2)))

# lf_figure8: lemniscate, the line crosses itself at ≈90° in the middle (both sensors see black)
fig8 = []
for k in range(160):
    t = 2 * math.pi * k / 160
    d = 1 + math.sin(t) ** 2
    fig8.append((150 + 125 * math.cos(t) / d, 100 + 125 * math.sin(t) * math.cos(t) / d))
write("lf_figure8", world([{"points": rnd(fig8), "closed": True}], [], start_on(fig8, 30)))

# lf_gaps: the oval with breaks of 4, 6, 7, 9 and 13 cm (four of the five in curves)
dense = resample(rounded_rect(150, 100, 220, 120, 45), closed=True, step=1.0)
total = len(dense)
gaps = [(60, 3), (150, 5), (230, 8), (330, 12), (430, 6)]   # (position in cm along the track, length cm)
cut = set()
for pos, ln in gaps:
    cut.update(range(pos, pos + ln))
pieces, cur = [], []
for i, p in enumerate(dense):
    if i in cut:
        if len(cur) > 1:
            pieces.append(cur)
        cur = []
    else:
        cur.append(p)
if len(cur) > 1:
    pieces.append(cur)
write("lf_gaps", world([{"points": rnd(p[::2] + [p[-1]]), "closed": False} for p in pieces], [],
                       start_on(rnd(dense), 20)))

# lf_junctions: track with side branches (T junctions), a cross line through the middle
# (two T junctions + crossroads where it meets the spur) and a fork that rejoins.
track = rounded_rect(150, 100, 220, 120, 40)
jn = [{"points": track, "closed": True},
      {"points": [[110, 40], [110, 12]], "closed": False},                 # spur down from the bottom
      {"points": [[200, 160], [200, 188]], "closed": False},               # spur up from the top
      {"points": [[150, 40], [150, 160]], "closed": False},                # cross line
      {"points": [[110, 100], [190, 100]], "closed": False},               # crossroads in the middle
      {"points": rnd([(40, 120), (22, 110), (22, 90), (40, 80)]), "closed": False}]  # fork on the left
write("lf_junctions", world(jn, [], pose(75, 40, 0)))

def beside(pts, i, offset, r):
    """A round obstacle `offset` cm to the left (+) / right (-) of point i of the line."""
    (x0, y0), (x1, y1) = pts[i], pts[i + 1]
    h = math.atan2(y1 - y0, x1 - x0)
    return {"type": "circle", "x": round(x0 - offset * math.sin(h), 2),
            "y": round(y0 + offset * math.cos(h), 2), "r": r}


# lf_obstacles: the curvy track with boxes on the line and two beside it (those should not stop you)
write("lf_obstacles", world(
    [{"points": curvy, "closed": True}],
    [{"type": "rect", "x": curvy[20][0] - 5, "y": curvy[20][1] - 5, "w": 10, "h": 10},
     {"type": "circle", "x": curvy[55][0], "y": curvy[55][1], "r": 6},
     {"type": "rect", "x": curvy[105][0] - 4, "y": curvy[105][1] - 8, "w": 8, "h": 16},
     {"type": "circle", "x": 150, "y": 100, "r": 12},
     beside(curvy, 75, 15, 6),
     beside(curvy, 8, -14, 5)],
    start_on(curvy, 90)))


# --------------------------------------------------------------------- mazes
def make_maze(cols, rows, seed, extra_open=0.0):
    """Recursive-backtracker maze. Returns the set of open passages {((c,r),(c2,r2)), ...}.
    extra_open > 0 knocks out that share of the remaining inner walls, which adds loops
    (then a simple wall-following rule no longer finds every route)."""
    rng = random.Random(seed)
    seen, stack, open_ = {(0, 0)}, [(0, 0)], set()
    while stack:
        c, r = stack[-1]
        nb = [(c + dc, r + dr) for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))
              if 0 <= c + dc < cols and 0 <= r + dr < rows and (c + dc, r + dr) not in seen]
        if not nb:
            stack.pop()
            continue
        n = rng.choice(nb)
        open_.add(frozenset(((c, r), n)))
        seen.add(n)
        stack.append(n)
    if extra_open:
        walls = [frozenset(((c, r), (c + dc, r + dr))) for c in range(cols) for r in range(rows)
                 for dc, dr in ((1, 0), (0, 1)) if c + dc < cols and r + dr < rows]
        walls = [w for w in walls if w not in open_]
        rng.shuffle(walls)
        open_.update(walls[:int(len(walls) * extra_open)])
    return open_


def first_heading(open_, cell):
    for (dc, dr), deg in (((1, 0), 0), ((0, 1), 90), ((-1, 0), 180), ((0, -1), -90)):
        if frozenset((cell, (cell[0] + dc, cell[1] + dr))) in open_:
            return deg
    return 0


def wall_maze(name, cols, rows, cell, seed, extra_open=0.0, thick=2.0):
    """Walls as rectangles (merged into long runs). The arena border is the outer wall.
    Start in the bottom-left cell, finish marker (black square) in the top-right one."""
    open_ = make_maze(cols, rows, seed, extra_open)
    obst = []
    # vertical walls between (c,r) and (c+1,r), merged along r
    for c in range(cols - 1):
        run = None
        for r in range(rows + 1):
            wall = r < rows and frozenset(((c, r), (c + 1, r))) not in open_
            if wall and run is None:
                run = r
            elif not wall and run is not None:
                x = (c + 1) * cell
                obst.append({"type": "rect", "x": round(x - thick / 2, 2), "y": round(run * cell - thick / 2, 2),
                             "w": thick, "h": round((r - run) * cell + thick, 2)})
                run = None
    # horizontal walls between (c,r) and (c,r+1), merged along c
    for r in range(rows - 1):
        run = None
        for c in range(cols + 1):
            wall = c < cols and frozenset(((c, r), (c, r + 1))) not in open_
            if wall and run is None:
                run = c
            elif not wall and run is not None:
                y = (r + 1) * cell
                obst.append({"type": "rect", "x": round(run * cell - thick / 2, 2), "y": round(y - thick / 2, 2),
                             "w": round((c - run) * cell + thick, 2), "h": thick})
                run = None
    # clip to the arena (walls touching the border would stick out by thick/2)
    W, H = cols * cell, rows * cell
    for o in obst:
        x1, y1 = min(W, o["x"] + o["w"]), min(H, o["y"] + o["h"])
        o["x"], o["y"] = max(0.0, o["x"]), max(0.0, o["y"])
        o["w"], o["h"] = round(x1 - o["x"], 2), round(y1 - o["y"], 2)
    goal = (cols - 1, rows - 1)
    lines = filled_square((goal[0] + 0.5) * cell, (goal[1] + 0.5) * cell, size=12)
    write(name, world(lines, obst, pose(cell / 2, cell / 2, first_heading(open_, (0, 0))), W, H))


def line_maze(name, cols, rows, cell, seed, extra_open=0.0):
    """Line maze: black lines along the passages, joined at junctions, dead ends end in the
    middle of a cell. Start at the bottom-left dead end, finish = black square top-right."""
    open_ = make_maze(cols, rows, seed, extra_open)
    c2p = lambda c: ((c[0] + 0.5) * cell, (c[1] + 0.5) * cell)  # noqa: E731
    # merge passages into straight runs so junctions are real crossings of long lines
    lines = []
    for r in range(rows):                                    # horizontal runs
        c = 0
        while c < cols - 1:
            if frozenset(((c, r), (c + 1, r))) in open_:
                c0 = c
                while c < cols - 1 and frozenset(((c, r), (c + 1, r))) in open_:
                    c += 1
                lines.append({"points": rnd([c2p((c0, r)), c2p((c, r))]), "closed": False})
            else:
                c += 1
    for c in range(cols):                                    # vertical runs
        r = 0
        while r < rows - 1:
            if frozenset(((c, r), (c, r + 1))) in open_:
                r0 = r
                while r < rows - 1 and frozenset(((c, r), (c, r + 1))) in open_:
                    r += 1
                lines.append({"points": rnd([c2p((c, r0)), c2p((c, r))]), "closed": False})
            else:
                r += 1
    gx, gy = c2p((cols - 1, rows - 1))
    lines += filled_square(gx, gy, size=10)
    sx, sy = c2p((0, 0))
    write(name, world(lines, [], pose(sx, sy, first_heading(open_, (0, 0))), cols * cell, rows * cell))


wall_maze("maze_small", 6, 4, 50, seed=7)                     # 300 x 200, one route
wall_maze("maze_loops", 6, 4, 50, seed=11, extra_open=0.3)    # with loops
wall_maze("maze_big", 9, 6, 50, seed=3)                       # 450 x 300
line_maze("line_maze", 6, 4, 50, seed=5)                      # 300 x 200 lines
line_maze("line_maze_loops", 8, 5, 45, seed=21, extra_open=0.25)  # 360 x 225, with loops

print("worlds written to", OUT)
