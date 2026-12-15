"""Checks the translation table: four languages per key, the same {placeholders}
in each, every t("key") in the code exists, and no Russian text left in the code.

    python tools/check_i18n.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(errors="replace")
from emulator.i18n import ORDER, TEXTS  # noqa: E402

bad = []
for key, row in TEXTS.items():
    if len(row) != len(ORDER) or not all(row):
        bad.append(f"{key}: {len(row)} texts instead of {len(ORDER)}")
    fields = [sorted(re.findall(r"\{(\w+)\}", text)) for text in row]
    if any(f != fields[0] for f in fields):
        bad.append(f"{key}: placeholders differ {fields}")

used = set()
for f in (ROOT / "emulator").glob("*.py"):
    if f.name == "i18n.py":
        continue
    src = f.read_text(encoding="utf-8")
    for call in re.findall(r"\bt\(([^()]*)", src):
        used.update(k for k in re.findall(r"""["'](\w+)["']""", call) if k in TEXTS or call.strip(" \"'") == k)
    for n, line in enumerate(src.splitlines(), 1):
        if re.search("[А-Яа-яЁё]", line):
            bad.append(f"{f.name}:{n}: untranslated text: {line.strip()}")
bad += [f"unknown key: {k}" for k in sorted(used - set(TEXTS))]
quoted = "".join(f.read_text(encoding="utf-8") for f in (ROOT / "emulator").glob("*.py") if f.name != "i18n.py")
used |= {k for k in TEXTS if f'"{k}"' in quoted or k.startswith("hint_")}  # "hint_" + tool name
print("unused keys:", sorted(set(TEXTS) - used) or "none")
print("\n".join(bad) or f"OK: {len(TEXTS)} keys x {len(ORDER)} languages")
sys.exit(1 if bad else 0)
