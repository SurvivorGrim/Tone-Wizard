"""Typing: moving through text that runs over several lines, on its own and in a real (pseudo) terminal."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tonewizard import lineedit  # noqa: E402

TEXT = "the lead is too fizzy and the clean needs a bit more air"


class LineTests(unittest.TestCase):
    def setUp(self):
        lineedit.history.clear()

    def line(self, text=TEXT, width=20):
        l = lineedit.Line(width)
        l.insert(text)
        return l

    def shown(self, l):
        return [l.text[a:b].rstrip() for a, b in l.rows()]

    def test_lines_break_between_words(self):
        l = self.line()
        self.assertEqual(self.shown(l), ["the lead is too", "fizzy and the clean", "needs a bit more air"])
        for text, width in ((TEXT, 11), ("x" * 45, 20), ("ab  " * 20, 13), ("音" * 30, 11), ("", 20), (" " * 50, 20)):
            l = self.line(text, width)
            self.assertEqual("".join(l.text[a:b] for a, b in l.rows()), text)
            self.assertTrue(all(sum(map(lineedit.cells, l.text[a:b])) <= width + 1 for a, b in l.rows()))

    def test_up_and_down_keep_the_column(self):
        l = self.line()
        l.at = l.text.index("more")                      # third line, column 12
        l.press("up")
        self.assertEqual(l.text[l.at:][:3], "e c")       # second line, column 12
        l.press("up")
        self.assertEqual(l.text[l.at:][:3], "too")
        l.press("down")
        l.press("down")
        self.assertEqual(l.text[l.at:][:4], "more")

    def test_a_short_line_on_the_way_does_not_lose_the_column(self):
        l = self.line("aaaa bbbb cccc dddd ee ffffffffffffffffffff gggg hhhh iiii", 20)
        l.at = 18
        self.assertEqual(self.shown(l)[1], "ee")
        l.press("down")
        l.press("down")
        self.assertEqual(l.where()[1:], (2, 18))

    def test_top_and_bottom_never_lose_the_text(self):
        lineedit.history.append("earlier")
        l = self.line()
        for _ in range(6):
            l.press("up")
        self.assertEqual((l.text, l.at), (TEXT, 0))
        for _ in range(6):
            l.press("down")
        self.assertEqual((l.text, l.at), (TEXT, len(TEXT)))

    def test_earlier_answers(self):
        lineedit.history.extend(["one", "two"])
        l = lineedit.Line(20)
        for key, want in (("up", "two"), ("up", "one"), ("up", "one"), ("down", "two"), ("down", "")):
            l.press(key)
            self.assertEqual(l.text, want)

    def test_editing_keys(self):
        l = self.line("more gain", 40)
        l.press("word left")
        l.insert("low ")
        self.assertEqual(l.text, "more low gain")
        l.press("rub word")
        l.press("home")
        l.press("delete")
        l.press("end")
        l.press("backspace")
        self.assertEqual(l.text, "ore gai")
        l.press("left")
        l.press("rub start")
        self.assertEqual(l.text, "i")

    def test_windows_keys(self):
        class Console:
            keys = list("ab") + ["\xe0", "K", "\xe0"]
            kbhit = lambda s: bool(s.keys)
            getwch = lambda s: s.keys.pop(0)
        kb, got = lineedit.Windows(), []
        with mock.patch.dict(sys.modules, msvcrt=Console()), kb:
            while kb.waiting():
                got.append(kb.key())
        self.assertEqual(got, [("", "a"), ("", "b"), ("left", ""), ("", "\xe0")])


@unittest.skipIf(os.name == "nt", "needs a Linux terminal")
class TerminalTests(unittest.TestCase):
    def typed(self, *keys, cols=30):
        """What a program gets when these keys are pressed in a terminal that is `cols` wide."""
        import fcntl
        import pty
        import select
        import struct
        import termios
        pid, fd = pty.fork()
        if not pid:
            os.environ.update(TERM="xterm", COLUMNS=str(cols), LINES="10")
            code = "from tonewizard import ui\nfor _ in range(%d): print('GOT<%%s>' %% ui.ask('You'))" % sum(k.count("\r") for k in keys)
            os.chdir(ROOT)
            os.execv(sys.executable, [sys.executable, "-B", "-c", code])
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 10, cols, 0, 0))
        out, keys = b"", list(keys)
        while select.select([fd], [], [], 10 if not keys else 0.3 if out else 10)[0]:
            try:
                b = os.read(fd, 65536)
            except OSError:
                break
            if not b:
                break
            out += b
            if keys and not select.select([fd], [], [], 0.05)[0]:
                os.write(fd, keys.pop(0).encode())
        os.close(fd)
        os.waitpid(pid, 0)
        return [x.split(">")[0] for x in out.decode().split("GOT<")[1:]]

    def test_up_then_type(self):
        self.assertEqual(self.typed("the lead is too fizzy and the clean", "\x1b[A", "X", "\r"), ["the lead is tXoo fizzy and the clean"])        # 13 columns in, like the end of the second line

    def test_left_right_home_end_delete(self):
        self.assertEqual(self.typed("gain", "\x1b[D", "\x1bOD", "1", "\x1b[C", "2", "\x1b[H", "3", "\x1b[F", "4", "\x1b[D\x1b[3~", "\r"), ["3ga1i2n"])

    def test_pasted_line_breaks_are_not_enter(self):
        self.assertEqual(self.typed("\x1b[200~more bass\nless fizz\x1b[201~", "\r"), ["more bass less fizz"])

    def test_typed_ahead_goes_to_the_next_question(self):
        self.assertEqual(self.typed("one\rtwo\r"), ["one", "two"])


if __name__ == "__main__":
    unittest.main()
