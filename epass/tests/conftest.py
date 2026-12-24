"""
Shared test fixtures for epass.

The tests never touch a real gopass, GnuPG keyring or the caller's home
directory. Each test gets:

  * an empty HOME under pytest's tmp_path,
  * a stub `gopass` on PATH that keeps entries as plain files (no encryption),
    with separate "new" (epass) and "old" (default gopass location) stores,
  * a freshly imported copy of the epass script, because the script computes
    its paths from HOME when it is imported.

Nothing here feeds plaintext secrets to epass non-interactively in production:
the stub and the scripted input() exist only so the test suite can exercise
the code paths. epass itself keeps refusing to run without a TTY.
"""
import importlib.machinery
import importlib.util
import os
import sys
import textwrap
from pathlib import Path

import pytest

EPASS_SCRIPT = Path(__file__).resolve().parent.parent / "epass"

STUB_GOPASS = textwrap.dedent('''\
    #!/usr/bin/env python3
    """Test stub for gopass: entries are plain files; no encryption."""
    import os, sys

    root = os.environ["STUB_ROOT"]
    store = os.path.join(root, "new" if os.environ.get("PASSWORD_STORE_DIR") else "old")
    os.makedirs(store, exist_ok=True)
    args = sys.argv[1:]
    cmd = args[0] if args else ""
    flags = [a for a in args[1:] if a.startswith("-")]
    names = [a for a in args[1:] if not a.startswith("-")]

    def path_of(name):
        return os.path.join(store, *name.split("/"))

    if cmd == "version":
        print("gopass 1.15.0 (stub)")
    elif cmd == "config":
        if names:
            sys.exit(0)
        if os.environ.get("STUB_MOUNT"):
            print("mounts.path = " + os.environ["STUB_MOUNT"])
        elif os.environ.get("PASSWORD_STORE_DIR"):
            print("mounts.path = ~/store")
        else:
            print("mounts.path = " + store)
    elif cmd == "list":
        if os.environ.get("STUB_FAIL_LIST"):
            sys.exit(1)
        found = []
        for d, _dirs, files in os.walk(store):
            for f in files:
                found.append(os.path.relpath(os.path.join(d, f), store))
        print("\\n".join(sorted(found)))
    elif cmd == "show":
        name = names[0]
        if os.environ.get("STUB_FAIL_SHOW") == name or os.environ.get("STUB_FAIL_SHOW") == "*":
            sys.stderr.write("gpg: decryption failed: No secret key\\n")
            sys.exit(2)
        try:
            with open(path_of(name), "rb") as f:
                data = f.read()
        except OSError:
            sys.stderr.write("Error: entry is not in the password store\\n")
            sys.exit(1)
        mode = os.environ.get("STUB_SHOW_NEWLINE_MODE", "exact")
        if mode == "add" and not data.endswith(b"\\n"):
            data += b"\\n"
        elif mode == "strip" and data.endswith(b"\\n"):
            data = data[:-1]
        sys.stdout.buffer.write(data)
    elif cmd == "insert":
        name = names[0]
        data = sys.stdin.buffer.read()
        os.makedirs(os.path.dirname(path_of(name)), exist_ok=True)
        with open(path_of(name), "wb") as f:
            f.write(data)
    elif cmd == "rm":
        try:
            os.remove(path_of(names[0]))
        except OSError:
            pass
    else:
        sys.exit(0)
''')


class Sandbox:
    """A throwaway HOME plus stub gopass, and helpers to look inside them."""

    def __init__(self, root, monkeypatch):
        self.root = Path(root)
        self.home = self.root / "home"
        self.bin = self.root / "bin"
        self.stub_root = self.root / "stub"
        for d in (self.home, self.bin, self.stub_root):
            d.mkdir(parents=True)
        gp = self.bin / "gopass"
        gp.write_text(STUB_GOPASS.replace("#!/usr/bin/env python3", f"#!{sys.executable}"))
        gp.chmod(0o755)
        wrapper = self.bin / "epass"
        wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{EPASS_SCRIPT}" "$@"\n')
        wrapper.chmod(0o755)

        monkeypatch.setenv("HOME", str(self.home))
        monkeypatch.setenv("PATH", f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("STUB_ROOT", str(self.stub_root))
        for var in ("STUB_MOUNT", "STUB_FAIL_LIST", "STUB_FAIL_SHOW", "STUB_SHOW_NEWLINE_MODE",
                    "EPASS_RC_LOADED", "NO_COLOR", "EPASS_PICKER_THEME",
                    "EPASS_PICKER_BORDER", "EPASS_PICKER_COLORS", "SHELL"):
            monkeypatch.delenv(var, raising=False)
        self.monkeypatch = monkeypatch

    # -- stub store helpers -------------------------------------------------
    def entry_path(self, name, store="new"):
        return self.stub_root / store / Path(*name.split("/"))

    def put(self, name, content, store="new"):
        p = self.entry_path(name, store)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode())

    def get(self, name, store="new"):
        return self.entry_path(name, store).read_bytes()

    def has(self, name, store="new"):
        return self.entry_path(name, store).exists()

    def entries(self, store="new"):
        base = self.stub_root / store
        if not base.exists():
            return []
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file())

    # -- epass state --------------------------------------------------------
    @property
    def epass_home(self):
        return self.home / ".epass"

    def mark_store_initialized(self):
        """What _epass_store_exists() looks for."""
        d = self.epass_home / "store"
        d.mkdir(parents=True, exist_ok=True)
        (d / ".gpg-id").write_text("gopass@local\n")

    def env(self, **extra):
        """Environment for child processes (terminal tests)."""
        e = {k: v for k, v in os.environ.items()
             if k not in ("GOPASS_HOMEDIR", "PASSWORD_STORE_DIR", "NO_COLOR")}
        e.update(HOME=str(self.home), STUB_ROOT=str(self.stub_root), TERM="xterm",
                 LANG="C.UTF-8", LC_ALL="C.UTF-8")
        e["PATH"] = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        e.update(extra)
        return e


def load_epass():
    """Import the epass script as a module (its __main__ block does not run)."""
    loader = importlib.machinery.SourceFileLoader("epass_under_test", str(EPASS_SCRIPT))
    spec = importlib.util.spec_from_loader("epass_under_test", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    # The module sets GOPASS_HOMEDIR / PASSWORD_STORE_DIR in os.environ when
    # imported; put the originals back afterwards so tests stay independent.
    saved = {k: os.environ.get(k) for k in ("GOPASS_HOMEDIR", "PASSWORD_STORE_DIR")}
    for k in saved:
        os.environ.pop(k, None)
    sb = Sandbox(tmp_path, monkeypatch)
    yield sb
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


@pytest.fixture
def ep(sandbox):
    """The epass module, imported inside the sandbox, with a TTY check that passes."""
    module = load_epass()
    module._require_tty = lambda: None
    return module


@pytest.fixture
def answers(monkeypatch):
    """Script input() prompts: answers(["y", "aws", ...]). Prompts are returned for assertions."""
    asked = []

    def script(values):
        it = iter(values)

        def fake_input(prompt=""):
            asked.append(prompt)
            try:
                return next(it)
            except StopIteration:
                raise AssertionError(f"unexpected extra prompt: {prompt!r}")
        monkeypatch.setattr("builtins.input", fake_input)
        return asked
    return script


def current_owner_group():
    import grp
    import pwd
    return (pwd.getpwuid(os.geteuid()).pw_name, grp.getgrgid(os.getegid()).gr_name)
