"""Copies the part of the installed MSYS2 (ucrt64) that is needed to compile a
sketch into build/toolchain, so that it can travel inside RobotEmulator.exe.

    python tools/make_toolchain.py ["C:/Program Files/msys64"]

On macOS and Linux it copies zig (the pip package "ziglang") instead.


MSYS2 itself is only read. Which headers belong to a package comes from
pacman's own file lists, which DLLs an .exe needs comes from objdump.
"""
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if sys.platform != "win32":
    spec = importlib.util.find_spec("ziglang")
    if not spec or not spec.origin:
        sys.exit("the zig compiler is missing: pip install ziglang (about 100 MB)")
    src, dst = Path(spec.origin).parent, ROOT / "build" / "toolchain" / "zig"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.py", "__pycache__", "doc"))
    total = sum(f.stat().st_size for f in dst.rglob("*") if f.is_file())
    print(f"{dst}: {total / 1e6:.0f} MB")
    sys.exit()

MSYS = Path(sys.argv[1] if len(sys.argv) > 1 else "C:/Program Files/msys64")
U = MSYS / "ucrt64"
OUT = ROOT / "build" / "toolchain"
DB = MSYS / "var" / "lib" / "pacman" / "local"

gcc = sorted((U / "lib/gcc/x86_64-w64-mingw32").iterdir())[-1].relative_to(U)  # lib/gcc/<target>/<version>

if OUT.exists():
    shutil.rmtree(OUT)

copied = set()


def copy(rel, required=True):
    rel = Path(rel)
    src = U / rel
    if not src.is_file():
        if required:
            sys.exit(f"missing: {src}")
        return
    dst = OUT / rel
    if rel not in copied:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.add(rel)


# programs (cc1 is for the .c files of third-party libraries)
PROGRAMS = ["bin/g++.exe", "bin/gcc.exe", "bin/as.exe", "bin/ld.exe",
            gcc / "cc1plus.exe", gcc / "cc1.exe", gcc / "collect2.exe", gcc / "liblto_plugin.dll"]
for p in PROGRAMS:
    copy(p)

# the DLLs they load, recursively; next to g++ and (cc1plus is started from there) next to cc1plus
def dlls_of(path):
    text = subprocess.run([str(U / "bin/objdump.exe"), "-p", str(path)], capture_output=True, text=True,
                          errors="replace").stdout
    return [n for n in re.findall(r"DLL Name: (\S+)", text) if (U / "bin" / n).is_file()]


todo, needed = [U / p for p in PROGRAMS], set()
while todo:
    for name in dlls_of(todo.pop()):
        if name not in needed:
            needed.add(name)
            todo.append(U / "bin" / name)
for name in sorted(needed):
    copy(Path("bin") / name)
    dst = OUT / gcc / name
    shutil.copy2(U / "bin" / name, dst)
print("DLLs:", ", ".join(sorted(needed)))

# gcc's own files
for pattern in ("*.o", "libgcc.a", "libgcc_eh.a", "include/**/*", "include-fixed/**/*"):
    for f in (U / gcc).glob(pattern):
        if f.is_file():
            copy(f.relative_to(U))

# headers: the C++ library and the Windows C runtime
for f in (U / "include/c++").rglob("*"):
    if f.is_file():
        copy(f.relative_to(U))
for pkg in ("headers", "winpthreads", "libwinpthread"):
    for d in DB.glob(f"mingw-w64-ucrt-x86_64-{pkg}-*"):
        for line in (d / "files").read_text(encoding="utf-8").splitlines():
            if line.startswith("ucrt64/include/") and line.endswith((".h", ".inl", ".c", ".hxx", ".def")):
                copy(line[len("ucrt64/"):], required=False)

# libraries for "g++ -static ... -lws2_32 -lwinmm"
for name in ("crt2.o", "crt2u.o", "crtbegin.o", "crtend.o", "default-manifest.o"):
    copy(Path("lib") / name, required=False)
for name in ("mingw32", "mingwex", "moldname", "ucrt", "ucrtbase", "msvcrt", "kernel32", "user32", "shell32", "advapi32",
             "ws2_32", "winmm", "pthread", "winpthread", "m", "stdc++", "stdc++fs", "supc++"):
    copy(Path("lib") / f"lib{name}.a", required=name in ("mingw32", "mingwex", "ucrt", "ws2_32", "winmm", "stdc++"))

# licences of what is shipped
for d in (U / "share/licenses").iterdir():
    if d.name in ("binutils", "crt", "gcc-libs", "gettext-runtime", "headers", "libiconv", "libwinpthread",
                  "winpthreads", "zlib", "zstd", "gcc", "gmp", "mpc", "mpfr", "isl"):
        for f in d.rglob("*"):
            if f.is_file():
                copy(f.relative_to(U))

total = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
print(f"{OUT}: {len(copied)} files, {total / 1e6:.0f} MB")
