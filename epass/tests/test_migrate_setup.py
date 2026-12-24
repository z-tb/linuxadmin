"""--migrate, setup_gopass output levels, and the shell-helper version bookkeeping."""
import os

import pytest


# -- migrate ------------------------------------------------------------------------

def old_store(sandbox):
    sandbox.put("aws/dev", "export A='old-dev'\n", store="old")
    sandbox.put("aws/prod", "export A='old-prod'\n", store="old")
    sandbox.put("strata/cfg", "# path:/etc/x|root:root|0640\nbody\n", store="old")


def test_migrate_copies_selected_and_leaves_old_store_alone(ep, sandbox, answers):
    old_store(sandbox)
    before = {n: sandbox.get(n, "old") for n in sandbox.entries("old")}
    answers(["a"])
    ep.migrate_legacy_store()
    assert sandbox.entries("new") == ["aws/dev", "aws/prod", "strata/cfg"]
    assert sandbox.get("aws/dev") == b"export A='old-dev'\n"
    assert {n: sandbox.get(n, "old") for n in sandbox.entries("old")} == before
    # a config-file entry is recognised by its header and indexed for elist
    assert (sandbox.epass_home / "files").read_text() == "strata/cfg\n"


def test_migrate_numbered_selection(ep, sandbox, answers):
    old_store(sandbox)
    answers(["2"])
    ep.migrate_legacy_store()
    assert sandbox.entries("new") == ["aws/prod"]


def test_migrate_never_overwrites_existing(ep, sandbox, answers, capsys):
    old_store(sandbox)
    sandbox.put("aws/dev", "export A='new-dev'\n")
    answers(["a"])
    ep.migrate_legacy_store()
    assert sandbox.get("aws/dev") == b"export A='new-dev'\n"
    assert "already in the epass store" in capsys.readouterr().out


@pytest.mark.parametrize("reply", ["q", "", "x", "99", "1,zzz"])
def test_migrate_bad_or_empty_selection_copies_nothing(ep, sandbox, answers, reply):
    old_store(sandbox)
    answers([reply])
    ep.migrate_legacy_store()
    assert sandbox.entries("new") == []


def test_migrate_reports_why_an_entry_could_not_be_decrypted(ep, sandbox, answers, capsys):
    old_store(sandbox)
    sandbox.monkeypatch.setenv("STUB_FAIL_SHOW", "aws/prod")
    answers(["a"])
    ep.migrate_legacy_store()
    out = capsys.readouterr().out
    assert "aws/prod" in out and "could not be decrypted" in out and "No secret key" in out
    assert sandbox.entries("new") == ["aws/dev", "strata/cfg"]


def test_migrate_with_empty_old_store(ep, sandbox, answers, capsys):
    answers([])
    ep.migrate_legacy_store()
    assert "no entries" in capsys.readouterr().out


def test_migrate_needs_a_tty(sandbox):
    from conftest import load_epass
    mod = load_epass()
    sandbox.monkeypatch.setattr("sys.stdin", open(os.devnull))
    with pytest.raises(SystemExit):
        mod.migrate_legacy_store()


# -- setup_gopass ---------------------------------------------------------------------

@pytest.fixture
def ready(ep, sandbox):
    sandbox.mark_store_initialized()
    ep.apply_ttl = lambda **kw: None
    return ep


def test_setup_is_quiet_by_default(ready, capsys):
    assert ready.setup_gopass() is False
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_setup_verbose_reports_status(ready, capsys):
    ready.VERBOSE = True
    ready.setup_gopass()
    assert "verified" in capsys.readouterr().out


def test_setup_probe_leaves_no_entry_behind(ready, sandbox):
    ready.setup_gopass()
    assert sandbox.entries() == []


def test_setup_stops_when_store_unusable(ready, capsys):
    ready._verify_store_writable = lambda *a, **k: (False, "gpg: no secret key")
    with pytest.raises(SystemExit) as exc:
        ready.setup_gopass()
    assert exc.value.code == 1
    io = capsys.readouterr()
    assert "not usable" in io.err and "epass --reset" in io.out


def test_setup_refuses_foreign_store_without_touching_it(ready, sandbox, capsys):
    sandbox.monkeypatch.setenv("STUB_MOUNT", "/somewhere/else")
    with pytest.raises(SystemExit) as exc:
        ready.setup_gopass()
    assert exc.value.code == 1
    assert "outside" in capsys.readouterr().err
    assert sandbox.entries() == [] and sandbox.entries("old") == []


def test_setup_without_gopass_binary(ready, sandbox, capsys):
    sandbox.monkeypatch.setenv("PATH", "/nonexistent")
    with pytest.raises(SystemExit) as exc:
        ready.setup_gopass()
    assert exc.value.code == 1 and "not installed" in capsys.readouterr().err


# -- shell helpers: install, version marker, staleness -----------------------------------

def test_install_writes_rc_and_links_it_once(ep, sandbox, capsys):
    ep.install_shell_wrapper(exit_after=False)
    ep.install_shell_wrapper(exit_after=False)
    rc = (sandbox.home / ".epassrc").read_text()
    assert f"# epass-rc-version: {ep.EPASSRC_VERSION}\n" in rc
    assert f"export EPASS_RC_LOADED={ep.EPASSRC_VERSION}\n" in rc
    assert (sandbox.home / ".bashrc").read_text().count("source ~/.epassrc") == 1


def test_install_uses_zshrc_for_zsh(ep, sandbox, capsys):
    sandbox.monkeypatch.setenv("SHELL", "/bin/zsh")
    ep.install_shell_wrapper(exit_after=False)
    assert "source ~/.epassrc" in (sandbox.home / ".zshrc").read_text()


def test_install_exits_when_asked(ep, sandbox):
    with pytest.raises(SystemExit) as exc:
        ep.install_shell_wrapper()
    assert exc.value.code == 0


def test_sync_state(ep, sandbox, capsys):
    assert ep.shell_helpers_in_sync() is None                    # nothing installed
    ep.install_shell_wrapper(exit_after=False)
    assert ep.shell_helpers_in_sync() is False                   # installed, this shell never loaded it
    sandbox.monkeypatch.setenv("EPASS_RC_LOADED", str(ep.EPASSRC_VERSION - 1))
    assert ep.shell_helpers_in_sync() is False                   # loaded an older copy
    sandbox.monkeypatch.setenv("EPASS_RC_LOADED", str(ep.EPASSRC_VERSION))
    assert ep.shell_helpers_in_sync() is True


def test_exit_notice_only_when_stale(ep, sandbox, capsys):
    ep.install_shell_wrapper(exit_after=False)
    capsys.readouterr()
    ep.notify_if_shell_helpers_out_of_sync()
    assert "source ~/.epassrc" in capsys.readouterr().out
    sandbox.monkeypatch.setenv("EPASS_RC_LOADED", str(ep.EPASSRC_VERSION))
    ep.notify_if_shell_helpers_out_of_sync()
    assert capsys.readouterr().out == ""


OLD_RC = "# === epass shell suite ===\n# epass-rc-version: 3\nold-function() { :; }\n"


def test_refresh_rewrites_old_epass_rc_on_yes(ep, sandbox, answers, capsys):
    (sandbox.home / ".epassrc").write_text(OLD_RC)
    answers(["y"])
    ep.refresh_stale_shell_helpers()
    assert f"epass-rc-version: {ep.EPASSRC_VERSION}\n" in (sandbox.home / ".epassrc").read_text()


def test_refresh_keeps_old_rc_on_no(ep, sandbox, answers, capsys):
    (sandbox.home / ".epassrc").write_text(OLD_RC)
    answers(["n"])
    ep.refresh_stale_shell_helpers()
    assert (sandbox.home / ".epassrc").read_text() == OLD_RC


def test_refresh_never_touches_a_foreign_rc(ep, sandbox, answers):
    mine = "# my own helpers\nalias x=y\n"
    (sandbox.home / ".epassrc").write_text(mine)
    answers([])                                                  # any prompt would raise
    ep.refresh_stale_shell_helpers()
    assert (sandbox.home / ".epassrc").read_text() == mine


def test_refresh_is_silent_when_current(ep, sandbox, answers, capsys):
    ep.install_shell_wrapper(exit_after=False)
    capsys.readouterr()
    answers([])
    ep.refresh_stale_shell_helpers()
    assert capsys.readouterr().out == ""
