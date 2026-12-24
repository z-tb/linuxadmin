"""The command line as a user runs it: version, help, refusals without a terminal."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import EPASS_SCRIPT


def run_epass(sandbox, *args, **kw):
    """Run the script with no controlling terminal and stdin closed, like a pipe or an AI tool call."""
    return subprocess.run([sys.executable, str(EPASS_SCRIPT), *args], env=sandbox.env(),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          start_new_session=True, timeout=30, **kw)


def test_version_flag(ep, sandbox):
    for flag in ("--version", "-V"):
        out = run_epass(sandbox, flag)
        assert out.returncode == 0 and out.stdout.strip() == f"epass {ep.EPASS_VERSION}"


def test_version_is_semver(ep):
    assert re.fullmatch(r"\d+\.\d+\.\d+", ep.EPASS_VERSION)


def test_help_shows_version_and_options(ep, sandbox):
    out = run_epass(sandbox, "-h")
    assert out.returncode == 0
    assert f"epass {ep.EPASS_VERSION}" in out.stdout.splitlines()[0]
    for option in ("--init", "--reset", "--migrate", "--ttl", "--max-ttl", "--verbose", "--version", "PATH"):
        assert option in out.stdout
    assert "--restore" not in out.stdout and "--pick" not in out.stdout    # internal flags stay hidden


@pytest.mark.parametrize("args,message", [
    (["--reset", "--migrate"], "cannot be used together"),
    (["--chpass", "--init"], "cannot be used together"),
    (["--migrate", "/tmp/some.cfg"], "cannot be combined with PATH"),
    (["--chpass", "/tmp/some.cfg"], "cannot be combined with PATH"),
    (["--init", "/tmp/some.cfg"], "cannot be combined with PATH"),
    (["--chpass", "--ttl", "30m"], "do not apply to --chpass"),
    (["--reset", "--max-ttl", "2h"], "do not apply to --reset"),
    (["--init", "--ttl", "1"], "do not apply to --init"),
])
def test_conflicting_options_are_an_error(sandbox, args, message):
    out = run_epass(sandbox, *args)
    assert out.returncode == 2 and message in out.stderr


def test_verbose_combines_with_an_action(sandbox):
    out = run_epass(sandbox, "-v", "--chpass")                  # no terminal: refused, but not a usage error
    assert out.returncode == 1 and "interactive terminal" in out.stderr


def test_chpass_bare_word_is_no_longer_a_command(sandbox):
    out = run_epass(sandbox, "chpass")                          # now just a path, like any other
    assert "passphrase" not in (out.stdout + out.stderr).lower()


def test_help_lists_chpass_as_a_flag(sandbox):
    out = run_epass(sandbox, "-h").stdout
    assert "--chpass" in out and "'chpass'" not in out


def test_help_lists_stored_entries(sandbox):
    sandbox.put("aws/dev", "x")
    assert "eload aws/dev" in run_epass(sandbox, "-h").stdout


@pytest.mark.parametrize("bad", ["0", "-1", "abc", "5d"])
def test_bad_ttl_is_rejected(sandbox, bad):
    out = run_epass(sandbox, "--ttl", bad)
    assert out.returncode == 2 and ("greater than zero" in out.stderr or "invalid" in out.stderr.lower())


# -- interactive-only: nothing may run without a terminal -----------------------------

def test_restore_refuses_without_a_terminal(sandbox, tmp_path):
    sandbox.put("x/y", f"# path:{tmp_path}/f|root:root|0640\nA\n")
    out = run_epass(sandbox, "--restore", "x/y")
    assert out.returncode == 1 and "interactive terminal" in out.stderr
    assert not (tmp_path / "f").exists()


def test_pick_refuses_without_a_terminal(sandbox):
    sandbox.put("aws/dev", "x")
    out = run_epass(sandbox, "--pick")
    assert out.returncode == 1 and out.stdout == ""            # nothing is ever printed to a pipe


def test_store_path_refuses_without_a_terminal(sandbox, tmp_path):
    sandbox.mark_store_initialized()
    secret = tmp_path / "app.cfg"
    secret.write_text("PASSWORD=hunter2\n")
    out = run_epass(sandbox, str(secret))
    assert out.returncode != 0
    assert sandbox.entries() == []


def test_paste_refuses_without_a_terminal_and_stores_nothing(sandbox):
    sandbox.mark_store_initialized()
    out = subprocess.run([sys.executable, str(EPASS_SCRIPT)], env=sandbox.env(),
                         input="AWS_SECRET_ACCESS_KEY=hunter2\n", capture_output=True, text=True,
                         start_new_session=True, timeout=30)
    assert out.returncode != 0 and "interactive" in (out.stdout + out.stderr)
    assert sandbox.entries() == []
    assert "hunter2" not in out.stdout + out.stderr


def test_migrate_refuses_without_a_terminal(sandbox):
    sandbox.mark_store_initialized()
    sandbox.put("aws/dev", "x", store="old")
    out = run_epass(sandbox, "--migrate")
    assert out.returncode != 0 and sandbox.entries() == []


# -- repository hygiene -----------------------------------------------------------------

def test_changelog_top_entry_matches_script_version(ep):
    changelog = (Path(EPASS_SCRIPT).parent / "CHANGELOG.md").read_text()
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
    assert versions and versions[0] == ep.EPASS_VERSION


def test_version_history_header_mentions_current_version(ep):
    header = EPASS_SCRIPT.read_text().split("\nimport ", 1)[0]
    assert ep.EPASS_VERSION in header


def test_script_has_no_em_dashes():
    assert "—" not in EPASS_SCRIPT.read_text()
