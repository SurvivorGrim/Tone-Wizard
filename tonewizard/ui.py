"""Terminal output: colours, spinner, questions and the wizard."""
import os
import re
import shutil
import sys
import threading
import time

try:
    import readline                    # arrow keys, Home / End and earlier answers while typing
except ImportError:                    # Windows consoles do this by themselves
    readline = None

if os.name == "nt":
    os.system("")                      # switches the Windows console to colour mode
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
TTY = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
_c = lambda n: "\033[38;5;%dm" % n if TTY else ""
R = "\033[0m" if TTY else ""
B = "\033[1m" if TTY else ""
PURPLE, GOLD, DIM, GREEN, RED, CYAN = _c(141), _c(221), _c(245), _c(114), _c(203), _c(117)
ANSI = re.compile(r"\033\[[0-9;?]*[A-Za-z]")

WIZARD = r"""
                    /\
                   /  \            *        .
                  / *  \      .         *
                 /   *  \          ___
                /  *     \       .'   '.    *
            ___/__________\___   | (o)  |
           '-----.______.-----'  |  |   |
                 | o  o |        '. | .'
                 |  __  |          |||
                /|\/~~\/|\         |||     .
              /` | |||| | `\_______|||_
             /   \ |||| /    ______|||_)
            /  /\ \||||/ /\ (_)    |||
           /  /  \ \||/ /  \__,.---|||--.
          (__/    | \/ |     (   o ===   )
             \    |    |      ) .-----. (
              \   | *  |     (  | === |  )
               )  |  * |      \ '-----' /
              /___|____|\      '-------'
"""


def out(s="", end="\n"):
    s = str(s)
    print(s if TTY else ANSI.sub("", s), end=end, flush=True)


def banner(version):
    for i, l in enumerate(WIZARD.strip("\n").splitlines()):
        out((PURPLE if i < 8 else CYAN if i < 14 else GOLD) + l + R)
    out()
    out("        %s%sT O N E   W I Z A R D%s   %sv%s%s" % (B, GOLD, R, DIM, version, R))
    out("        %sname a song, get the snapshots  -  HX Stomp%s" % (DIM, R))
    out()


def width():
    return max(50, min(100, shutil.get_terminal_size((90, 24)).columns - 2))


def wrap(text, indent="  ", color=""):
    for para in str(text).split("\n"):
        line = ""
        for w in para.split():
            if len(line) + len(w) + 1 > width() - len(indent):
                out(indent + color + line + R)
                line = w
            else:
                line = (line + " " + w).strip()
        out(indent + color + line + R)


def say(t):
    wrap(t)


def wizard(t):
    out()
    out("%s%s~*%s" % (B, PURPLE, R))
    wrap(t, "   ")


def info(t):
    wrap(t, "  ", DIM)


def ok(t):
    wrap("+ " + t, "  ", GREEN)


def warn(t):
    wrap("! " + t, "  ", GOLD)


def err(t):
    wrap("x " + t, "  ", RED)


def head(t):
    out()
    out("%s%s== %s %s%s" % (B, PURPLE, t, "=" * max(3, width() - len(t) - 6), R))


def ask(q, default=""):
    d = " %s[%s]%s" % (DIM, default, R) if default else ""
    out("  %s%s%s%s" % (B, q, R, d))
    try:
        a = input("  > ")              # a plain prompt: colours in it would confuse the line editor
    except EOFError:
        raise KeyboardInterrupt
    return clean(a) or default


def clean(typed):
    """Without the codes that keys like the arrows leave behind in terminals without line editing."""
    return re.sub(r"[\x00-\x1f\x7f]", " ", re.sub(r"\x1b(?:\[[0-9;?]*[A-Za-z~]|O[A-Za-z])", "", typed)).strip()


YES, NO = {"y", "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go", "do it", "yes please"}, {"n", "no", "nope", "nah", "not now", "no thanks"}


def yes_or_text(q, default=True):
    """True, False, or whatever else was typed, so a remark is never mistaken for a no."""
    a = ask(q + (" (Y/n)" if default else " (y/N)"))
    k = a.lower().strip(" .!")
    return default if not k else True if k in YES else False if k in NO else a


def yes(q, default=True):
    while True:
        a = yes_or_text(q, default)
        if isinstance(a, bool):
            return a
        warn("please answer y or n")


def choose(q, options, default=1):
    """Numbered list; returns the index."""
    for i, o in enumerate(options, 1):
        out("   %s%d%s  %s" % (GOLD, i, R, o))
    while True:
        a = ask(q, str(default))
        if a.isdigit() and 1 <= int(a) <= len(options):
            return int(a) - 1
        warn("type a number from 1 to %d" % len(options))


def bar(frac, n=24):
    k = int(max(0, min(1, frac)) * n)
    return "[" + "#" * k + "-" * (n - k) + "]"


class Spinner:
    FRAMES = ["*    ", " *   ", "  *  ", "   * ", "    *", "   * ", "  *  ", " *   "]

    def __init__(self, text):
        self.text, self.detail, self.stop, self.t0 = text, "", threading.Event(), time.time()

    def _run(self):
        i = 0
        while not self.stop.wait(0.12):
            i += 1
            l = "  %s%s%s %s %s(%ds%s)%s" % (GOLD, self.FRAMES[i % 8], R, self.text, DIM, time.time() - self.t0,
                                          ", " + self.detail if self.detail else "", R)
            out("\r\033[2K" + l, end="")

    def __enter__(self):
        if TTY:
            self.th = threading.Thread(target=self._run, daemon=True)
            self.th.start()
        else:
            out("  ... " + self.text)
        return self

    def __exit__(self, *a):
        self.stop.set()
        if TTY:
            self.th.join()
            out("\r\033[2K", end="")
