"""Sovereign local credential store and rotation primitives for phi backends."""

import os
import stat
import tempfile
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from phi.core.errors import AuthError

MIN_MASK_LEN = 8


class AuthSource(StrEnum):
    """Where a backend's active authentication originates."""

    ENV = "env"
    STORE = "store"
    CLI = "cli"
    LOCAL = "local"
    NONE = "none"


class CredentialRecord(BaseModel):
    """One stored provider secret with rotation metadata."""

    model_config = ConfigDict(frozen=True)

    secret: str = Field(description="Stored API key or bearer token for this provider.")
    updated_at: str = Field(description="UTC ISO-8601 timestamp when the secret was last written.")
    rotations: int = Field(
        default=0,
        ge=0,
        description="Number of times this provider secret has been rotated after initial setup.",
    )


class CredentialFile(BaseModel):
    """Versioned JSON document persisted at `${XDG_CONFIG_HOME:-~/.config}/phi/credentials.json`."""

    model_config = ConfigDict(frozen=True)

    version: int = Field(default=1, ge=1, description="Schema version for the credential file.")
    credentials: dict[str, CredentialRecord] = Field(
        default_factory=dict,
        description="Stored credentials indexed by provider name.",
    )


class AuthStatus(BaseModel):
    """Safe, secret-free authentication status for one provider."""

    model_config = ConfigDict(frozen=True)

    provider: str = Field(description="Registered provider identifier.")
    source: AuthSource = Field(
        description="Origin of active credentials: env, store, cli, local, or none."
    )
    available: bool = Field(description="True when the provider can authenticate right now.")
    masked: str = Field(
        default="", description="Redacted fingerprint of the active secret, if any."
    )
    rotations: int = Field(
        default=0, ge=0, description="Recorded rotation count in the local store."
    )
    updated_at: str = Field(
        default="", description="Last UTC update timestamp from the local store."
    )
    detail: str = Field(default="", description="Human-readable location, env var, or CLI binary.")


class RotationResult(BaseModel):
    """Confirmation returned after setting or rotating a stored provider secret."""

    model_config = ConfigDict(frozen=True)

    provider: str = Field(description="Provider whose credential was written.")
    previous_masked: str = Field(
        default="",
        description="Redacted fingerprint of the replaced secret, empty on initial set.",
    )
    current_masked: str = Field(description="Redacted fingerprint of the newly stored secret.")
    rotations: int = Field(ge=0, description="Total rotation count after this write.")
    updated_at: str = Field(description="UTC ISO-8601 timestamp of this write.")


class CredentialStore:
    """Atomic, 0600-permission local credential store with env-var precedence and rotation tracking."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or self.default_path()

    @staticmethod
    def default_path() -> Path:
        """Resolve PHI_CREDENTIALS_FILE, else `${XDG_CONFIG_HOME:-~/.config}/phi/credentials.json`."""
        if override := os.environ.get("PHI_CREDENTIALS_FILE", "").strip():
            return Path(override).expanduser()
        xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
        return base / "phi" / "credentials.json"

    @staticmethod
    def mask(secret: str) -> str:
        """Return a non-reversible redacted fingerprint of a secret."""
        cleaned = secret.strip()
        if not cleaned:
            return ""
        if len(cleaned) <= MIN_MASK_LEN:
            return "****"
        return f"{cleaned[:4]}...{cleaned[-2:]}"

    def load(self) -> CredentialFile:
        """Read and validate the credential file, returning an empty store when absent."""
        if not self.path.is_file():
            return CredentialFile()
        try:
            return CredentialFile.model_validate_json(self.path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            raise AuthError(f"could not read credential store `{self.path}`: {exc}") from exc

    def _save(self, data: CredentialFile) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, stat.S_IRWXU)
        payload = data.model_dump_json(indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".credentials.", dir=self.path.parent)
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, stat.S_IRUSR | stat.S_IWUSR)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_path, self.path)
        except OSError as exc:
            tmp_path.unlink(missing_ok=True)
            raise AuthError(f"could not write credential store `{self.path}`: {exc}") from exc

    def resolve(self, provider: str, env_var: str) -> tuple[str, AuthSource]:
        """Resolve an API secret: explicit environment variable first, then local store."""
        if env_var and (from_env := os.environ.get(env_var, "").strip()):
            return from_env, AuthSource.ENV
        if record := self.load().credentials.get(provider):
            return record.secret, AuthSource.STORE
        return "", AuthSource.NONE

    def http_auth_status(self, provider: str, env_var: str, endpoint: str) -> AuthStatus:
        """Build a secret-free AuthStatus for an HTTP provider backed by env + store."""
        if not env_var:
            return AuthStatus(
                provider=provider,
                source=AuthSource.LOCAL,
                available=True,
                detail=endpoint,
            )
        secret, source = self.resolve(provider, env_var)
        stored = self.load().credentials.get(provider)
        detail = {
            AuthSource.ENV: f"env {env_var}",
            AuthSource.STORE: f"store {self.path}",
            AuthSource.NONE: f"missing env {env_var} or `phi auth set {provider}`",
        }[source]
        return AuthStatus(
            provider=provider,
            source=source,
            available=bool(secret),
            masked=self.mask(secret),
            rotations=stored.rotations if stored else 0,
            updated_at=stored.updated_at if stored else "",
            detail=detail,
        )

    def set_secret(
        self,
        provider: str,
        secret: str,
        *,
        require_change: bool = False,
    ) -> RotationResult:
        """Store or rotate one provider secret atomically with 0600 permissions."""
        cleaned = secret.strip()
        if not cleaned:
            raise AuthError(f"empty secret refused for `{provider}`")
        data = self.load()
        existing = data.credentials.get(provider)
        prev_secret = existing.secret if existing else ""
        if require_change and prev_secret == cleaned:
            raise AuthError(
                f"new secret for `{provider}` is identical to the current stored secret"
            )
        now = datetime.now(UTC).isoformat(timespec="seconds")
        rotations = (existing.rotations + 1) if existing else 0
        updated = {
            **data.credentials,
            provider: CredentialRecord(secret=cleaned, updated_at=now, rotations=rotations),
        }
        self._save(CredentialFile(version=data.version, credentials=updated))
        return RotationResult(
            provider=provider,
            previous_masked=self.mask(prev_secret),
            current_masked=self.mask(cleaned),
            rotations=rotations,
            updated_at=now,
        )

    def remove(self, provider: str) -> bool:
        """Delete a stored provider secret idempotently; returns True if one existed."""
        data = self.load()
        if provider not in data.credentials:
            return False
        updated = {k: v for k, v in data.credentials.items() if k != provider}
        self._save(CredentialFile(version=data.version, credentials=updated))
        return True
