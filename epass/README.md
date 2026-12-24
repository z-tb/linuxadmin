# epass

A small Python CLI around [gopass](https://github.com/gopasspw/gopass) and GnuPG for
ephemeral containers. You paste credentials once, they are stored encrypted, and
`eload` puts them back into your shell later. Nothing ends up in shell history,
terminal scrollback or a plaintext file.

```
epass                  # paste KEY=value lines (input is masked), choose where to store them
epass /etc/app.cfg     # or store a whole config file, with its owner, group and mode
eload aws/dev          # export the variables into this shell, or restore the file
```

The current version is in `EPASS_VERSION` at the top of the script. Run `epass --version`.
Release notes are in [CHANGELOG.md](CHANGELOG.md).

## Design rules

- **Interactive only.** epass refuses to read secrets, store files, restore files or
  migrate unless it is attached to a terminal. There is no flag, pipe or environment
  variable that feeds it input. This is deliberate: automating input would mean
  passing plaintext credentials through something other than your own keyboard, and
  that is exactly the leak epass exists to prevent. It also keeps scripts and AI
  tools from driving it.
- **GnuPG only.** No other encryption backend.
- **No systemd.** Cache timeouts are handled by gpg-agent, not by a service.
- **Its own store.** epass keeps everything under `~/.epass` and never touches
  `~/.password-store` or any gopass setup you already have.

## Install

Requirements: Python 3.10 or newer, `gopass`, `gpg` (with `gpgconf`), `bash` or `zsh`.

```
install -m 755 epass /usr/local/bin/epass
epass
```

The first run offers to create the store and a throwaway GPG identity
(`gopass@local`), then offers to install the shell helpers. If you decline, run
`epass --init` later. The helpers live in `~/.epassrc` and are loaded from
`~/.bashrc` or `~/.zshrc`. To use them in the current shell:

```
source ~/.epassrc
```

## Daily use

### Store credentials

Run `epass` and paste `KEY=value` lines. The paste is masked (you see `*`). Press
Enter, then Ctrl+D to finish; Ctrl+C or Esc cancels. Lines may start with `export`
and values may be quoted. A bare Docker token (`dckr_pat_...`) is stored as
`DOCKER_TOKEN`. Keys that are not valid shell names are skipped and listed.

Several pairs can also be pasted on one line by separating them with the token
`..|\n|..`, which epass turns into a newline (the token itself is not stored):

```
GOOGLE_CLIENT_ID=abc123..|\n|..GOOGLE_CLIENT_SECRET=xyz789
```

is stored the same as two separate lines. The token is expanded before anything
else is parsed, so a real secret value must not contain it.

You then pick a folder (`aws`, `github`, ... , suggested from the key prefixes) and
a name (`dev`, `prod`, ...). The entry is saved as `folder/name`. If it already
exists you are asked before anything is overwritten.

Values are stored single-quoted (`export KEY='value'`), so a pasted
`$(command)` is data and is never executed when loaded.

### Store a config file

```
epass /etc/strata-bot.cfg
```

The file is stored exactly as it is, with a header recording its absolute path,
owner:group, mode and a SHA-256. Text files up to 512 KiB are supported. Contents
are never printed. If you cannot read the file, epass reads it with `sudo`.

### Shell helpers

| Command | What it does |
|---|---|
| `eload [path]` | Export a credential entry into this shell, or restore a stored config file. With no path, opens the picker. |
| `ezap <path>` | Unset the variables an entry exported. |
| `elist` | List entries. 🔑 is credentials, 📄 is a config file. |
| `eshow <path>` | Print an entry's raw `export` lines. |
| `elock` | Drop the GPG passphrase cache now. |
| `ehelp` | Show this list. |

Restoring a config file shows the destination, owner and mode and asks `[y/N]`
before writing. It writes a new file with the right owner and mode and renames it
into place, so the old file survives a failure. It refuses to write through a
symlink, into a missing directory, or as an owner or group that does not exist on
this machine. It uses `sudo` only when it needs to.

### The picker

`eload` with no argument opens a small popup under the cursor. It does not clear
the screen.

| Key | Action |
|---|---|
| Up / Down, Ctrl-P / Ctrl-N | Move |
| PgUp / PgDn, Home / End | Jump |
| Type | Filter (every word must match) |
| Backspace / Ctrl-U | Edit or clear the filter |
| Enter | Select |
| Esc / Ctrl-C | Cancel |

Appearance is configurable in `~/.epass/picker.conf` (`key=value` lines) or with
environment variables, which win:

| Setting | Variable | Values |
|---|---|---|
| theme | `EPASS_PICKER_THEME` | `dark` (default), `light`, `solarized`, `mono` |
| border | `EPASS_PICKER_BORDER` | `single`, `ascii` |
| colors | `EPASS_PICKER_COLORS` | e.g. `border=34,sel=7` (elements: border title item sel hint match) |

`NO_COLOR` forces the mono theme. Only the 16 basic ANSI colors are used, so your
terminal theme decides the actual shades.

### Cache time

gpg-agent holds your passphrase after you enter it. Control how long:

```
epass --ttl 30m --max-ttl 2h
```

A bare number is hours; suffix `s` or `m` for seconds or minutes. Defaults are 1h
idle and 4h maximum. The values stick until you change them. `elock` clears the
cache immediately.

### Change the passphrase

```
epass --chpass
```

Asks for the current passphrase, then the new one twice, and changes the passphrase
of the `gopass@local` key. The store is not re-encrypted. A wrong current
passphrase changes nothing, and the new one is verified before epass reports
success. gpg-agent's cache is dropped, so the next `eload` asks for the new one.

### Other options

Actions (`--init`, `--reset`, `--migrate`, `--chpass`) are flags, only one can be given per run, and none combines with a `PATH`. `--ttl` and `--max-ttl` go with a paste, a stored file or `--migrate`.

| Option | Purpose |
|---|---|
| `-v`, `--verbose` | Show routine status lines. Errors always go to stderr. |
| `--init` | Install or refresh the shell helpers. |
| `--migrate` | Copy entries from an older store (see below). |
| `--chpass` | Change the GPG passphrase (see above). |
| `--reset` | Delete the epass store and the `gopass@local` key. Irreversible. |
| `-V`, `--version` | Print the version. |

## Security model

What epass protects against:

- Secrets in shell history, scrollback, process arguments and plaintext files. They
  are typed or pasted into a masked prompt and passed to gopass on stdin.
- Command injection through a stored value (single-quoting, see above).
- Writing to the wrong store. epass asks gopass where its store is and stops if
  that is outside `~/.epass`.
- Silent overwrites. Collisions are checked from the entry list, not by decrypting.

What it does not protect against:

- Anything running as your user while the passphrase is cached. gpg-agent will
  decrypt for any same-user process during the cache window. Keep `--ttl` short
  and use `elock`.
- Someone who can edit the store. Any same-user process can replace an entry. For
  config files, the confirmation prompt at restore is your check on the
  destination path, so read it.
- Secrets after they are loaded. `eload` puts them in your shell's environment,
  where child processes can see them.

The container's GPG identity is a generic `gopass@local` key and the store is
expected to be thrown away with the container. It is not a long-term vault.

## Migrating from an older epass

Older versions used gopass's default store, which may be your own. Run:

```
epass --migrate
```

(or answer `m` at the first-run prompt). You choose which entries to copy. Nothing
is deleted from the old store and existing names are skipped, not overwritten.
You can also opt in to a read-only fallback to the old store; `elist` marks those
entries "old store" and config files cannot be restored from there until migrated.

## Troubleshooting

**`eload` or `elist` shows the wrong entries, or a notice says helpers are out of
date.** Your shell loaded an older `~/.epassrc`. Run `source ~/.epassrc`. epass
prints this notice at exit when it detects the mismatch.

**"A gopass store exists ... but is not usable."** The store's GPG key is missing
from this keyring, typically a new container reusing an old store. `epass --reset`
discards it and starts fresh.

**I forgot the passphrase.** There is no recovery. `epass --reset` starts over and
the old entries are lost. To change a passphrase you know, use `epass --chpass`.

**Which key does epass use?** Run `cat ~/.epass/store/.gpg-id` and
`gpg --list-secret-keys gopass@local`.

**"Could not append to ~/.bashrc".** The file is not writable. Add
`[ -f ~/.epassrc ] && source ~/.epassrc` yourself.

**"This operation needs an interactive terminal."** By design, see the design rules.

## Development

```
pip install -r epass/requirements-dev.txt
python -m pytest epass/tests
```

The tests use a stub `gopass` that keeps entries as plain files, so they do not
need gopass or a GPG keyring and never touch your home directory. The popup tests
run the picker in a pseudo-terminal and read a virtual screen. The suite does not
exercise real gopass or real GnuPG. GitHub Actions runs it on Python 3.10 and 3.12
for every push (`.github/workflows/epass-tests.yml`).

Versioning follows [Semantic Versioning](https://semver.org/): MAJOR for changes
that break existing use (store location, entry format, removed commands), MINOR
for features, PATCH for fixes. When you release, update `EPASS_VERSION`, the
version history in the script header and `CHANGELOG.md` together; a test checks
that the changelog and script agree.

Not implemented yet: mounting per-app gopass stores (see the `TODO(mounted-store)`
comments in the script).
