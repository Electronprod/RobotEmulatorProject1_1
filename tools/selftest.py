"""Headless end-to-end test: build the sketch, run it with the physics, drive it
over TCP like the Java program does, and check the robot reacts.

    python tools/selftest.py [sketch_folder]
"""
import json
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

sys.stdout.reconfigure(errors="replace")  # consoles that cannot show every character
from emulator import builder  # noqa: E402
from emulator.sim import RobotSim, World, merged_robot_config  # noqa: E402
from emulator.sim_link import SketchProcess  # noqa: E402

cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
sketch = sys.argv[1] if len(sys.argv) > 1 else cfg["sketch"]

t0 = time.time()
exe = builder.build(sketch, cfg, log=lambda m: print("  [build]", m))
print(f"build: {time.time() - t0:.1f}s")

world = World.load(ROOT / "worlds" / "straight.json")
robot = RobotSim(merged_robot_config(cfg.get("robot")), world)
link = SketchProcess(exe, {"EMU_BIND": "127.0.0.1", "EMU_LOCAL_IP": "127.0.0.1"})
stop = False


def physics():
    last = time.perf_counter()
    while not stop:
        time.sleep(0.004)
        now = time.perf_counter()
        robot.step(min(0.05, now - last), link.shm if link.alive() else None)
        last = now


threading.Thread(target=physics, daemon=True).start()

serial = []


def drain():
    while True:
        try:
            k, t = link.output.get(timeout=0.1)
            serial.append((k, t))
        except Exception:
            if stop:
                return


threading.Thread(target=drain, daemon=True).start()

# wait for server.begin() (sketch does delay(4000) first)
sock = None
for _ in range(100):
    try:
        sock = socket.create_connection(("127.0.0.1", 5000), timeout=0.5)
        break
    except OSError:
        time.sleep(0.1)
assert sock, "could not connect to the sketch"
sock.settimeout(0.2)
print(f"connected after {time.time() - t0:.1f}s")

lines = []


def reader():
    buf = b""
    while not stop:
        try:
            d = sock.recv(4096)
        except socket.timeout:
            continue
        except OSError:
            return
        if not d:
            return
        buf += d
        while b"\n" in buf:
            ln, buf = buf.split(b"\n", 1)
            lines.append(ln.decode().strip())


threading.Thread(target=reader, daemon=True).start()


def send(c):
    sock.sendall((c + "\n").encode())


def keep(seconds):
    end = time.time() + seconds
    while time.time() < end:
        send("P")
        time.sleep(0.3)


ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)


ir_mid = (robot.cfg["ir_model"]["white"] + robot.cfg["ir_model"]["black"]) / 2
x0 = robot.x
send("S 200")
send("F")
keep(1.5)
check(f"forward drive moves the robot (+x): x {x0:.1f} -> {robot.x:.1f}", robot.x > x0 + 15)
check(f"IR sensors straddle the line and see floor: {robot.ir_values}", all(a < ir_mid for _, a in robot.ir_values))
robot.y = 100 - robot.ir[0]["y_cm"]  # put the left sensor right on the line
time.sleep(0.3)
check(f"left IR on the line reads black: {robot.ir_values}",
      robot.ir_values[0][1] > ir_mid and robot.ir_values[0][0] == 1 and robot.ir_values[1][1] < ir_mid)
robot.y = 100.0
tl = [l for l in lines if l.startswith("T ")]
check(f"telemetry arrives ({len(tl)} lines), last: {tl[-1] if tl else None}", len(tl) >= 10)

send("X")
keep(0.5)
x1 = robot.x
keep(0.5)
check(f"stop command stops the robot (moved {abs(robot.x - x1):.2f} cm)", abs(robot.x - x1) < 0.5)

th0 = robot.theta
send("E")
keep(0.8)
send("X")
check(f"rotate right turns clockwise (dtheta={robot.theta - th0:+.2f} rad)", robot.theta < th0 - 0.3)
robot.reset_pose()

send("R")
keep(0.8)
send("X")
check(f"mecanum strafe right moves -y (y={robot.y:.1f})", robot.y < 100 - 5)
robot.reset_pose()

# watchdog: no keep-alive -> motors stop after ~1 s
send("F")
time.sleep(2.0)
xa = robot.x
time.sleep(0.5)
check(f"watchdog stops the robot without keep-alive (moved {abs(robot.x - xa):.2f} cm)", abs(robot.x - xa) < 0.5)

# autonomous emergency stop in front of the box at x=200
robot.reset_pose()
send("M 1")
send("S 150")
send("F")
keep(9)
front = robot.x + robot.cfg["ultrasonic"]["x_cm"]
tl = [l for l in lines if l.startswith("T ")]
check(f"emergency stop before the box: sensor at x={front:.1f}, gap={200 - front:.1f} cm, last T: {tl[-1]}",
      0 < 200 - front <= 25)  # sketch may back off after stopping; it must not touch the box

stop = True
sock.close()
link.close()
txt = "".join(t for k, t in serial if k == "serial")
check("Serial output reached the monitor", "Starting access point Robot-07" in txt)
print("serial:", txt.strip().replace("\r", "")[:300])
print("ALL PASS" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
