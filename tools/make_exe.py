"""Builds dist/RobotEmulator/: RobotEmulator.exe, or RobotEmulator.app on macOS
(Python, the emulator and a C++ compiler inside) with the worlds folder next to
it. Needs PyInstaller. Each system builds only its own kind.

    python tools/make_toolchain.py    (once, or after updating MSYS2)
    python tools/make_exe.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "build" / "exe"
DIST = ROOT / "dist" / "RobotEmulator"
TOOLCHAIN = ROOT / "build" / "toolchain"
MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
if not (TOOLCHAIN / ("bin/g++.exe" if WINDOWS else "zig/zig")).is_file():
    sys.exit("run tools/make_toolchain.py first")

WORK.mkdir(parents=True, exist_ok=True)

# compiler + emulator core in one archive, unpacked once on the user's machine
files = sorted((f, f.relative_to(base).as_posix()) for base, part in ((TOOLCHAIN.parent, TOOLCHAIN), (ROOT, ROOT / "core"))
               for f in part.rglob("*") if f.is_file())
h = hashlib.sha1()
for f, name in files:
    h.update(name.encode())
    h.update(f.read_bytes())
tag = h.hexdigest()[:10]
archive, idfile = WORK / "runtime.zip", WORK / "runtime.id"
if not archive.is_file() or not idfile.is_file() or idfile.read_text() != tag:
    print(f"packing {len(files)} files ...")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_LZMA) as z:
        for f, name in files:
            z.write(f, name)
    idfile.write_text(tag)
print(f"runtime.zip: {archive.stat().st_size / 1e6:.0f} MB")

# settings without anything from this computer
config = ROOT / "config.json"
cfg = json.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
cfg.update(sketch="", language="auto", arduino_cli=None, gxx=None)
(WORK / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")

add = []
for src, dst in ((archive, "."), (idfile, "."), (WORK / "config.json", "."), (ROOT / "worlds", "worlds")):
    add += ["--add-data", f"{src}{os.pathsep}{dst}"]
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--noupx",
                # macOS: a .app is one item for the user anyway, and starts faster as a folder
                *(["--onedir", "--osx-bundle-identifier", "org.robotemulator.app"] if MAC else ["--onefile"]),
                "--name", "RobotEmulator", "--paths", str(ROOT), "--distpath", str(WORK / "out"),
                "--workpath", str(WORK / "work"), "--specpath", str(WORK), "--log-level", "WARN",
                "--exclude-module", "PIL", "--exclude-module", "matplotlib", "--exclude-module", "scipy",
                *add, str(ROOT / "run_emulator.pyw")], check=True)

DIST.mkdir(parents=True, exist_ok=True)
if MAC:
    app = DIST / "RobotEmulator.app"
    if app.exists():
        shutil.rmtree(app)
    subprocess.run(["ditto", WORK / "out" / "RobotEmulator.app", app], check=True)  # keeps links and the signature
    product = app
else:
    product = DIST / ("RobotEmulator.exe" if WINDOWS else "RobotEmulator")
    shutil.copy2(WORK / "out" / product.name, product)
(DIST / "worlds").mkdir(exist_ok=True)
for w in (ROOT / "worlds").glob("*.json"):
    shutil.copy2(w, DIST / "worlds")
if MAC:  # what to send to the team
    zipped = DIST.parent / "RobotEmulator-macos.zip"
    zipped.unlink(missing_ok=True)
    subprocess.run(["ditto", "-c", "-k", "--keepParent", DIST, zipped], check=True)
    print(zipped)
size = sum(p.stat().st_size for p in ([product] if product.is_file() else product.rglob("*"))
           if p.is_file() and not p.is_symlink())
print(f"{DIST}: {size / 1e6:.0f} MB")
