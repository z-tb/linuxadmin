"""The generated ~/.epassrc, exercised in a real bash against the stub gopass."""
import subprocess

import pytest


@pytest.fixture
def rc(ep, sandbox, capsys):
    ep.install_shell_wrapper(exit_after=False)
    capsys.readouterr()
    return sandbox


def run(sandbox, script):
    return subprocess.run(["bash", "--noprofile", "--norc", "-c", "source ~/.epassrc\n" + script],
                          env=sandbox.env(), capture_output=True, text=True, timeout=30)


def test_generated_rc_is_valid_bash(rc):
    out = subprocess.run(["bash", "-n", str(rc.home / ".epassrc")], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


def test_sourcing_exports_the_loaded_version(ep, rc):
    assert run(rc, 'printf %s "$EPASS_RC_LOADED"').stdout == str(ep.EPASSRC_VERSION)


def test_eload_sets_variables_in_the_calling_shell(rc):
    rc.put("aws/dev", "export A='one'\nexport B='two words'\n")
    out = run(rc, 'eload aws/dev; echo "[$A][$B]"')
    assert "[one][two words]" in out.stdout and out.returncode == 0


def test_eload_does_not_execute_injected_values(rc, tmp_path):
    marker = tmp_path / "PWNED"
    # exactly what epass writes for a value of  $(touch PWNED)
    rc.put("evil/x", "export A='$(touch %s)'\n" % marker)
    out = run(rc, 'eload evil/x; printf %s "$A"')
    assert out.stdout.endswith("$(touch %s)" % marker) and not marker.exists()


def test_eload_missing_entry_fails(rc):
    out = run(rc, 'eload nope/nope; echo "rc=$?"')
    assert "Failed to load" in out.stdout and "rc=1" in out.stdout


def test_ezap_unsets_what_eload_set(rc):
    rc.put("aws/dev", "export A='1'\nexport B='2'\n")
    out = run(rc, 'eload aws/dev >/dev/null; ezap aws/dev >/dev/null; echo "[${A-unset}][${B-unset}]"')
    assert "[unset][unset]" in out.stdout


def test_eshow_prints_the_exports(rc):
    rc.put("aws/dev", "export A='1'\n")
    assert run(rc, "eshow aws/dev").stdout == "export A='1'\n"


def test_elist_marks_files_and_keys(rc):
    rc.put("aws/dev", "export A='1'\n")
    rc.put("strata/cfg", "# path:/etc/x|root:root|0640\nbody\n")
    rc.put("healthcheck/probe", "x")
    (rc.epass_home).mkdir(parents=True, exist_ok=True)
    (rc.epass_home / "files").write_text("strata/cfg\n")
    out = run(rc, "elist").stdout
    assert "\U0001F511 aws/dev" in out and "\U0001F4C4 strata/cfg" in out
    assert "healthcheck" not in out


def test_old_store_is_ignored_without_the_marker(rc):
    rc.put("old/thing", "export A='old'\n", store="old")
    assert "old/thing" not in run(rc, "elist").stdout
    assert "Failed to load" in run(rc, "eload old/thing").stdout


def test_old_store_fallback_with_marker(rc):
    rc.put("old/thing", "export A='old'\n", store="old")
    rc.put("both/x", "export A='old-x'\n", store="old")
    rc.put("both/x", "export A='new-x'\n")
    rc.epass_home.mkdir(parents=True, exist_ok=True)
    (rc.epass_home / "legacy").write_text("")
    listed = run(rc, "elist").stdout
    assert "old/thing" in listed and "old store" in listed
    assert listed.count("both/x") == 1                           # listed once, from the new store
    assert "[old]" in run(rc, 'eload old/thing >/dev/null; echo "[$A]"').stdout
    assert "[new-x]" in run(rc, 'eload both/x >/dev/null; echo "[$A]"').stdout   # new store wins


def test_config_file_cannot_be_restored_from_the_old_store(rc):
    rc.put("old/cfg", "# path:/etc/x|root:root|0640\nbody\n", store="old")
    rc.epass_home.mkdir(parents=True, exist_ok=True)
    (rc.epass_home / "legacy").write_text("")
    out = run(rc, 'eload old/cfg; echo "rc=$?"').stdout
    assert "epass --migrate" in out and "rc=1" in out


def test_ehelp_lists_commands(rc):
    out = run(rc, "ehelp").stdout
    for word in ("eload", "ezap", "elist", "eshow", "elock", "ehelp"):
        assert word in out
