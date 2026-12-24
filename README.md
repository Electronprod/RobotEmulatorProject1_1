# Robot Emulator (Adafruit Feather M0 + WiFi)

A robot-on-a-field simulator with a line, obstacles, four mecanum motors, two infrared line sensors, and an ultrasonic rangefinder.
Your `.ino` sketch is compiled **for the PC** against a substitute Arduino API and runs like real firmware:
`setup()/loop()`, `millis()`, `Serial`, `analogRead/Write`, `pulseIn`, and WiFi101 (`WiFiServer`, `WiFiClient`, `WiFiUDP`) using the computer's real sockets.
This lets a Java program (or the built-in controller) connect to the emulator over TCP just as it would to the robot.

## What is and is not emulated

- ✅ Arduino API, `String`, `Serial`, `Print/Stream`, `IPAddress`, `attachInterrupt` (polled between `loop()` iterations), `Servo`, and WiFi101 (TCP/UDP).
- ✅ Third-party libraries that use only the Arduino API can be built from `Documents\Arduino\libraries`.
- ⚠️ `Wire`/`SPI` are stubs: there are no devices on the buses (I2C responds with NACK).
- ❌ Direct access to SAMD21 registers (`PORT->`, `REG_…`, `TCC…`, DMA) and libraries that use them will not compile.
- ⚠️ Timing is approximate: `loop()` is limited to about 20,000 calls/s (`max_loop_hz`), and `pulseIn` blocks for the echo duration as it does on real hardware.
  Physics is simplified: it is suitable for checking logic, but PID coefficients still need tuning on the robot.

Code can detect the emulator with `#ifdef ROBOT_EMULATOR`.

## Multiple files in a sketch

All `.ino` files in the folder, adjacent `.cpp`/`.c` files, and everything under `src/` are built. Functions from any `.ino` are visible in all the others.
As in the Arduino IDE, variables and types must be declared before use: the `.ino` matching the folder name is processed first, followed by the remaining files in alphabetical order.
Shared types are best placed in `.h` files.


## How to install
0. Download an archive for your OS
1. Unzip the archive
2. Run an executable file (.exe on windows, .app on macOS)
3. Select language (in the selector shown on the screenshot below)
4. Select the .ino folder (the folder, where .ino files are stored)
5. Enjoy!

### macOS troubles
The app was compiled using GitHub Actions Intel Mac (I don't have a Mac), so, you may need to recompile it for Apple Silicon chip (or use Rosetta).
The app is not signed or notarized, so macOS may require approval under “System Settings → Privacy & Security” on first launch.

![alt text](lang_selector.png)

## Connecting your Java program
The emulator listens on `127.0.0.1:5000`.

## Window

- **Field**: drag the robot with the mouse; right-click or use the wheel to rotate it.
  Tools: “Line” (click to add points, double-click to finish, click near the first point to close), “Obstacle ▭/◯” (drag), and “Delete” (click).
  “Start = here” saves the robot's current position as the start position. Worlds are saved as JSON in `worlds/`; the “World” dropdown lists every world in that folder.
- **Sketch**: “Build and run”, “Reset” (restart without rebuilding, like the RESET button), “Stop”, and “Pause” (sketch time pauses too).
  When auto-build is enabled, the sketch is rebuilt as soon as you save the `.ino`.
- **Controller** — a TCP client using the same protocol as the Java program: W/S — forward/back, A/D — strafe, Q/E — rotate, Space — stop; releasing a key sends `X`, and `P` is sent every 300 ms. Buttons `M 1`, `M 0`, `G`, `C`, and a field for any command are also available.
- **Plotter** — like the Arduino IDE Serial Plotter: each Serial line advances the X axis. Supports `12 34 -7`, `12,34,-7`, tabs, `left:512,right:480`, `a:1 b:2`, and labels with spaces such as `IR L raw: 90  US: 12` (fields are separated by a comma, tab, `|`, or two spaces). Ordinary text is ignored. Series can be hidden with checkboxes; pause, clear, point count, and “Separate window” controls are available. The plot is cleared when a sketch starts.
  If the sketch prints on every `loop()` iteration (thousands of lines per second), the plotter shows the stream rate and estimates how many seconds fit on screen; the Serial field then shows only recent lines to keep the window responsive.
  Duplicate labels on one line are kept separate: the second gets the suffix ` (2)`.
- **Serial** — serial monitor (output and input); **Pins** — state of each pin; **Log** — build output and emulator messages.

On the field, green wheels indicate forward and red indicate reverse; the infrared sensor fill shows what it “sees” and its outline turns red when the digital output is 1; the dashed line is the ultrasonic beam, with a dot at the reflection point; the orange line is the robot's trail; a red outline around the robot indicates a collision.

## Built-in worlds

The default field is 300 × 200 cm, with a 1.9 cm line. At the start, the robot is positioned so its infrared sensors are on either side of the line.

| World | What it tests |
|---|---|
| `oval`, `curvy`, `straight`, `empty` | Basics: oval with a box, winding track, straight track with an obstacle, and empty field |
| `lf_corners` | Sharp, unrounded 90° and 45° corners, turning in both directions |
| `lf_zigzag` | Zigzag with each successive turn sharper (51° → 14°) |
| `lf_waves` | Waves that get shorter and steeper — where PID control starts to lose the line |
| `lf_spiral` | Spiral radius from 85 to 15 cm — the smallest radius the robot can handle |
| `lf_figure8` | Figure eight: the line crosses itself, and both sensors see black at the same time |
| `lf_gaps` | Line gaps of 4, 6, 7, 9, and 13 cm (four of the five are on turns) |
| `lf_junctions` | T-junctions, dead-end branches, a crossing, and a fork that rejoins |
| `lf_obstacles` | Obstacles on the line (emergency stop while following) and beside it (the robot should not stop for them) |
| `maze_small`, `maze_big` | Wall mazes (48 cm corridors), one route to the finish; `maze_big` is 450 × 300 cm |
| `maze_loops` | Wall maze with loops — the “keep right” rule does not find every route |
| `line_maze`, `line_maze_loops` | Line mazes with dead ends and crossings; the latter is 360 × 225 cm and contains loops |

In mazes, the start is in the lower-left corner and the finish is the black square in the upper-right (visible to the infrared sensors).
Worlds are generated by `python tools\make_worlds.py` (mazes are random but reproducible); draw and save your own worlds in the window.

## Project structure

```
core/          Arduino API for PC (C++): Arduino.h, WString, Print/Stream, WiFi101, Servo, SPI/Wire stubs
  emu_shm.h    shared memory between the sketch and simulator (pins, sensors)
emulator/      Python: builder.py (build), sim.py (physics and sensors), sim_link.py (process + shared memory), plotter.py (plotter), i18n.py (languages), paths.py (directories), ui_platform.py (platform differences), app.py (window)
worlds/        worlds: basic, lf_* (line following), maze_* and line_maze* (mazes)
tools/         selftest.py, gui_smoke.py, make_worlds.py, check_i18n.py, make_toolchain.py, make_exe.py, buildtest.py
```

## Robot configuration — `config.json` → `robot`

| Parameter | Meaning |
|---|---|
| `motors` | PWM/DIR pins for each wheel (`"A4"` is also supported); use `invert` if a motor spins the wrong way |
| `drive` | `"mecanum"` or `"differential"` |
| `max_wheel_speed_cm_s`, `pwm_deadband`, `motor_time_constant_s` | wheel speed at PWM 255, PWM below which a motor is stopped, and inertia |
| `ir_sensors` | sensor positions relative to the center (x — forward, y — left, cm) and their pins |
| `ir_model` | `analogRead` values for the floor (`white`) and line (`black`), noise, and digital output threshold |
| `ultrasonic` | TRIG/ECHO pins, position, range, and beam width |

The infrared values are based on the real robot: floor ≈ 27, line ≈ 200 (`white`, `black`). Noise (2) and the digital output threshold (113) are estimates. Enter the measured speed to make the emulator more realistic.

## Testing

```powershell
python tools\selftest.py
```

Runs without a window: builds the sketch, sends TCP commands, and tests the sensors, watchdog timer, and emergency stop before an obstacle.

`python tools\buildtest.py` checks that multi-file sketches build.

## Running from source

```powershell
python -m emulator
```

Or double-click `run_emulator.pyw` (without a console) or `run.bat`.
You can specify a sketch folder on launch: `python -m emulator "C:\path\to\Robot"`.

At startup, the emulator builds and runs the sketch from `config.json` → `sketch`.
The sketch folder is **read-only**: all build output is placed in `build/`.

Requirements (nothing else needs to be installed):
- `arduino-cli` from the Arduino IDE — Arduino preprocessor (function prototypes and `.ino` concatenation);
- `g++` from MSYS2 (`C:\Program Files\msys64\ucrt64`) — builds for Windows;
- Python 3 + tkinter + numpy.
