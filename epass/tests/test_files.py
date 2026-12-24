"""Config files: `epass PATH` storing and `eload` restoring, byte for byte."""
import hashlib
import os
import stat

import pytest

from conftest import current_owner_group

OWNER, GROUP = current_owner_group()

CASES = {
    "plain": b"KEY=1\nOTHER=two\n",
    "no_trailing_newline": b"KEY=1\nLAST=no-newline",
    "crlf": b"A=1\r\nB=2\r\n",
    "dollar_line_endings": b"A=1$\nB=2$\n",           # a literal $ is data, not a line ending
    "unicode": "name=Zoë ☃ 日本\n".encode(),
    "leading_and_trailing_blank_lines": b"\n\nA=1\n\n\n",
    "looks_like_a_header": b"# path:/etc/shadow|root:root|0777\nA=1\n",
    "empty": b"",
    "only_newline": b"\n",
    "single_quotes_and_dollars": b"P='it''s'\nQ=$(id)\nR=`id`\n",
}


def store(ep, answers, src, entry=("strata", "bot-config")):
    answers(list(entry))
    ep.store_file_in_gopass(str(src))


def restore(ep, answers, name, reply="y"):
    answers([reply])
    with pytest.raises(SystemExit) as exc:
        ep.restore_file_from_gopass(name)
    return exc.value.code


@pytest.mark.parametrize("data", CASES.values(), ids=CASES.keys())
@pytest.mark.parametrize("newline_mode", ["exact", "add", "strip"])
def test_round_trip_is_byte_identical(ep, sandbox, answers, tmp_path, data, newline_mode):
    src = tmp_path / "app.cfg"
    src.write_bytes(data)
    os.chmod(src, 0o640)
    store(ep, answers, src)

    src.write_bytes(b"clobbered")
    os.chmod(src, 0o600)
    sandbox.monkeypatch.setenv("STUB_SHOW_NEWLINE_MODE", newline_mode)
    assert restore(ep, answers, "strata/bot-config") == 0

    assert src.read_bytes() == data
    assert stat.S_IMODE(src.stat().st_mode) == 0o640


def test_store_records_header_index_and_checksum(ep, sandbox, answers, tmp_path):
    src = tmp_path / "app.cfg"
    src.write_bytes(b"A=1\n")
    os.chmod(src, 0o640)
    store(ep, answers, src)

    digest = hashlib.sha256(b"A=1\n").hexdigest()
    first, _, body = sandbox.get("strata/bot-config").decode().partition("\n")
    assert first == f"# path:{src.resolve()}|{OWNER}:{GROUP}|0640|sha256:{digest}"
    assert body == "A=1\n"
    assert (sandbox.epass_home / "files").read_text() == "strata/bot-config\n"


def test_restore_recreates_a_deleted_file(ep, sandbox, answers, tmp_path):
    src = tmp_path / "app.cfg"
    src.write_text("A=1\n")
    store(ep, answers, src)
    src.unlink()
    assert restore(ep, answers, "strata/bot-config") == 0
    assert src.read_text() == "A=1\n"
    assert not (tmp_path / "app.cfg.epass-new").exists()


def test_restore_declined_leaves_file_alone(ep, sandbox, answers, tmp_path):
    src = tmp_path / "app.cfg"
    src.write_text("A=1\n")
    store(ep, answers, src)
    src.write_text("changed\n")
    assert restore(ep, answers, "strata/bot-config", reply="n") == 0
    assert src.read_text() == "changed\n"


def test_restore_warns_on_checksum_mismatch(ep, sandbox, answers, tmp_path, capsys):
    src = tmp_path / "app.cfg"
    src.write_text("A=1\n")
    store(ep, answers, src)
    sandbox.put("strata/bot-config", sandbox.get("strata/bot-config") + b"TAMPERED=1\n")
    assert restore(ep, answers, "strata/bot-config") == 0
    assert "don't match the checksum" in capsys.readouterr().out


def test_restore_prompt_names_the_destination(ep, sandbox, answers, tmp_path):
    src = tmp_path / "app.cfg"
    src.write_text("A=1\n")
    store(ep, answers, src)
    asked = answers(["n"])
    with pytest.raises(SystemExit):
        ep.restore_file_from_gopass("strata/bot-config")
    assert str(src) in asked[-1] and f"{OWNER}:{GROUP}" in asked[-1]


# -- restore refusals: nothing may be written ---------------------------------------

def _refuses(ep, answers, name, capsys, text):
    answers([])
    with pytest.raises(SystemExit) as exc:
        ep.restore_file_from_gopass(name)
    assert exc.value.code == 1
    assert text in capsys.readouterr().err


def test_restore_refuses_symlink_target(ep, sandbox, answers, tmp_path, capsys):
    victim = tmp_path / "victim"
    victim.write_text("precious")
    link = tmp_path / "link.cfg"
    link.symlink_to(victim)
    sandbox.put("x/y", f"# path:{link}|{OWNER}:{GROUP}|0640\nevil\n")
    _refuses(ep, answers, "x/y", capsys, "symlink")
    assert victim.read_text() == "precious"


def test_restore_refuses_unknown_owner(ep, sandbox, answers, tmp_path, capsys):
    sandbox.put("x/y", f"# path:{tmp_path}/f|no-such-user-xyz:{GROUP}|0640\nA\n")
    _refuses(ep, answers, "x/y", capsys, "doesn't exist on this system")
    assert not (tmp_path / "f").exists()


def test_restore_refuses_missing_directory(ep, sandbox, answers, tmp_path, capsys):
    sandbox.put("x/y", f"# path:{tmp_path}/nodir/f|{OWNER}:{GROUP}|0640\nA\n")
    _refuses(ep, answers, "x/y", capsys, "doesn't exist")


def test_restore_refuses_unnormalized_path(ep, sandbox, answers, tmp_path, capsys):
    sandbox.put("x/y", f"# path:{tmp_path}/a/../f|{OWNER}:{GROUP}|0640\nA\n")
    _refuses(ep, answers, "x/y", capsys, "not normalized")


def test_restore_refuses_entry_without_header(ep, sandbox, answers, capsys):
    sandbox.put("x/y", "export A='1'\n")
    _refuses(ep, answers, "x/y", capsys, "no valid config-file header")


def test_restore_refuses_when_decrypt_fails(ep, sandbox, answers, capsys):
    sandbox.put("x/y", "whatever")
    sandbox.monkeypatch.setenv("STUB_FAIL_SHOW", "x/y")
    _refuses(ep, answers, "x/y", capsys, "Failed to load")


def test_restore_refuses_non_utf8(ep, sandbox, answers, capsys):
    sandbox.put("x/y", b"\xff\xfe\x00")
    _refuses(ep, answers, "x/y", capsys, "not valid UTF-8")


def test_restore_refuses_foreign_store(ep, sandbox, answers, capsys):
    sandbox.monkeypatch.setenv("STUB_MOUNT", "/somewhere/else")
    _refuses(ep, answers, "x/y", capsys, "outside")


# -- store refusals ------------------------------------------------------------------

def test_store_missing_file(ep, sandbox, answers, tmp_path, capsys):
    answers([])
    ep.store_file_in_gopass(str(tmp_path / "nope"))
    assert "Cannot stat" in capsys.readouterr().err and sandbox.entries() == []


def test_store_directory(ep, sandbox, answers, tmp_path, capsys):
    answers([])
    ep.store_file_in_gopass(str(tmp_path))
    assert "not a regular file" in capsys.readouterr().err


def test_store_too_large(ep, sandbox, answers, tmp_path, capsys):
    big = tmp_path / "big"
    big.write_bytes(b"x" * (ep.MAX_FILE_BYTES + 1))
    answers([])
    ep.store_file_in_gopass(str(big))
    assert "larger than" in capsys.readouterr().err and sandbox.entries() == []


@pytest.mark.parametrize("data", [b"\xff\xfe binary", b"has\x00nul"])
def test_store_rejects_non_text(ep, sandbox, answers, tmp_path, capsys, data):
    f = tmp_path / "blob.dat"
    f.write_bytes(data)
    answers([])
    ep.store_file_in_gopass(str(f))
    assert "UTF-8 text" in capsys.readouterr().err and sandbox.entries() == []


def test_store_rejects_pipe_in_path(ep, sandbox, answers, tmp_path, capsys):
    f = tmp_path / "a|b"
    f.write_text("x")
    answers([])
    ep.store_file_in_gopass(str(f))
    assert "can't be stored" in capsys.readouterr().err and sandbox.entries() == []


def test_store_follows_collision_cancel(ep, sandbox, answers, tmp_path):
    sandbox.put("strata/bot-config", "original")
    f = tmp_path / "f"
    f.write_text("new")
    answers(["strata", "bot-config", "3"])
    ep.store_file_in_gopass(str(f))
    assert sandbox.get("strata/bot-config") == b"original"


def test_store_collision_rechoose(ep, sandbox, answers, tmp_path):
    sandbox.put("strata/bot-config", "original")
    f = tmp_path / "f"
    f.write_text("new")
    answers(["strata", "bot-config", "2", "strata", "other"])
    ep.store_file_in_gopass(str(f))
    assert sandbox.get("strata/bot-config") == b"original"
    assert sandbox.get("strata/other").decode().endswith("\nnew")
