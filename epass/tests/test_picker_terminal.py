"""
The popup picker in a real pseudo-terminal. pexpect runs the command, pyte
renders what it draws into a virtual screen, and the tests read that screen.
"""
import re
import time

import pytest

pexpect = pytest.importorskip("pexpect")
pyte = pytest.importorskip("pyte")


ENTRIES = ["aws/dev", "aws/prod", "github/token", "strata/bot-config"]


class Term:
    def __init__(self, sandbox, command, cols=80, rows=24, **env):
        self.screen = pyte.Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.raw = b""
        self.child = pexpect.spawn("bash", ["--noprofile", "--norc", "-c", command],
                                   env=sandbox.env(**env), dimensions=(rows, cols))
        self.cols = cols

    def pump(self, seconds=0.4):
        end = time.time() + seconds
        while time.time() < end:
            try:
                data = self.child.read_nonblocking(65536, timeout=0.05)
            except pexpect.TIMEOUT:
                continue
            except pexpect.EOF:
                break
            self.raw += data
            self.stream.feed(data)

    def wait_for(self, text, timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            self.pump(0.1)
            if text in self.text():
                return
        raise AssertionError(f"{text!r} never appeared; screen was:\n{self.text()}")

    def send(self, keys, settle=0.3):
        self.child.send(keys)
        self.pump(settle)

    def lines(self):
        return [line.rstrip() for line in self.screen.display]

    def text(self):
        return "\n".join(l for l in self.lines() if l)

    def finish(self):
        self.pump(0.5)
        self.child.close()


@pytest.fixture
def term(sandbox):
    for name in ENTRIES:
        sandbox.put(name, "export A='1'\n")
    made = []

    def make(command=None, **kw):
        command = command or (f'echo BEFORE; x=$("{sandbox.bin}/epass" --pick); echo "rc=$? CHOSEN=[$x]"')
        t = Term(sandbox, command, **kw)
        made.append(t)
        return t
    yield make
    for t in made:
        try:
            t.child.close(force=True)
        except Exception:
            pass


def box_rows_after_prompt(t):
    return [l for l in t.lines() if l.startswith(("\u250c", "\u2514"))]


def box_rows(t):
    return [i for i, l in enumerate(t.lines()) if l.startswith(("┌", "│", "└", "+", "|"))]


def test_popup_opens_below_existing_output(term):
    t = term()
    t.wait_for("1/4")
    lines = t.lines()
    assert lines[0] == "BEFORE"                         # earlier output is not cleared
    assert lines[1].startswith("┌") and "epass: load" in lines[1]
    assert "└" in lines[-1] or any(l.startswith("└") for l in lines)
    assert "aws/dev" in t.text() and "strata/bot-config" in t.text()
    t.send("\x1b")
    t.finish()


def test_enter_returns_the_highlighted_entry_and_erases_the_box(term):
    t = term()
    t.wait_for("1/4")
    t.send("\x1b[B")                                    # down
    t.send("\r")
    t.wait_for("CHOSEN=[aws/prod]")
    assert t.lines()[0] == "BEFORE"
    assert box_rows(t) == []
    t.finish()


def test_typing_filters_and_all_terms_must_match(term):
    t = term()
    t.wait_for("1/4")
    t.send("aws pro")
    assert "1/1" in t.text() and "aws/prod" in t.text() and "github/token" not in t.text()
    t.send("\r")
    t.wait_for("CHOSEN=[aws/prod]")
    t.finish()


def test_backspace_and_ctrl_u_edit_the_filter(term):
    t = term()
    t.wait_for("1/4")
    t.send("zzz")
    assert "0/0" in t.text()
    t.send("\x7f\x7f\x7f")
    assert "1/4" in t.text()
    t.send("git\x15")                                    # Ctrl-U clears
    assert "1/4" in t.text()
    t.send("\x1b")
    t.finish()


def test_escape_cancels_with_status_1(term):
    t = term()
    t.wait_for("1/4")
    t.send("\x1b", settle=0.6)
    t.wait_for("rc=1 CHOSEN=[]")
    assert box_rows(t) == []
    t.finish()


def test_ctrl_c_cancels_and_restores_the_terminal(term):
    # Interactive bash, like a person typing: Ctrl-C must close the popup and
    # leave the shell usable (cursor back, echo working).
    t = term("bash --noprofile --norc -i")
    t.pump(0.6)
    t.send('x=$(epass --pick); echo "rc=$? CHOSEN=[$x]"\r', settle=0.2)
    t.wait_for("1/4")
    t.send("\x03", settle=0.6)
    t.pump(0.4)
    # bash abandons the whole command line on Ctrl-C, so there is no "rc=" line; what
    # matters is that the popup is gone and the shell is back at a working prompt.
    assert box_rows_after_prompt(t) == [] and "CHOSEN" not in t.text().split("\n", 1)[1]
    t.send("echo still-works\r")
    t.wait_for("still-works")
    t.send("exit\r")
    t.finish()


def test_enter_with_no_match_keeps_the_popup_open(term):
    t = term()
    t.wait_for("1/4")
    t.send("nomatch")
    t.send("\r")
    assert "0/0" in t.text() and "CHOSEN" not in t.text()
    t.send("\x1b")
    t.finish()


def test_ctrl_n_and_ctrl_p_move(term):
    t = term()
    t.wait_for("1/4")
    t.send("\x0e\x0e")
    t.send("\x10")
    t.send("\r")
    t.wait_for("CHOSEN=[aws/prod]")
    t.finish()


def test_paging_and_home_end(sandbox, term):
    for i in range(25):
        sandbox.put(f"bulk/item{i:02d}", "x")
    t = term()
    t.wait_for("1/29")
    t.send("\x1b[6~")                                    # PgDn
    assert "11/29" in t.text()
    t.send("\x1b[F")                                     # End
    assert "29/29" in t.text()
    t.send("\x1b[H")                                     # Home
    assert "1/29" in t.text()
    t.send("\x1b")
    t.finish()


def test_ascii_border_setting(term):
    t = term(EPASS_PICKER_BORDER="ascii")
    t.wait_for("1/4")
    assert t.lines()[1].startswith("+-") and "┌" not in t.text()
    t.send("\x1b")
    t.finish()


def test_theme_colors_and_no_color(term):
    t = term(EPASS_PICKER_COLORS="border=31")
    t.wait_for("1/4")
    assert b"\x1b[31m" in t.raw
    t.send("\x1b")
    t.finish()

    t = term(NO_COLOR="1")
    t.wait_for("1/4")
    assert not re.search(rb"\x1b\[(3[0-7]|9[0-7])m", t.raw)      # no foreground colors at all
    assert b"\x1b[7m" in t.raw                                   # selection is reverse video
    t.send("\x1b")
    t.finish()


def test_narrow_terminal_stays_inside_the_screen(sandbox, term):
    sandbox.put("a/" + "very-long-name-" * 6, "x")
    t = term(cols=30)
    t.wait_for("/5")
    for line in t.lines():
        assert len(line) <= 30
    top = t.lines()[1]
    assert top.startswith("┌") and top.endswith("┐") and len(top) <= 30
    assert "…" in t.text()                          # long names are clipped with an ellipsis
    t.send("\x1b")
    t.finish()


def test_emoji_labels_keep_the_frame_aligned(ep, sandbox, term):
    # Entries are labelled with a two-column emoji; the right border must still line up.
    sandbox.put("strata/cfg", "# path:/etc/x|root:root|0640\nbody\n")
    sandbox.epass_home.mkdir(parents=True, exist_ok=True)
    (sandbox.epass_home / "files").write_text("strata/cfg\n")
    t = term()
    t.wait_for("1/5")
    framed = [l for l in t.lines() if l.startswith(("\u2502", "\u250c", "\u2514"))]
    assert any("\U0001F4C4" in l for l in framed) and any("\U0001F511" in l for l in framed)
    assert len({ep._text_width(l) for l in framed}) == 1
    t.send("\x1b")
    t.finish()


def test_pick_with_no_entries(sandbox):
    t = Term(sandbox, f'"{sandbox.bin}/epass" --pick; echo "rc=$?"')
    t.wait_for("rc=1")
    assert "No stored entries" in t.text() and box_rows(t) == []
    t.finish()


def test_eload_without_argument_uses_the_picker(ep, sandbox, term, capsys):
    ep.install_shell_wrapper(exit_after=False)
    sandbox.put("aws/prod", "export A='from-prod'\n")
    t = term('source ~/.epassrc; eload; echo "A=[$A]"')
    t.wait_for("1/4")
    t.send("prod")
    t.send("\r")
    t.wait_for("A=[from-prod]")
    t.finish()
