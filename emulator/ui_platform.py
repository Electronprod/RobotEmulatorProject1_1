"""What differs between Windows, macOS and Linux in the window."""
from __future__ import annotations

import os
import sys
import tkinter as tk

MAC = sys.platform == "darwin"
WINDOWS = os.name == "nt"

if WINDOWS:
    MONO, MONO_SIZE, SYMBOL = "Consolas", 9, "Segoe UI"
elif MAC:
    MONO, MONO_SIZE, SYMBOL = "Menlo", 11, "Helvetica Neue"  # a point is smaller on macOS
else:
    MONO, MONO_SIZE, SYMBOL = "DejaVu Sans Mono", 9, "DejaVu Sans"

# The right button is number 2 in Tk for macOS up to 8.6 and number 3 elsewhere (and in Tk 9).
RIGHT_BUTTONS = (2, 3) if MAC else (3,)

# Windows virtual-key codes of W S A D Q E: the same whatever layout is active
_VK_LETTERS = {87: "w", 83: "s", 65: "a", 68: "d", 81: "q", 69: "e"}
# Cyrillic, Greek and Arabic letters on the same physical keys. Used where the
# key code is not known to be reliable (macOS, Linux).
_LAYOUTS = {"w": "\u0446\u03c2\u0635", "s": "\u044b\u03c3\u0633", "a": "\u0444\u03b1\u0634", "d": "\u0432\u03b4\u064a", "q": "\u0439\u0636", "e": "\u0443\u03b5\u062b"}
_BY_CHAR = {c: latin for latin, chars in _LAYOUTS.items() for c in chars}
_pressed: dict[int, str] = {}  # key code -> name


def key_name(e) -> str:
    """Name of the pressed or released key, with the letter keys independent of
    the keyboard layout. A release event carries no character, so it gets the
    name its press had."""
    if WINDOWS and e.keycode in _VK_LETTERS:
        return _VK_LETTERS[e.keycode]
    if str(e.type) == "KeyRelease" or e.type == tk.EventType.KeyRelease:
        return _pressed.pop(e.keycode, e.keysym.lower())
    name = _BY_CHAR.get((e.char or "").lower(), e.keysym.lower())
    _pressed[e.keycode] = name
    return name


def prepare_root(root: tk.Tk, on_quit) -> None:
    """Called once, right after the window is created."""
    if MAC:
        try:  # the field and the text boxes have light colours of their own
            root.tk.call("::tk::unsupported::MacWindowStyle", "appearance", root, "aqua")
        except tk.TclError:
            pass
        try:  # Cmd-Q and Dock > Quit must close the sketch too
            root.createcommand("::tk::mac::Quit", on_quit)
        except tk.TclError:
            pass


def maximise(root: tk.Tk) -> None:
    try:
        root.state("zoomed")
    except tk.TclError:
        try:
            root.attributes("-zoomed", True)
        except tk.TclError:
            pass
