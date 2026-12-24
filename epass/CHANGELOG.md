# Changelog

All notable changes to epass are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/):

- MAJOR: changes that break existing use (store location or entry format, removed commands)
- MINOR: new features
- PATCH: fixes

The version lives in `EPASS_VERSION` in the script; `epass --version` prints it.

## [1.3.0]

### Changed
- One option style: actions are flags only. `epass chpass` is now `epass --chpass`, so a bare word is never a command and a file named `chpass` needs no special path.
- At most one action (`--init`, `--reset`, `--migrate`, `--chpass`) per run, and an action cannot be combined with `PATH`. `--ttl` and `--max-ttl` only go with a paste, a stored file or `--migrate`. Conflicts are now an error; before, `--migrate PATH` silently dropped the file.

## [1.2.1]

### Fixed
- `epass chpass` used to ignore any other option and run anyway, so `epass --reset chpass` skipped the reset without a word. It now stops with an error. Only `-v` can be combined with it.

## [1.2.0]

### Added
- `epass chpass` changes the passphrase of the `gopass@local` GPG key. It checks the current passphrase first, asks for the new one twice, hands both to gpg over a pseudo-terminal (never on a command line), verifies the new passphrase works, and drops gpg-agent's cache. The store is not re-encrypted; only the key's passphrase changes.
- `chpass` is a command word, so a config file literally named `chpass` must be stored as `epass ./chpass` (any path other than the bare word works).

## [1.1.0]

### Added
- A pasted line may contain the literal token `..|\n|..`, which epass converts to a real (Unix) newline before parsing. `GOOGLE_CLIENT_ID=abc..|\n|..GOOGLE_CLIENT_SECRET=xyz` is stored as two `export` lines.
- README and this changelog.
- Test suite under `tests/` (pytest, with a stub gopass) and a GitHub Actions workflow that runs it on every push.

## [1.0.1]

### Added
- `-v` / `--verbose`. Routine status lines ("store verified", "cache unchanged") now print only with it.

### Changed
- Errors and warnings go to stderr, so they never mix into captured output.
- One shared `list_entries()` replaces several near-identical gopass list calls.
- Entry-name and folder prompts, and the overwrite check, are shared between pasted secrets and config files.
- `setup_gopass` is split into small steps; the script is regrouped into labeled sections.
- Removed em dashes from output and comments.

## [1.0.0]

Baseline for semantic versioning.

### Added
- Masked paste of `KEY=value` credentials, stored as `export KEY='value'` entries in gopass (GnuPG backend).
- `eload`, `ezap`, `elist`, `eshow`, `elock` and `ehelp` shell helpers in `~/.epassrc`.
- `epass PATH` to store a config file verbatim (path, owner:group, mode and SHA-256 recorded) and restore it with `eload`.
- Inline popup picker for `eload` with no argument (themes, ASCII border, type-to-filter).
- `--ttl` / `--max-ttl` cache timeouts, applied through gpg-agent.
- `--migrate` and a read-only fallback to a store made by an older epass.
- Versioned `~/.epassrc` with a notice when this shell's helpers are stale.

### Changed
- epass now keeps its own isolated gopass store in `~/.epass` and never touches `~/.password-store`.

### Security
- Values are single-quoted, so `eload` cannot execute command substitution in a pasted secret.
- Interactive-only by design: there is no non-interactive input mode.
