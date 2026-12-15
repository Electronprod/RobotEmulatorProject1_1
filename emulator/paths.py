"""Where things live, when run from source and inside RobotEmulator.exe / .app.

  HOME  next to the user: worlds/ and an optional config.json
  RES   read-only files that come with the program (default config and worlds)
  DATA  build results, saved state, the unpacked compiler

From source all three are inside the project folder, as before.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import threading
import zipfile
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def _data_dir() -> Path:
    if os.name != "nt":
        base = Path.home() / "Library" / "Application Support" if sys.platform == "darwin" else \
            Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        path = base / "RobotEmulator"
        path.mkdir(parents=True, exist_ok=True)
        return path
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    # The assembler and the linker cannot open paths outside the Windows code
    # page, so a user name like "Γιώργος" would break every build. And g++ adds
    # about 150 characters to its own path on the way to a header, with the
    # Windows limit of 260 in force: it fails when its folder is over 144 long.
    if not str(base).isascii() or len(str(base)) > 70:
        base = Path(os.environ.get("ProgramData", "C:\\ProgramData"))
        tag = hashlib.sha1(str(Path.home()).encode()).hexdigest()[:8]
        path = base / f"RobotEmulator-{tag}"
        path.mkdir(mode=0o700, exist_ok=True)  # 0o700: this user only
        return path
    path = base / "RobotEmulator"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".write_test"
        probe.touch()
        probe.unlink()
        return True
    except OSError:
        return False


def _home_dir() -> Path:
    exe = Path(sys.executable).resolve()
    if sys.platform != "darwin" or exe.parent.name != "MacOS":
        return exe.parent
    folder = exe.parents[3]  # the folder RobotEmulator.app is in
    # macOS may run a downloaded app from a temporary read-only place
    # ("translocation"), and nobody wants a worlds folder in Applications.
    if "AppTranslocation" in str(folder) or folder.name == "Applications" or not _writable(folder):
        return Path.home() / "RobotEmulator"
    return folder


if FROZEN:
    RES = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    HOME = _home_dir()
    DATA = _data_dir()
else:
    RES = HOME = Path(__file__).resolve().parent.parent
    DATA = HOME / "build"

STATE_PATH = DATA / "state.json"
BUILD_DIR = DATA / "build" if FROZEN else DATA
WORLDS = HOME / "worlds"
if FROZEN:
    # the folder was not copied along with the program, or cannot be written to
    if not WORLDS.is_dir() and not _writable(WORLDS):
        WORLDS = DATA / "worlds"
    if not any(WORLDS.glob("*.json")):
        shutil.copytree(RES / "worlds", WORLDS, dirs_exist_ok=True)

_lock = threading.Lock()
_runtime: Path | None = None


def runtime(log=lambda key: None) -> Path:
    """Folder with core/ and (in the program) toolchain/. The program unpacks
    it once; log("b_unpack") is called before that."""
    global _runtime
    if not FROZEN:
        return RES
    with _lock:
        if _runtime is not None:
            return _runtime
        tag = (RES / "runtime.id").read_text(encoding="ascii").strip()
        target = DATA / f"runtime-{tag}"
        if not target.is_dir():
            log("b_unpack")
            part = DATA / f"unpack-{os.getpid()}"
            shutil.rmtree(part, ignore_errors=True)
            with zipfile.ZipFile(RES / "runtime.zip") as z:
                z.extractall(part)
                if os.name != "nt":  # extractall() forgets which files are programs
                    for info in z.infolist():
                        if (info.external_attr >> 16) & 0o111:
                            os.chmod(part / info.filename, 0o755)
            try:
                part.rename(target)  # complete or not there at all
            except OSError:
                if not target.is_dir():  # otherwise another copy was faster
                    raise
                shutil.rmtree(part, ignore_errors=True)
            for old in DATA.glob("runtime-*"):
                if old != target:
                    shutil.rmtree(old, ignore_errors=True)
        _runtime = target
        return target
