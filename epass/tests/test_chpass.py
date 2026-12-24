"""epass --chpass, against a real (throwaway) GnuPG key. Skipped when gpg is not installed."""
import shutil
import subprocess
import sys
import tempfile

import pytest

from conftest import EPASS_SCRIPT

pytestmark = pytest.mark.skipif(
    not (shutil.which("gpg") and shutil.which("gpg-connect-agent") and shutil.which("gpgconf")),
    reason="needs gpg, gpgconf and gpg-connect-agent")


@pytest.fixture
def gpg_key(ep, sandbox):
    """A gopass@local key protected by the passphrase 'oldpw', in a private GNUPGHOME."""
    # Short path on purpose: gpg-agent sockets live inside GNUPGHOME and have a ~100 character limit.
    home = tempfile.mkdtemp(prefix="gh", dir="/tmp")
    sandbox.monkeypatch.setenv("GNUPGHOME", home)
    subprocess.run(["chmod", "700", home], check=True)
    open(f"{home}/gpg-agent.conf", "w").write("allow-loopback-pinentry\n")
    open(f"{home}/gpg.conf", "w").write("pinentry-mode loopback\n")
    sandbox.monkeypatch.setattr(ep.getpass, "getpass", lambda prompt="": "oldpw")
    ep.ensure_gpg_identity()
    yield ep
    subprocess.run(["gpgconf", "--kill", "all"], capture_output=True)
    shutil.rmtree(home, ignore_errors=True)


def type_passphrases(ep, monkeypatch, *typed):
    it = iter(typed)

    def fake(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise AssertionError(f"unexpected extra prompt: {prompt!r}")
    monkeypatch.setattr(ep.getpass, "getpass", fake)


def test_changes_the_passphrase(gpg_key, sandbox):
    ep = gpg_key
    type_passphrases(ep, sandbox.monkeypatch, "oldpw", "newpw", "newpw")
    with pytest.raises(SystemExit) as exc:
        ep.change_passphrase()
    assert exc.value.code == 0
    assert ep._passphrase_works("newpw") is True
    assert ep._passphrase_works("oldpw") is False


def test_wrong_current_passphrase_changes_nothing(gpg_key, sandbox, capsys):
    ep = gpg_key
    type_passphrases(ep, sandbox.monkeypatch, "WRONG")
    with pytest.raises(SystemExit) as exc:
        ep.change_passphrase()
    assert exc.value.code == 1
    assert "Nothing was changed" in capsys.readouterr().err
    assert ep._passphrase_works("oldpw") is True


def test_mismatched_confirmation_is_asked_again(gpg_key, sandbox, capsys):
    ep = gpg_key
    type_passphrases(ep, sandbox.monkeypatch, "oldpw", "newpw", "typo", "newpw", "newpw")
    with pytest.raises(SystemExit) as exc:
        ep.change_passphrase()
    assert exc.value.code == 0
    assert "do not match" in capsys.readouterr().err
    assert ep._passphrase_works("newpw") is True


def test_empty_and_unchanged_passphrases_are_refused(gpg_key, sandbox, capsys):
    ep = gpg_key
    type_passphrases(ep, sandbox.monkeypatch, "oldpw", "", "oldpw", "newpw", "newpw")
    with pytest.raises(SystemExit):
        ep.change_passphrase()
    err = capsys.readouterr().err
    assert "cannot be empty" in err and "same as the current" in err
    assert ep._passphrase_works("newpw") is True


def test_special_characters_survive(gpg_key, sandbox):
    ep = gpg_key
    tricky = "p@ss w0rd'\"$(x)`\\;é"
    type_passphrases(ep, sandbox.monkeypatch, "oldpw", tricky, tricky)
    with pytest.raises(SystemExit) as exc:
        ep.change_passphrase()
    assert exc.value.code == 0 and ep._passphrase_works(tricky) is True


def test_no_key_is_reported(ep, sandbox, capsys):
    home = tempfile.mkdtemp(prefix="gh", dir="/tmp")
    try:
        subprocess.run(["chmod", "700", home], check=True)
        sandbox.monkeypatch.setenv("GNUPGHOME", home)
        with pytest.raises(SystemExit) as exc:
            ep.change_passphrase()
        assert exc.value.code == 1 and "no gopass@local key" in capsys.readouterr().err
    finally:
        subprocess.run(["gpgconf", "--kill", "all"], capture_output=True, env={"GNUPGHOME": home, "PATH": "/usr/bin:/bin"})
        shutil.rmtree(home, ignore_errors=True)


def test_refuses_without_a_terminal(sandbox):
    out = subprocess.run([sys.executable, str(EPASS_SCRIPT), "--chpass"], env=sandbox.env(),
                         stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         start_new_session=True, timeout=30)
    assert out.returncode == 1 and "interactive terminal" in out.stderr


def test_a_file_named_chpass_is_just_a_file(sandbox, tmp_path):
    # With a terminal, the bare word "chpass" is a path like any other: it goes down the
    # store-a-file route (which starts by setting up the store) and never asks for a passphrase.
    pexpect = pytest.importorskip("pexpect")
    (tmp_path / "chpass").write_text("A=1\n")
    child = pexpect.spawn(sys.executable, [str(EPASS_SCRIPT), "chpass"], cwd=str(tmp_path),
                          env=sandbox.env(), encoding="utf-8", timeout=15)
    try:
        index = child.expect(["Current passphrase", r"Initialize a new gopass store", pexpect.EOF])
        assert index == 1
    finally:
        child.close(force=True)
