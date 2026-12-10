"""Behaviour tests for provider authentication, local 0600 credential store, and rotation."""

import getpass
import io
import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from phi.backends.auth import AuthSource, CredentialStore
from phi.backends.cli import CLI_SPECS, CliBackend
from phi.backends.registry import BackendRegistry
from phi.cli.main import main
from phi.core.errors import AuthError


def test_credential_store_permissions_precedence_rotation_and_remove(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CredentialStore writes 0600 files atomically, enforces rotation change, and prefers env."""
    cred_path = tmp_path / "phi" / "credentials.json"
    store = CredentialStore(cred_path)

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert store.resolve("deepseek", "DEEPSEEK_API_KEY") == ("", AuthSource.NONE)
    assert store.mask("") == ""
    assert store.mask("short") == "****"
    assert store.mask("sk-1234567890ab") == "sk-1...ab"

    first = store.set_secret("deepseek", "sk-initial-key-11")
    assert first.previous_masked == ""
    assert first.current_masked == "sk-i...11"
    assert first.rotations == 0
    assert stat.S_IMODE(cred_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(cred_path.parent.stat().st_mode) == 0o700
    assert store.resolve("deepseek", "DEEPSEEK_API_KEY") == ("sk-initial-key-11", AuthSource.STORE)

    with pytest.raises(AuthError, match="identical"):
        store.set_secret("deepseek", "sk-initial-key-11", require_change=True)

    rotated = store.set_secret("deepseek", "sk-rotated-key-99", require_change=True)
    assert rotated.previous_masked == "sk-i...11"
    assert rotated.current_masked == "sk-r...99"
    assert rotated.rotations == 1

    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-env-override-77")
    assert store.resolve("deepseek", "DEEPSEEK_API_KEY") == ("sk-env-override-77", AuthSource.ENV)

    assert store.remove("deepseek") is True
    assert store.remove("deepseek") is False

    with pytest.raises(AuthError, match="empty secret"):
        store.set_secret("deepseek", "   ")

    cred_path.write_text("{corrupt", encoding="utf-8")
    with pytest.raises(AuthError, match="could not read"):
        store.load()


def test_credential_store_default_path_honors_env_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """default_path prefers PHI_CREDENTIALS_FILE, then XDG_CONFIG_HOME."""
    custom = tmp_path / "custom.json"
    monkeypatch.setenv("PHI_CREDENTIALS_FILE", str(custom))
    assert CredentialStore.default_path() == custom

    monkeypatch.delenv("PHI_CREDENTIALS_FILE", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert CredentialStore.default_path() == tmp_path / "xdg" / "phi" / "credentials.json"


def test_cli_auth_set_rotate_status_remove_and_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`phi auth` manages API keys via stdin/getpass, rotates safely, and runs official CLI login."""
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    store = CredentialStore(tmp_path / "credentials.json")
    registry = BackendRegistry(store=store)

    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-first-secret-01\n"))
    assert main(["auth", "set", "deepseek", "--stdin"], registry=registry) == 0
    assert "sk-f...01" in capsys.readouterr().out

    assert main(["auth", "status", "--json"], registry=registry) == 0
    rows = json.loads(capsys.readouterr().out)
    ds = next(row for row in rows if row["provider"] == "deepseek")
    assert ds["source"] == "store"
    assert ds["masked"] == "sk-f...01"
    assert ds["rotations"] == 0
    assert "sk-first-secret-01" not in json.dumps(rows)

    monkeypatch.setattr(getpass, "getpass", lambda _prompt: "sk-second-secret-02")
    assert main(["auth", "rotate", "deepseek"], registry=registry) == 0
    out = capsys.readouterr().out
    assert "rotated sk-f...01 -> sk-s...02" in out
    assert "rotations: 1" in out

    assert main(["auth", "status"], registry=registry) == 0
    table = capsys.readouterr().out
    assert "deepseek" in table and "rot=1" in table

    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-second-secret-02\n"))
    assert main(["auth", "rotate", "deepseek", "--stdin"], registry=registry) == 1
    assert "identical" in capsys.readouterr().err

    assert main(["auth", "set", "agy-cli", "--stdin"], registry=registry) == 1
    assert "phi auth login agy-cli" in capsys.readouterr().err

    assert main(["auth", "set", "local", "--stdin"], registry=registry) == 1
    assert "local endpoint" in capsys.readouterr().err

    launched: list[list[str]] = []
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda cmd, **_kw: (launched.append(cmd), subprocess.CompletedProcess(cmd, 0))[1],
    )
    assert main(["auth", "login", "claude-cli"], registry=registry) == 0
    assert launched == [["claude", "auth", "login"]]

    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert main(["auth", "login", "codex-cli"], registry=registry) == 1
    assert "not found on PATH" in capsys.readouterr().err

    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-third-secret-03\n"))
    assert main(["auth", "login", "deepseek", "--stdin"], registry=registry) == 0
    assert "rotated sk-s...02 -> sk-t...03" in capsys.readouterr().out

    assert main(["auth", "remove", "deepseek"], registry=registry) == 0
    assert "removed" in capsys.readouterr().out
    assert main(["auth", "remove", "deepseek"], registry=registry) == 0
    assert "not stored" in capsys.readouterr().out

    assert main(["auth"], registry=registry) == 0
    guide = capsys.readouterr().out
    assert "phi auth set <provider>" in guide
    assert "openrouter" in guide and "<unset>" in guide

    assert main(["auth", "set"], registry=registry) == 0
    assert "phi auth rotate <provider>" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("provider", "expected_cmd"),
    [
        ("agy-cli", ["agy", "login"]),
        ("gemini-cli", ["gemini"]),
        ("claude-cli", ["claude", "auth", "login"]),
        ("codex-cli", ["codex", "login"]),
    ],
)
def test_cli_login_commands_match_official_binaries(
    provider: str,
    expected_cmd: list[str],
) -> None:
    """Every registered CLI provider declares its official interactive login argv."""
    spec = next(item for item in CLI_SPECS if item.provider == provider)
    assert CliBackend(spec).login_command() == expected_cmd
