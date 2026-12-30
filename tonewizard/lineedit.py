"""Typing with all four arrow keys, also in text that runs over several lines. Works in Linux terminals and the Windows console.

Up and Down move between the lines on screen. With nothing typed yet they bring back earlier answers."""
import codecs
import os
import re
import shutil
import sys
import unicodedata

CSI = re.compile(r"\x1b\[([0-9;?]*)[ -/]*([@-~])|\x1bO([A-Za-z])")
PART = re.compile(r"\x1b(\[[0-9;?]*[ -/]*|O)?$")          # an escape code that is not complete yet
LETTERS = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end"}
NUMBERS = {"1": "home", "7": "home", "4": "end", "8": "end", "3": "delete"}
CONTROL = {"\r": "enter", "\n": "enter", "\x7f": "backspace", "\x08": "backspace", "\x01": "home", "\x05": "end", "\x02": "left", "\x06": "right",
           "\x10": "up", "\x0e": "down", "\x17": "rub word", "\x15": "rub start", "\x0b": "rub end", "\x03": "stop", "\x04": "eof"}
WINDOWS = {"H": "up", "P": "down", "K": "left", "M": "right", "G": "home", "O": "end", "S": "delete", "s": "word left", "t": "word right"}
history = []


def cells(ch):
    return 0 if unicodedata.combining(ch) or ch in "\u200d\ufe0f" else 2 if unicodedata.east_asian_width(ch) in "WF" else 1


class Line:
    """The text, the cursor and how both are laid out on screen."""

    def __init__(self, width=80):
        self.text, self.at, self.width, self.goal = "", 0, width, None
        self.past, self.recalled = len(history), None

    def rows(self):
        """[(start, end)] of every line on screen, broken between words."""
        t, out, start = self.text, [], 0
        while True:
            used, i = 0, start
            while i < len(t) and used + cells(t[i]) <= self.width:
                used += cells(t[i])
                i += 1
            if i == len(t):
                return out + [(start, i)]
            space = i if t[i] == " " else t.rfind(" ", start, i)
            end = space + 1 if space >= start else max(i, start + 1)
            out.append((start, end))
            start = end

    def where(self):
        rows = self.rows()
        r = max(i for i, (a, _) in enumerate(rows) if a <= self.at)
        return rows, r, sum(map(cells, self.text[rows[r][0]:self.at]))

    def vertical(self, step):
        if not self.text or self.text == self.recalled:
            return self.recall(step)
        rows, r, col = self.where()
        if not 0 <= r + step < len(rows):
            self.at = 0 if step < 0 else len(self.text)
            return
        goal = col if self.goal is None else self.goal
        a, b = rows[r + step]
        last = b if r + step == len(rows) - 1 else b - 1
        used = 0
        while a < last and used + cells(self.text[a]) <= goal:
            used += cells(self.text[a])
            a += 1
        self.at, self.goal = a, goal

    def recall(self, step):
        rows, r, _ = self.where()
        if 0 <= r + step < len(rows):              # a long earlier answer: walk through it first
            self.recalled = None
            return self.vertical(step)
        n = self.past + step
        if 0 <= n <= len(history):
            self.past = n
            self.text = self.recalled = history[n] if n < len(history) else ""
            self.at = len(self.text)

    def word(self, step):
        i, t = self.at, self.text
        if step < 0:
            while i and t[i - 1] == " ":
                i -= 1
            while i and t[i - 1] != " ":
                i -= 1
        else:
            while i < len(t) and t[i] == " ":
                i += 1
            while i < len(t) and t[i] != " ":
                i += 1
        return i

    def side(self, step):
        i = max(0, min(len(self.text), self.at + step))
        while 0 < i < len(self.text) and not cells(self.text[i]):
            i += step
        return i

    def cut(self, a, b):
        self.text, self.at = self.text[:a] + self.text[b:], a

    def insert(self, s):
        s = "".join(c for c in re.sub(r"[\r\n\t]+", " ", s) if c.isprintable() or c in "\u200d\ufe0f")
        self.text, self.at = self.text[:self.at] + s + self.text[self.at:], self.at + len(s)

    def press(self, key):
        if key in ("up", "down"):
            return self.vertical(-1 if key == "up" else 1)
        self.goal = None
        if key in ("left", "right"):
            self.at = self.side(-1 if key == "left" else 1)
        elif key in ("word left", "word right"):
            self.at = self.word(-1 if key == "word left" else 1)
        elif key in ("home", "end"):               # of the line on screen; once more: of the whole text
            rows, r, _ = self.where()
            a, b = rows[r]
            b = b if r == len(rows) - 1 else b - 1
            self.at = (0 if self.at == a else a) if key == "home" else (len(self.text) if self.at == b else b)
        elif key == "backspace":
            self.cut(self.side(-1), self.at)
        elif key == "delete":
            self.cut(self.at, self.side(1))
        elif key == "rub word":
            self.cut(self.word(-1), self.at)
        elif key == "rub start":
            self.cut(0, self.at)
        elif key == "rub end":
            self.cut(self.at, len(self.text))


class Posix:
    left = ""                                      # typed ahead, for the next question

    def __enter__(self):
        import termios
        import tty
        self.t, self.fd = termios, sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        tty.setraw(self.fd, termios.TCSADRAIN)
        self.decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        sys.stdout.write("\033[?2004h")            # the terminal marks pasted text, so a line break in it is not Enter
        return self

    def __exit__(self, *a):
        sys.stdout.write("\033[?2004l")
        sys.stdout.flush()
        self.t.tcsetattr(self.fd, self.t.TCSADRAIN, self.old)

    def more(self, wait=None):
        import select
        if wait is not None and not select.select([self.fd], [], [], wait)[0]:
            return False
        b = os.read(self.fd, 4096)
        if not b:
            raise EOFError
        Posix.left += self.decode(b)
        return True

    def waiting(self):
        return bool(Posix.left)

    def key(self):
        """(key name, "") or ("", text)"""
        while not Posix.left:
            self.more()
        while PART.match(Posix.left) and self.more(0.05):
            pass
        s = Posix.left
        m = CSI.match(s)
        if m:
            Posix.left = s[m.end():]
            args, code = (m[1] or "").split(";"), m[2] or m[3]
            if code == "~" and args[0] == "200":
                while "\x1b[201~" not in Posix.left and self.more(2):
                    pass
                text, _, Posix.left = Posix.left.partition("\x1b[201~")
                return "", text
            k = NUMBERS.get(args[0], "") if code == "~" else LETTERS.get(code, "")
            return ("word " + k if k in ("left", "right") and args[-1] in ("3", "5") and len(args) > 1 else k), ""
        if s[0] == "\x1b":
            k = {"b": "word left", "f": "word right", "\x7f": "rub word"}.get(s[1:2], "")
            Posix.left = s[2:] if k else s[1:]
            return k, ""
        if s[0] < " " or s[0] == "\x7f":
            Posix.left = s[1:]
            return CONTROL.get(s[0], ""), ""
        text = re.match(r"[^\x00-\x1f\x7f]+", s)[0]
        Posix.left = s[len(text):]
        return "", text


class Windows:
    def __enter__(self):
        import msvcrt
        self.m = msvcrt
        return self

    def __exit__(self, *a):
        pass

    def waiting(self):
        return self.m.kbhit()

    def key(self):
        c = self.m.getwch()
        if c == "\x00" or c == "\xe0" and self.m.kbhit():      # alone, the second one is the letter a with a grave accent
            return WINDOWS.get(self.m.getwch(), ""), ""
        if c < " " or c == "\x7f":
            return CONTROL.get("\x17" if c == "\x7f" else c, ""), ""       # Ctrl+Backspace sends 7f here
        if "\ud800" <= c <= "\udbff":
            c = (c + self.m.getwch()).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        return "", c


def usable():
    return sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"


def read(prompt="  > ", keys=None):
    """One answer. Raises KeyboardInterrupt and EOFError like input() does."""
    put, pad, line, top, shown = sys.stdout.write, " " * len(prompt), Line(), 0, 0

    def draw(final=False):
        nonlocal top, shown
        size = shutil.get_terminal_size((90, 24))
        line.width = max(10, size.columns - len(prompt) - 2)
        rows, r, col = line.where()
        high = max(1, size.lines - 1)
        top = max(min(top, r, max(0, len(rows) - high)), r - high + 1)
        view = rows[top:top + high]
        put(("\033[%dA" % shown if shown else "") + "\r\033[J")
        put("\r\n".join((prompt if top + i == 0 else pad) + line.text[a:b] for i, (a, b) in enumerate(view)))
        up = 0 if final else len(view) - 1 - (r - top)
        put(("\033[%dA" % up if up else "") + "\r\033[%dC" % (len(prompt) + col))
        shown = r - top
        if final:
            put("\r\n")
        sys.stdout.flush()

    with keys or (Windows() if os.name == "nt" else Posix()) as kb:
        draw()
        while True:
            key, text = kb.key()
            if text:
                line.goal = None
                line.insert(text)
            elif key == "enter":
                draw(final=True)
                break
            elif key == "stop" or key == "eof" and not line.text:
                draw(final=True)
                raise KeyboardInterrupt if key == "stop" else EOFError
            elif key:
                line.press("delete" if key == "eof" else key)
            if not kb.waiting():                   # a paste is drawn once, not letter by letter
                draw()
    if line.text.strip() and history[-1:] != [line.text]:
        history.append(line.text)
    return line.text
