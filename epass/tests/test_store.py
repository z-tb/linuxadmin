"""Store-level behavior against the stub gopass: listing, isolation, collisions, pasted secrets."""
import os

import pytest


def test_import_isolates_gopass_environment(ep, sandbox):
    assert os.environ["GOPASS_HOMEDIR"] == str(sandbox.epass_home)
    assert os.environ["PASSWORD_STORE_DIR"] == str(sandbox.epass_home / "store")


def test_list_entries_hides_healthcheck(ep, sandbox):
    sandbox.put("aws/dev", "x")
    sandbox.put("healthcheck/probe", "x")
    assert ep.list_entries() == ["aws/dev"]


def test_list_entries_none_on_failure(ep, sandbox):
    sandbox.monkeypatch.setenv("STUB_FAIL_LIST", "1")
    assert ep.list_entries() is None
    assert ep.gopass_entry_exists("aws/dev") is None


def test_entry_exists_checks_the_list_not_a_decrypt(ep, sandbox):
    sandbox.put("aws/dev", "x")
    sandbox.monkeypatch.setenv("STUB_FAIL_SHOW", "*")      # decrypt failure must not look like "absent"
    assert ep.gopass_entry_exists("aws/dev") is True
    assert ep.gopass_entry_exists("aws/prod") is False


def test_toplevel_folders(ep, sandbox):
    for n in ("aws/dev", "aws/prod", "github/x", "strata/bot"):
        sandbox.put(n, "x")
    assert ep.get_toplevel_credential_types() == ["aws", "github", "strata"]


# -- isolation guard -------------------------------------------------------------

def test_isolation_accepts_gopass_relative_path(ep):
    assert ep._store_dir_is_isolated() == (True, "")      # stub prints "~/store"


def test_isolation_accepts_absolute_path_inside_epass_home(ep, sandbox):
    sandbox.monkeypatch.setenv("STUB_MOUNT", str(sandbox.epass_home / "store"))
    assert ep._store_dir_is_isolated()[0] is True


def test_isolation_refuses_foreign_store(ep, sandbox):
    for mount in ("/somewhere/else", str(sandbox.home), str(sandbox.home / "other-store")):
        sandbox.monkeypatch.setenv("STUB_MOUNT", mount)
        ok, path = ep._store_dir_is_isolated()
        assert ok is False and path == mount


def test_isolation_refuses_sibling_with_same_prefix(ep, sandbox):
    sandbox.monkeypatch.setenv("STUB_MOUNT", str(sandbox.home / ".epass-evil" / "store"))
    assert ep._store_dir_is_isolated()[0] is False


# -- collisions ---------------------------------------------------------------------

def test_check_collision_ok_when_absent(ep, answers):
    answers([])
    assert ep.check_collision("aws/dev", "blob") == "ok"


@pytest.mark.parametrize("reply,outcome", [("1", "ok"), ("2", "again"), ("3", "cancel"), ("", "cancel"), ("zzz", "cancel")])
def test_check_collision_prompts_when_present(ep, sandbox, answers, reply, outcome):
    sandbox.put("aws/dev", "x")
    answers([reply])
    assert ep.check_collision("aws/dev", "blob") == outcome


def test_check_collision_refuses_when_list_unreadable(ep, sandbox, answers):
    sandbox.monkeypatch.setenv("STUB_FAIL_LIST", "1")
    answers([])
    assert ep.check_collision("aws/dev", "blob") == "cancel"


# -- pasted secrets -------------------------------------------------------------------

def test_store_in_gopass_writes_quoted_exports(ep, sandbox, answers):
    # variables are reviewed (uppercase prompt is skipped: keys already upper), provider autodetected
    answers(["dev"])          # keys are uppercase and the provider is detected: only the env name is asked
    ep.store_in_gopass("AWS_ACCESS_KEY_ID=AKIA\nAWS_SECRET_ACCESS_KEY=it's$(x)\n")
    assert sandbox.get("aws/dev").decode() == (
        "export AWS_ACCESS_KEY_ID='AKIA'\n"
        "export AWS_SECRET_ACCESS_KEY='it'\"'\"'s$(x)'\n")


def test_store_in_gopass_refuses_to_overwrite_on_cancel(ep, sandbox, answers):
    sandbox.put("aws/dev", "original")
    answers(["dev", "3"])
    ep.store_in_gopass("AWS_REGION=us-east-1\n")
    assert sandbox.get("aws/dev") == b"original"


def test_store_in_gopass_nothing_valid(ep, sandbox, answers, capsys):
    answers([])
    ep.store_in_gopass("not a variable\n")
    assert sandbox.entries() == []
    assert "No safe variable pairs" in capsys.readouterr().err


def test_require_tty_refuses_without_tty(sandbox):
    from conftest import load_epass
    mod = load_epass()
    sandbox.monkeypatch.setattr("sys.stdin", open(os.devnull))
    with pytest.raises(SystemExit) as exc:
        mod._require_tty()
    assert exc.value.code == 1


def test_die_writes_to_stderr(ep, capsys):
    with pytest.raises(SystemExit) as exc:
        ep.die("boom")
    out = capsys.readouterr()
    assert exc.value.code == 1 and out.out == "" and "boom" in out.err
