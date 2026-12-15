"""Shared memory + process handling for a running sketch.

The struct below must match core/emu_shm.h exactly.
"""
from __future__ import annotations

import codecs
import ctypes
import mmap
import os
import queue
import subprocess
import tempfile
import threading
import time
from pathlib import Path

NUM_PINS = 64
MAGIC = 0x524F4245
VERSION = 1

MODE_UNSET, MODE_INPUT, MODE_OUTPUT, MODE_INPUT_PULLUP, MODE_INPUT_PULLDOWN = -1, 0, 1, 2, 3
MODE_NAMES = {MODE_UNSET: "-", MODE_INPUT: "IN", MODE_OUTPUT: "OUT",
              MODE_INPUT_PULLUP: "IN_PU", MODE_INPUT_PULLDOWN: "IN_PD"}

I32 = ctypes.c_int32 * NUM_PINS
F32 = ctypes.c_float * NUM_PINS


class EmuShm(ctypes.Structure):
    _fields_ = [
        ("magic", ctypes.c_uint32),
        ("version", ctypes.c_uint32),
        ("paused", ctypes.c_int32),
        ("quit", ctypes.c_int32),
        ("in_driven", I32),
        ("in_digital", I32),
        ("in_analog", I32),
        ("in_pulse_us", I32),
        ("pin_mode", I32),
        ("out_level", F32),
        ("servo_us", I32),
        ("sketch_ms", ctypes.c_uint32),
        ("loop_count", ctypes.c_uint32),
        ("state", ctypes.c_int32),
    ]


NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class SketchProcess:
    """Runs a compiled sketch and connects it to a fresh shared-memory block."""

    def __init__(self, exe: Path, env_extra: dict[str, str]):
        size = ctypes.sizeof(EmuShm)
        if os.name == "nt":
            self.name = f"RobotEmu_{os.getpid()}_{int(time.time() * 1000) % 1000000}"
            self._mm = mmap.mmap(-1, size, tagname=self.name)
        else:  # no named mappings: both sides map the same file
            fd, self.name = tempfile.mkstemp(prefix="RobotEmu_")
            try:
                os.ftruncate(fd, size)
                self._mm = mmap.mmap(fd, size)
            finally:
                os.close(fd)
        self.shm = EmuShm.from_buffer(self._mm)
        ctypes.memset(ctypes.addressof(self.shm), 0, ctypes.sizeof(EmuShm))
        self.shm.magic = MAGIC
        self.shm.version = VERSION
        for i in range(NUM_PINS):
            self.shm.pin_mode[i] = MODE_UNSET

        self.output: "queue.Queue[tuple[str, str]]" = queue.Queue()  # ("serial"|"emu", text)
        env = dict(os.environ)
        env.update(env_extra)
        env["EMU_SHM"] = self.name
        self.proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env, cwd=str(exe.parent),
                                     creationflags=NO_WINDOW, bufsize=0)
        threading.Thread(target=self._pump, args=(self.proc.stdout, "serial"), daemon=True).start()
        threading.Thread(target=self._pump, args=(self.proc.stderr, "emu"), daemon=True).start()

    def _pump(self, stream, kind):
        # os.read returns whatever is available (up to 4 KB) instead of one byte;
        # the incremental decoder keeps UTF-8 characters split across reads intact.
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        fd = stream.fileno()
        while True:
            try:
                data = os.read(fd, 4096)
            except (OSError, ValueError):
                break
            if not data:
                break
            text = decoder.decode(data)
            if text:
                self.output.put((kind, text))
        if kind == "emu":
            self.output.put(("exit", ""))

    def alive(self) -> bool:
        return self.proc.poll() is None

    def send_serial(self, text: str):
        try:
            self.proc.stdin.write(text.encode("utf-8"))
            self.proc.stdin.flush()
        except OSError:
            pass

    def set_paused(self, paused: bool):
        self.shm.paused = 1 if paused else 0

    def stop(self):
        try:
            self.shm.quit = 1
            self.shm.paused = 0
            try:
                self.proc.wait(timeout=0.7)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)
        finally:
            try:
                self.proc.stdin.close()
            except OSError:
                pass

    def close(self):
        if self.alive():
            self.stop()
        # The ctypes view must go before the mmap can be closed.
        del self.shm
        try:
            self._mm.close()
        except BufferError:
            pass
        if os.name != "nt":
            try:
                os.unlink(self.name)
            except OSError:
                pass
