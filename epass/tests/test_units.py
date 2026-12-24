"""Pure-function tests: parsing, formatting, quoting, header format, picker helpers."""
import argparse
import subprocess

import pytest


# -- TTL parsing and formatting ----------------------------------------------

@pytest.mark.parametrize("text,hours", [
    ("1", 1.0), ("4", 4.0), ("0.5", 0.5),
    ("30m", 0.5), ("90m", 1.5), ("45s", 45 / 3600), ("2h", 2.0), (" 3h ", 3.0),
])
def test_parse_ttl_hours_accepts(ep, text, hours):
    assert ep.parse_ttl_hours(text) == pytest.approx(hours)


@pytest.mark.parametrize("text", ["", "abc", "0", "-1", "-5m", "1d", "m", "1.2.3"])
def test_parse_ttl_hours_rejects(ep, text):
    with pytest.raises(argparse.ArgumentTypeError):
        ep.parse_ttl_hours(text)


def test_format_hours(ep):
    assert ep.format_hours(1) == "1h"
    assert ep.format_hours(0.5) == "30m"
    assert ep.format_hours(45 / 3600) == "45s"


# -- paste parser ------------------------------------------------------------

def test_parse_paste_basic(ep):
    variables, skipped, detected = ep.parse_paste_blob(
        "AWS_ACCESS_KEY_ID=AKIA123\nexport AWS_SECRET_ACCESS_KEY='s3cr3t'\nX=\"quoted\"\n")
    assert variables == [("AWS_ACCESS_KEY_ID", "AKIA123"),
                         ("AWS_SECRET_ACCESS_KEY", "s3cr3t"),
                         ("X", "quoted")]
    assert skipped == [] and detected == []


def test_parse_paste_value_may_contain_equals(ep):
    variables, _, _ = ep.parse_paste_blob("TOKEN=abc==\nURL=https://h/?a=b&c=d")
    assert variables == [("TOKEN", "abc=="), ("URL", "https://h/?a=b&c=d")]


def test_parse_paste_skips_invalid_keys_and_noise(ep):
    variables, skipped, _ = ep.parse_paste_blob("1BAD=x\nwith space=y\n\njust text\nGOOD=z\n")
    assert variables == [("GOOD", "z")]
    assert skipped == ["1BAD", "with space"]


def test_parse_paste_detects_bare_docker_token(ep):
    variables, _, detected = ep.parse_paste_blob("dckr_pat_AbC-123_xyz\n")
    assert variables == [("DOCKER_TOKEN", "dckr_pat_AbC-123_xyz")]
    assert detected == ["DOCKER_TOKEN"]


def test_parse_paste_docker_token_does_not_override_key_value(ep):
    variables, _, detected = ep.parse_paste_blob("MY_TOKEN=dckr_pat_abc\n")
    assert variables == [("MY_TOKEN", "dckr_pat_abc")]
    assert detected == []


def test_parse_paste_newline_token(ep):
    variables, skipped, _ = ep.parse_paste_blob(
        "GOOGLE_CLIENT_ID=abc..|\\n|..GOOGLE_CLIENT_SECRET=xyz")
    assert variables == [("GOOGLE_CLIENT_ID", "abc"), ("GOOGLE_CLIENT_SECRET", "xyz")]
    assert skipped == []


def test_parse_paste_newline_token_mixed_with_real_lines(ep):
    variables, _, _ = ep.parse_paste_blob("A=1..|\\n|..B='two'\nexport C=3..|\\n|..")
    assert variables == [("A", "1"), ("B", "two"), ("C", "3")]


def test_newline_token_is_not_stored(ep, sandbox, answers):
    answers(["dev"])
    ep.store_in_gopass("GOOGLE_CLIENT_ID=abc..|\\n|..GOOGLE_CLIENT_SECRET=xyz\n")
    assert sandbox.get("google/dev").decode() == (
        "export GOOGLE_CLIENT_ID='abc'\nexport GOOGLE_CLIENT_SECRET='xyz'\n")


@pytest.mark.parametrize("name,provider", [
    ("AWS_REGION", "aws"), ("GITHUB_TOKEN", "github"), ("GH_TOKEN", "github"),
    ("AZURE_CLIENT_ID", "azure"), ("ARM_TENANT_ID", "azure"),
    ("GOOGLE_API_KEY", "google"), ("GCP_PROJECT", "google"), ("GCLOUD_X", "google"),
    ("DIGITALOCEAN_TOKEN", "digitalocean"), ("DO_TOKEN", "digitalocean"),
    ("aws_lower", "aws"), ("SOMETHING", "other"),
])
def test_detect_provider(ep, name, provider):
    assert ep.detect_provider(name) == provider


# -- shell quoting (run through a real bash) ---------------------------------

@pytest.mark.parametrize("value", [
    "plain", "has space", "it's", "'", "''", "$(touch PWNED)", "`touch PWNED`",
    "$HOME", '"double"', "a\\b", "new\nline", "semi; touch PWNED", "",
])
def test_shell_single_quote_survives_eval(ep, value, tmp_path):
    line = f"export V={ep.shell_single_quote(value)}"
    script = f'cd "{tmp_path}"; eval {_bash_arg(line)}; printf %s "$V"'
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    assert out.stdout == value
    assert not (tmp_path / "PWNED").exists()


def _bash_arg(text):
    return "'" + text.replace("'", "'\"'\"'") + "'"


# -- config-file header --------------------------------------------------------

SHA = "a" * 64


def test_file_header_full(ep):
    m = ep.FILE_HEADER.match(f"# path:/etc/app.cfg|root:adm|0640|sha256:{SHA}")
    assert m.groups() == ("/etc/app.cfg", "root", "adm", "0640", SHA)


def test_file_header_sha_optional(ep):
    m = ep.FILE_HEADER.match("# path:/etc/app.cfg|root:adm|640")
    assert m.groups() == ("/etc/app.cfg", "root", "adm", "640", None)


@pytest.mark.parametrize("line", [
    "path:/etc/x|root:adm|0640",
    "# path:relative/x|root:adm|0640",
    "# path:/etc/x|root|0640",
    "# path:/etc/x|root:adm|0999",
    "# path:/etc/x|root:adm|0640|sha256:short",
    "export A='b'",
    "",
])
def test_file_header_rejects(ep, line):
    assert ep.FILE_HEADER.match(line) is None


# -- picker helpers --------------------------------------------------------------

def test_text_width_counts_wide_characters(ep):
    assert ep._text_width("abc") == 3
    assert ep._text_width("\U0001F511 x") == 4      # emoji is two columns
    assert ep._text_width("日本") == 4
    assert ep._text_width("é") == 1           # combining accent has no width


def test_clip(ep):
    assert ep._clip("short", 10) == "short"
    assert ep._clip("abcdefghij", 5) == "abcd…"
    assert ep._text_width(ep._clip("\U0001F511 abcdefgh", 6)) <= 6


def test_picker_filter_requires_all_terms(ep):
    p = ep.Picker([("aws/dev", "aws/dev"), ("aws/prod", "aws/prod"), ("gh/dev", "gh/dev")])
    assert [v for v, _ in p._filtered("")] == ["aws/dev", "aws/prod", "gh/dev"]
    assert [v for v, _ in p._filtered("aws dev")] == ["aws/dev"]
    assert [v for v, _ in p._filtered("DEV")] == ["aws/dev", "gh/dev"]
    assert p._filtered("nothing") == []


def test_picker_accepts_plain_strings(ep):
    assert ep.Picker(["a", "b"]).items == [("a", "a"), ("b", "b")]


def test_picker_settings_defaults(ep):
    colors, box, is_ascii = ep._picker_settings()
    assert colors == ep.PICKER_THEMES["dark"]
    assert box == ep.PICKER_BORDERS["single"] and not is_ascii


def test_picker_settings_env_overrides_file(ep, sandbox):
    sandbox.epass_home.mkdir(parents=True)
    (sandbox.epass_home / "picker.conf").write_text("theme=light\nborder=ascii\n# comment\n")
    colors, box, is_ascii = ep._picker_settings()
    assert colors == ep.PICKER_THEMES["light"] and is_ascii
    sandbox.monkeypatch.setenv("EPASS_PICKER_THEME", "solarized")
    sandbox.monkeypatch.setenv("EPASS_PICKER_COLORS", "border=34,sel=1;7,bogus=1,item=x")
    colors, _, _ = ep._picker_settings()
    assert colors["border"] == "34" and colors["sel"] == "1;7"
    assert colors["item"] == ep.PICKER_THEMES["solarized"]["item"]   # invalid code ignored


def test_picker_settings_no_color_forces_mono(ep, sandbox):
    sandbox.monkeypatch.setenv("NO_COLOR", "1")
    sandbox.monkeypatch.setenv("EPASS_PICKER_THEME", "light")
    colors, _, _ = ep._picker_settings()
    assert colors == ep.PICKER_THEMES["mono"]


def test_picker_settings_unknown_theme_falls_back(ep, sandbox):
    sandbox.monkeypatch.setenv("EPASS_PICKER_THEME", "neon")
    assert ep._picker_settings()[0] == ep.PICKER_THEMES["dark"]
