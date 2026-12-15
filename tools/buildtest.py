"""Builds small sketches made of several files, runs them and compares what they
print. Covers the built-in preprocessor and rebuilding after edits.

    python tools/buildtest.py
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(errors="replace")
from emulator import builder  # noqa: E402

TMP = tempfile.TemporaryDirectory(prefix="emu", ignore_cleanup_errors=True)
WORK = Path(TMP.name)
builder.BUILD_DIR = WORK / "build"
CFG = {"preprocessor": "built-in"}
LOOP = "\nvoid loop() { delay(10); }\n"
ok = True


def sketch(name, files):
    for rel, text in files.items():
        f = WORK / name / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return WORK / name


def run(folder):
    exe = builder.build(folder, CFG, log=lambda m: None)
    env = {k: v for k, v in os.environ.items() if k != "EMU_SHM"}
    p = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    timer = threading.Timer(5, p.kill)  # if it never prints
    timer.start()
    line = p.stdout.readline().decode().strip()
    timer.cancel()
    p.kill()
    p.wait()
    return line


def check(label, folder, expected):
    global ok
    try:
        got = run(folder)
    except builder.BuildError as e:
        got = "build failed: " + next((ln for ln in str(e).splitlines() if "error" in ln or "undefined" in ln), str(e))
    ok &= got == expected
    print(("PASS " if got == expected else "FAIL ") + label + ("" if got == expected else f": {got!r}"))


def case(label, name, expected, **files):
    check(label, sketch(name, {k.replace("__", "/").replace("_dot_", "."): v for k, v in files.items()}), expected)


case("function in another .ino", "A", "7", A_dot_ino="void setup() { Serial.println(seven()); }" + LOOP,
     Z_dot_ino="int seven() { return 7; }\n")
case("own struct as a parameter in another .ino", "B", "3",
     B_dot_ino="struct P { int x; };\nvoid setup() { P p{3}; show(p); }" + LOOP,
     Z_dot_ino="void show(P p) { Serial.println(p.x); }\n")
case("own enum as a parameter and result", "C", "1",
     C_dot_ino="enum Dir { LEFTX, RIGHTX };\nvoid setup() { Serial.println((int)flip(LEFTX)); }\n"
               "Dir flip(Dir d) { return d == LEFTX ? RIGHTX : LEFTX; }" + LOOP)
case("parameters on several lines, with comments", "D", "3", D_dot_ino="void setup() { big(1, 2); }" + LOOP,
     Z_dot_ino="void big(int a,  // first {\n         /* second; */ int b)\n{\n  Serial.println(a + b);\n}\n")
case("default argument", "E", "4", E_dot_ino="void setup() { def(1); }" + LOOP,
     Z_dot_ino="void def(int a, int b = 3) { Serial.println(a + b); }\n")
case("default argument that is a string with brackets", "F", "){", F_dot_ino="void setup() { say(); }" + LOOP,
     Z_dot_ino='void say(const char *s = "){") { Serial.println(s); }\n')
case("braces in strings, comments and characters", "G", "ok",
     G_dot_ino="// {\n/* { */\nconst char *s = \"{{\"; char c = '{';\nvoid setup() { Serial.println(word2()); }" + LOOP,
     Z_dot_ino='const char *word2() { return "ok"; }\n')
case("class with methods, lambda, array, namespace", "H", "12",
     H_dot_ino="class K { public: int v; K(int a) : v(a) {} int get() { return v; } int out(); };\n"
               "int K::out() { return v * 2; }\nauto add = [](int a) { return a + 1; };\nint arr[] = {1, 2};\n"
               "namespace n { int f() { return 1; } }\nvoid setup() { K k(5); Serial.println(k.out() + arr[1] * last()); }" + LOOP,
     Z_dot_ino="int last() { return 1; }\n")
case("template, reference, pointer and array parameters", "I", "9",
     I_dot_ino="void setup() { int a[2] = {4, 5}; int s = 0; total(a, s); Serial.println(twice(s) / 2); }" + LOOP,
     Z_dot_ino="void total(int a[], int &s) { s = a[0] + a[1]; }\ntemplate <class T> T twice(T x) { return x + x; }\n")
case("code in src/ and deeper", "J", "11",
     J_dot_ino='#include "src/m.h"\nvoid setup() { Serial.println(m() + deep()); }' + LOOP,
     src__m_dot_h="int m();\nint deep();\n", src__m_dot_cpp="int m() { return 5; }\n",
     src__sub__d_dot_cpp='#include "../m.h"\nint deep() { return 6; }\n')
case("C file next to the sketch", "L", "8",
     L_dot_ino='extern "C" int cfun(void);\nvoid setup() { Serial.println(cfun()); }' + LOOP,
     f_dot_c="int cfun(void) { return 8; }\n")
case("file saved with a BOM", "M", "2", M_dot_ino="﻿void setup() { Serial.println(2); }" + LOOP)

case("struct, enum and typedef defined in a LATER .ino", "P", "16",
     P_dot_ino="void setup() { Serial.println(plain(1) + 0); }" + LOOP,
     Y_dot_ino="int plain(int a) { return a + useGain(5); }\n",
     Q_dot_ino="struct Gain { float p; };\nenum class Mode : uint8_t { M1x, M2x };\ntypedef struct { int q; } Old;\n"
               "int useGain(int e) { Gain g{2}; Old o{1}; return apply(g, Mode::M2x, o, e); }\n"
               "int apply(Gain g,\n          Mode m, Old o, float e = 2) { return g.p * e + (int)m + o.q + 3; }\n")
case("class from a header that only a later .ino includes", "R", "6",
     R_dot_ino="void setup() { Serial.println(six()); }" + LOOP,
     pid_dot_h="#pragma once\nclass Pid { public: int k = 2; };\n",
     X_dot_ino='#include "pid.h"\nPid pid1;\nint six() { return run(pid1, 3); }\n'
               'int run(Pid &p, int e) { return p.k * e; }\n')
case("library that only a later .ino includes", "S", "0",
     S_dot_ino="void setup() { Serial.println(srv()); }" + LOOP,
     X_dot_ino="#include <Servo.h>\nServo s1;\nint srv() { return state(s1); }\n"
               "int state(Servo &s) { return s.attached(); }\n")
case("escapes and raw strings, # lines continued with a backslash", "U", "21",
     U_dot_ino='const char *a1 = "n \\" { n"; const char *a2 = "\\\\"; char q = \'\\\'\'; char n2 = \'\\n\';\n'
               'const char *raw = R"x( ")" { )x";\n#define BODY(v) { \\\n  return v; \\\n\nint m() BODY(1\n+ 0) }\n'
               'void setup() { Serial.println(tail("n {") + m()); }' + LOOP,
     Z_dot_ino='int tail(const char *s = "\\"){") { return 20; }\n')

# the line number in an error must still be the one in the .ino
bad = sketch("N", {"N.ino": "int a;\nvoid setup() {\n  nonsense();\n}" + LOOP, "Z.ino": "int z() {\n  return qq;\n}\n"})
try:
    builder.build(bad, CFG, log=lambda m: None)
    msg = ""
except builder.BuildError as e:
    msg = str(e)
right = "N.ino:3:" in msg and "Z.ino:2:" in msg
ok &= right
print(("PASS " if right else "FAIL ") + "error messages point at the right lines")

# edits
d = sketch("O", {"O.ino": "int val();\nvoid setup() { Serial.println(val()); }" + LOOP,
                 "v.h": "#define V 1\n", "c.cpp": '#include "v.h"\nint val() { return V; }\n'})
check("header used by a .cpp", d, "1")
before = builder.watched_files(d)
(d / "v.h").write_text("#define V 2\n")
check("rebuild after editing only the header", d, "2")
old = time.time() - 100000
(d / "v.h").write_text("#define V 3\n")
os.utime(d / "v.h", (old, old))
check("rebuild after copying an OLDER header over it", d, "3")
(d / "src").mkdir()
(d / "src" / "new.hpp").write_text("\n")
seen = builder.watched_files(d)
noticed = seen != before and any(k.endswith("new.hpp") for k in seen)
ok &= noticed
print(("PASS " if noticed else "FAIL ") + "new file in src/ is noticed")

print("ALL PASS" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
