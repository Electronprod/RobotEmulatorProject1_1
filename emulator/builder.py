"""Turns an Arduino sketch folder into a program that runs against the
emulator core (core/*.cpp) instead of the real Feather M0 hardware.

Steps:
  1. arduino-cli --preprocess  -> one .cpp with Arduino's auto prototypes
     (falls back to a simple built-in preprocessor if arduino-cli is missing)
  2. a C++ compiler (MinGW g++ on Windows, zig c++ on macOS) compiles the
     sketch, the core and any extra third-party libraries the sketch uses
The sketch folder itself is only ever read.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .i18n import t
from .paths import BUILD_DIR, FROZEN, RES, runtime


# Libraries the emulator provides itself (the real ones talk to hardware).
SHIMMED_LIBS = {"wifi101", "spi", "wire", "servo", "adafruit_zerodma"}

CXXFLAGS = ["-std=gnu++17", "-O1", "-funsigned-char", "-w"]
CORE_CXXFLAGS = ["-std=gnu++17", "-O2", "-funsigned-char", "-Wall", "-Wno-unused-parameter"]
CFLAGS = ["-std=gnu11", "-O1", "-funsigned-char", "-w"]
if os.name == "nt":
    LDFLAGS = ["-static", "-lws2_32", "-lwinmm"]
else:
    LDFLAGS = [] if sys.platform == "darwin" else ["-pthread"]
EXE = ".exe" if os.name == "nt" else ""

NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class BuildError(Exception):
    pass


# ---------------------------------------------------------------------------
#  Tool discovery
# ---------------------------------------------------------------------------
def find_arduino_cli(configured: str | None = None) -> str | None:
    cands = []
    if configured:
        cands.append(configured)
    which = shutil.which("arduino-cli")
    if which:
        cands.append(which)
    local = os.environ.get("LOCALAPPDATA", "")
    cands += [
        os.path.join(local, r"Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"),
        r"C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe",
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def find_compiler(configured: str | None = None) -> list[str] | None:
    """The command that compiles C++: [".../g++.exe"], or [".../zig", "c++"]."""
    cands: list[str] = []
    if configured:
        cands.append(configured)
    if os.name == "nt":
        if FROZEN:
            cands.append(str(runtime() / "toolchain" / "bin" / "g++.exe"))
        for base in (r"C:\Program Files\msys64", r"C:\msys64"):
            for env in ("ucrt64", "mingw64", "clang64"):
                cands.append(os.path.join(base, env, "bin", "g++.exe"))
        cands.append(shutil.which("g++") or "")
    else:
        toolchain = runtime() / "toolchain" if FROZEN else RES / "build" / "toolchain"
        cands.append(str(toolchain / "zig" / "zig"))
        spec = importlib.util.find_spec("ziglang")  # pip install ziglang
        if spec and spec.origin:
            cands.append(str(Path(spec.origin).with_name("zig")))
        # Without the Xcode tools /usr/bin/clang++ only opens an "install" dialog.
        if sys.platform != "darwin" or subprocess.run(["xcode-select", "-p"], capture_output=True).returncode == 0:
            cands += [shutil.which("clang++") or "", shutil.which("g++") or ""]
    for c in cands:
        if c and os.path.isfile(c):
            return [c, "c++"] if _is_zig([c]) else [c]
    return None


def _is_zig(cxx: list[str]) -> bool:
    return Path(cxx[0]).stem == "zig"


def _c_compiler(cxx: list[str]) -> list[str]:
    if _is_zig(cxx):
        return [cxx[0], "cc"]
    p = Path(cxx[0])
    return [str(p.with_name(p.name.replace("clang++", "clang").replace("g++", "gcc")))]


def _extra_flags(cxx: list[str]) -> list[str]:
    """g++ lets careless code pass with -fpermissive; clang (zig, macOS) has no such switch."""
    if _is_zig(cxx):
        # zig turns undefined behaviour into a crash unless told otherwise
        return ["-Wno-c++11-narrowing", "-fno-sanitize=undefined"]
    if sys.platform == "darwin" or "clang" in Path(cxx[0]).name:
        return ["-Wno-c++11-narrowing"]
    return ["-fpermissive"]


def _tool_env(cxx: list[str]) -> dict:
    # The MinGW compiler must find its own DLLs first (Git for Windows ships
    # different versions of some of them, which makes cc1plus fail silently).
    env = dict(os.environ)
    env["PATH"] = str(Path(cxx[0]).parent) + os.pathsep + env.get("PATH", "")
    if FROZEN:  # temporary files on a path the assembler can open (see paths.py)
        tmp = BUILD_DIR / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        env["TMP"] = env["TEMP"] = str(tmp)
    if _is_zig(cxx):
        env["ZIG_GLOBAL_CACHE_DIR"] = env["ZIG_LOCAL_CACHE_DIR"] = str(BUILD_DIR / "zig-cache")
    return env


def _run(cmd: list[str], env: dict | None = None, cwd: str | None = None) -> tuple[int, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, cwd=cwd, creationflags=NO_WINDOW)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# ---------------------------------------------------------------------------
#  Preprocessing
# ---------------------------------------------------------------------------
def sketch_files(sketch_dir: Path) -> list[Path]:
    """Arduino order: the .ino named like the folder first, then the rest A-Z."""
    inos = sorted(sketch_dir.glob("*.ino"), key=lambda p: p.name.lower())
    main = [p for p in inos if p.stem.lower() == sketch_dir.name.lower()]
    rest = [p for p in inos if p not in main]
    return main + rest


def preprocess_with_cli(cli: str, fqbn: str, sketch_dir: Path, out_dir: Path) -> tuple[str, list[Path]]:
    pp_dir = out_dir / "arduino-cli"
    cmd = [cli, "compile", "-b", fqbn, "--preprocess", "--build-path", str(pp_dir), str(sketch_dir)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW)
    if p.returncode != 0 or "#include" not in (p.stdout or ""):
        raise BuildError("arduino-cli preprocess failed:\n" + (p.stderr or "") + (p.stdout or ""))
    libs: list[Path] = []
    cache = pp_dir / "libraries.cache"
    if cache.is_file():
        try:
            for entry in json.loads(cache.read_text(encoding="utf-8")):
                libs.append(Path(entry))
        except (ValueError, OSError):
            pass
    return p.stdout, libs


_SOURCES = (".cpp", ".c")
_HEADERS = (".h", ".hpp", ".hh", ".inl", ".ipp", ".tpp")
_KEYWORDS = {"if", "for", "while", "switch", "return", "else", "do", "case", "sizeof", "catch",
             "__attribute__", "decltype", "alignas", "noexcept"}


def local_files(sketch_dir: Path) -> tuple[list[Path], list[Path]]:
    """(.cpp/.c files, headers) that belong to the sketch: the ones next to the
    .ino files and, as in the Arduino IDE, everything below src/."""
    files = list(sketch_dir.glob("*")) + list((sketch_dir / "src").rglob("*"))
    files = sorted(p for p in files if p.is_file())
    return ([p for p in files if p.suffix.lower() in _SOURCES], [p for p in files if p.suffix.lower() in _HEADERS])


def watched_files(sketch_dir: Path) -> dict[str, float]:
    """Everything that should trigger a rebuild, with its modification time."""
    srcs, headers = local_files(sketch_dir)
    return {str(p): p.stat().st_mtime for p in sketch_files(sketch_dir) + srcs + headers}


_BLANK_RE = re.compile(
    r'//[^\n]*|/\*.*?\*/'                                   # comments
    r'|R"([^()\\ ]{0,16})\(.*?\)\1"'                        # raw strings
    r'|"(?:\\.|[^"\\\n])*"|' r"'(?:\\.|[^'\\\n])*'"         # strings, characters
    r'|^[ \t]*\#(?:\\\r?\n|[^\n])*',                        # preprocessor lines
    re.S | re.M)


def _blank(text: str) -> tuple[str, str]:
    """(text without comments, the same also without strings and # lines).
    Both keep every character position, removed parts become spaces."""
    def spaces(m):
        return re.sub(r"[^\n]", " ", m.group())

    no_comments = _BLANK_RE.sub(lambda m: spaces(m) if m.group().startswith(("//", "/*")) else m.group(), text)
    return no_comments, _BLANK_RE.sub(spaces, text)


def _functions(text: str) -> list[tuple[int, int, str]]:
    """(start, end of its header, prototype) of every function defined at the top level."""
    readable, masked = _blank(text)
    # "# lines" end whatever came before them
    directives = [m.end() for m in _BLANK_RE.finditer(text) if m.group().lstrip().startswith("#")]
    found, depth, start = [], 0, 0
    for i, c in enumerate(masked):
        if c == "{":
            if depth == 0:
                begin = max([start] + [d for d in directives if d <= i])
                begin += len(masked[begin:i]) - len(masked[begin:i].lstrip())
                proto = _prototype(masked[begin:i], readable[begin:i])
                if proto:
                    found.append((begin, i, proto))
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                start = i + 1
        elif c == ";" and depth == 0:
            start = i + 1
    return found


def _prototype(masked: str, readable: str) -> str | None:
    head = re.sub(r"\b(?:override|final)\b", "", masked).rstrip()
    head = re.sub(r"\)\s*noexcept$", ")", head)
    if not head.endswith(")"):
        return None
    depth = 0
    for k in range(len(head) - 1, -1, -1):  # the "(" that belongs to the last ")"
        depth += (head[k] == ")") - (head[k] == "(")
        if depth == 0:
            break
    else:
        return None
    m = re.search(r"([A-Za-z_]\w*)\s*$", head[:k])
    if not m or m.group(1) in _KEYWORDS:
        return None
    before = head[:m.start()].strip()
    # no return type: a macro such as ISR(x); "::": a method; "=": a lambda
    if not before or before.endswith(("::", ".", ",", "(")) or "=" in before or before.startswith("extern"):
        return None
    return re.sub(r"\s+", " ", readable).strip() + ";"


def _without_defaults(text: str, masked: str, begin: int, end: int) -> str:
    """Blanks "= value" in the parameters of one function definition, keeping all positions."""
    depth, erase, out = 0, False, list(text)
    for i in range(begin, end):
        c = masked[i]
        depth += (c in "([") - (c in ")]")
        if c == "=" and depth == 1:
            erase = True
        elif (c == "," and depth == 1) or depth == 0:
            erase = False
        if erase and out[i] != "\n":
            out[i] = " "
    return "".join(out)


_BUILTIN_TYPES = set("""void bool char int short long float double signed unsigned const volatile static inline auto
    byte word boolean String size_t int8_t int16_t int32_t int64_t uint8_t uint16_t uint32_t uint64_t
    struct class enum union typename template constexpr""".split())
_TYPE_RE = re.compile(
    r"\b(?:struct|class|union|enum(?:\s+(?:class|struct))?)\s+([A-Za-z_]\w*)\s*(?:final\s*)?(?::[^;{]*)?\{"
    r"|\btypedef\b[^;{]*(?:\{[^{}]*\})?[^;{]*?\b([A-Za-z_]\w*)\s*(?:\[[^\]]*\]\s*)?;"
    r"|\busing\s+([A-Za-z_]\w*)\s*=")
_INCLUDE_RE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*([<"])([^>"\n]+)[>"]', re.M)


def _type_names(text: str) -> list[tuple[str, int]]:
    return [(m.group(1) or m.group(2) or m.group(3), m.start()) for m in _TYPE_RE.finditer(_blank(text)[1])]


def _used_types(proto: str) -> set[str]:
    """Names in a prototype that can be types: not the function, the
    parameter names or the default values."""
    proto = re.sub(r'"(?:\\.|[^"\\])*"|' r"'(?:\\.|[^'\\])*'", "0", proto)
    m = re.match(r"(.*?)([A-Za-z_]\w*)\s*\((.*)\)\s*;$", proto, re.S)
    if not m:
        return set()
    names = set(re.findall(r"[A-Za-z_]\w*", m.group(1)))
    for param in m.group(3).split(","):
        words = [w for w in re.findall(r"[A-Za-z_]\w*", param.split("=")[0])]
        names.update(words[:-1] if len(words) > 1 else words)
    return names - _BUILTIN_TYPES


def preprocess_builtin(sketch_dir: Path) -> str:
    """Joins the .ino files and declares their functions in advance: before the
    first function of the sketch, like the Arduino IDE, or, if a function uses
    a type that only appears later, before the first function after that type."""
    texts = [(f, f.read_text(encoding="utf-8-sig", errors="replace")) for f in sketch_files(sketch_dir)]
    functions = []
    for k, (f, text) in enumerate(texts):
        masked = _blank(text)[1]
        for pos, end, proto in _functions(text):
            functions.append((k, pos, proto))
            if "=" in proto:
                texts[k] = (f, _without_defaults(texts[k][1], masked, pos, end))
    types: dict[str, tuple[int, int]] = {}     # name -> where it becomes known
    own_includes: dict[int, int] = {}          # file -> last #include no earlier file has
    seen: set[str] = set()
    for k, (_, text) in enumerate(texts):
        for name, pos in _type_names(text):
            types.setdefault(name, (k, pos))
        for m in _INCLUDE_RE.finditer(text):
            if m.group(2) in seen:
                continue
            seen.add(m.group(2))
            own_includes[k] = m.end()
            header = sketch_dir / m.group(2)
            if header.is_file():
                for name, _ in _type_names(header.read_text(encoding="utf-8-sig", errors="replace")):
                    types[name] = min(types.get(name, (k, m.end())), (k, m.end()))

    inserts: dict[tuple[int, int], list[str]] = {}
    for k, pos, proto in functions:
        known = (0, -1)
        for name in _used_types(proto):
            # a type we have not found comes from a library: its #include may be in this file
            known = max(known, types.get(name, (k, own_includes[k]) if k in own_includes else known))
        place = next(((k2, p2) for k2, p2, _ in functions if (k2, p2) > known), (k, pos))
        inserts.setdefault(min(place, (k, pos)), []).append(proto)

    out = ["#include <Arduino.h>\n"]
    for k, (f, text) in enumerate(texts):
        path = str(f).replace("\\", "\\\\")
        for (_, pos), protos in sorted((i for i in inserts.items() if i[0][0] == k), reverse=True):
            line = text.count("\n", 0, pos) + 1
            text = text[:pos] + "\n" + "\n".join(protos) + f'\n#line {line} "{path}"\n' + text[pos:]
        out.append(f'#line 1 "{path}"\n{text}\n')
    return "".join(out)


# ---------------------------------------------------------------------------
#  Compile
# ---------------------------------------------------------------------------
def _hash(*items) -> str:
    h = hashlib.sha1()
    for it in items:
        h.update(str(it).encode())
    return h.hexdigest()[:12]


def _digest(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def _compile(cxx: list[str], env: dict, src: Path, obj: Path, flags: list[str], includes: list[Path]) -> None:
    obj.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix == ".c":
        cmd = _c_compiler(cxx) + CFLAGS + [x for x in _extra_flags(cxx) if x.startswith("-fno-sanitize")]
        cmd += ["-x", "c"]
    else:
        cmd = cxx + flags
    cmd += [f"-I{p}" for p in includes] + ["-c", str(src), "-o", str(obj)]
    code, out = _run(cmd, env=env)
    if code != 0:
        raise BuildError(out.strip() or f"compiler failed on {src}")


def _core_objects(cxx: list[str], env: dict, core: Path, log) -> list[Path]:
    flags = CORE_CXXFLAGS + [x for x in _extra_flags(cxx) if x.startswith("-fno-sanitize")]
    out_dir = BUILD_DIR / ("core_" + _hash(cxx, flags))
    objs = []
    headers_mtime = max(p.stat().st_mtime for p in core.rglob("*.h"))
    for src in sorted(core.glob("*.cpp")):
        if src.stem in ("emu_platform", "emu_platform_posix") and (os.name == "nt") == src.stem.endswith("posix"):
            continue  # the other operating system's
        obj = out_dir / (src.stem + ".o")
        if not obj.exists() or obj.stat().st_mtime < max(src.stat().st_mtime, headers_mtime):
            log(f"  core: {src.name}")
            _compile(cxx, env, src, obj, flags, [core])
        objs.append(obj)
    return objs


def _library_sources(lib_dir: Path) -> tuple[list[Path], list[Path]]:
    """Returns (include dirs, source files) of an Arduino library folder."""
    if (lib_dir / "src").is_dir() and lib_dir.name != "src":
        lib_dir = lib_dir / "src"
    if lib_dir.name == "src":
        srcs = [p for p in lib_dir.rglob("*") if p.suffix in (".cpp", ".c")]
        return [lib_dir], srcs
    srcs = [p for p in lib_dir.glob("*") if p.suffix in (".cpp", ".c")]
    util = lib_dir / "utility"
    if util.is_dir():
        srcs += [p for p in util.glob("*") if p.suffix in (".cpp", ".c")]
    return [lib_dir, util] if util.is_dir() else [lib_dir], srcs


def _is_shimmed(lib_path: Path) -> bool:
    parts = [p.lower() for p in lib_path.parts]
    if "cores" in parts or "variants" in parts:
        return True
    name = lib_path.name.lower()
    if name == "src":
        name = lib_path.parent.name.lower()
    return name in SHIMMED_LIBS


def build(sketch_dir: str | Path, cfg: dict, log=print) -> Path:
    sketch_dir = Path(sketch_dir).resolve()
    if not sketch_dir.is_dir():
        raise BuildError(t("b_no_folder", path=sketch_dir))
    if not sketch_files(sketch_dir):
        raise BuildError(t("b_no_ino", path=sketch_dir))

    core = runtime(lambda key: log(t(key))) / "core"
    cxx = find_compiler(cfg.get("gxx"))
    if not cxx:
        raise BuildError(t("b_no_gxx"))
    env = _tool_env(cxx)
    flags = CXXFLAGS + _extra_flags(cxx)

    out_dir = BUILD_DIR / ("sketch_" + _hash(sketch_dir))
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. preprocess
    libs: list[Path] = []
    cli = find_arduino_cli(cfg.get("arduino_cli"))
    use_cli = cfg.get("preprocessor", "arduino-cli") == "arduino-cli" and cli
    if use_cli:
        log(t("b_pp_cli"))
        try:
            code, libs = preprocess_with_cli(cli, cfg.get("fqbn", "adafruit:samd:adafruit_feather_m0"),
                                             sketch_dir, out_dir)
        except BuildError as e:
            log(str(e).strip())
            log(t("b_pp_fallback"))
            code = preprocess_builtin(sketch_dir)
    else:
        log(t("b_pp_builtin"))
        code = preprocess_builtin(sketch_dir)
    sketch_cpp = out_dir / "sketch.cpp"
    sketch_cpp.write_text(code, encoding="utf-8")

    # 2. core
    log(t("b_core"))
    objs = _core_objects(cxx, env, core, log)

    # 3. extra libraries (anything the sketch uses that we do not emulate)
    includes = [core]
    lib_srcs: list[Path] = []
    for lib in libs:
        if _is_shimmed(lib) or not lib.is_dir():
            continue
        inc, srcs = _library_sources(lib)
        includes += inc
        lib_srcs += srcs
        log("  " + t("b_lib", path=lib))
    # .cpp/.c files next to the .ino files and below src/ are part of the sketch.
    # The object's name contains everything it was made from, so an edited
    # header can never leave an old object behind.
    local_srcs, headers = local_files(sketch_dir)
    includes.insert(1, sketch_dir)
    shared = _hash(*(str(h) + _digest(h) for h in headers + sorted(core.rglob("*.h"))), cxx, flags, libs)

    for src in lib_srcs + local_srcs:
        name = f"{src.stem}_{_hash(src)}_"
        obj = out_dir / "obj" / f"{name}{_hash(shared, _digest(src))}.o"
        if not obj.exists():
            for old in (out_dir / "obj").glob(f"{name}*.o"):
                old.unlink(missing_ok=True)
            log("  " + t("b_file", name=src.name))
            try:
                _compile(cxx, env, src, obj, flags, includes)
            except BuildError as e:
                raise BuildError(_explain(str(e)))
        objs.append(obj)

    # 4. sketch
    log(t("b_sketch"))
    sketch_obj = out_dir / "sketch.o"
    try:
        _compile(cxx, env, sketch_cpp, sketch_obj, flags, includes)
    except BuildError as e:
        raise BuildError(_explain(str(e)))

    # 5. link
    # A new file name every build: the previous .exe may still be running
    # (Windows locks it), e.g. when rebuilding on save.
    for old in out_dir.glob(f"sketch_[0-9]*{EXE}"):
        try:
            old.unlink()
        except OSError:
            pass  # still running; removed by a later build
    exe = out_dir / f"sketch_{int(time.time() * 1000)}{EXE}"
    log(t("b_link"))
    code_, out = _run(cxx + ["-o", str(exe), str(sketch_obj)] + [str(o) for o in objs] + LDFLAGS, env=env)
    if code_ != 0:
        raise BuildError(_explain(out))
    log(t("b_ok", path=exe))
    return exe


def _explain(msg: str) -> str:
    hints = []
    if re.search(r"No such file or directory|file not found", msg) and ".h" in msg:
        hints.append(t("b_hint_header"))
    if re.search(r"PORT->|REG_|TCC\d|SERCOM|was not declared.*(PORT|REG_|TC\d)|undeclared identifier '(PORT|REG_|TC\d)", msg):
        hints.append(t("b_hint_regs"))
    return msg.strip() + "".join(f"\n\n{t('b_hint')} {h}" for h in hints)
