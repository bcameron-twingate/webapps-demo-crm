"""Application settings, read from environment variables."""

import re
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Twingate base domain -> GAT `iss` value. A regional shard host (`us1.twingate.com`) maps to
# the issuer of its base domain.
ISSUERS: dict[str, str] = {
    "twingate.com": "twingate",
}

_LABEL_RE = re.compile(r"^[a-z0-9-]+$")


def _base_domain(host: str) -> str | None:
    """Return the ISSUERS key `host` belongs to: the key itself or `<one label>.<key>`."""
    for base in ISSUERS:
        if host == base:
            return base
        shard, dot, rest = host.partition(".")
        if dot and rest == base and _LABEL_RE.match(shard):
            return base
    return None


class Settings(BaseSettings):
    """SwampSales configuration. Startup fails on an invalid value."""

    model_config = SettingsConfigDict(extra="ignore")

    twingate_network: str
    twingate_host: str = "twingate.com"
    gat_expected_resource_id: str | None = None
    bootstrap_admins: str = ""
    app_name: str = "SwampSales"
    app_tagline: str = "Deals with bite"
    database_path: Path = Path("/data/swampsales.db")
    seed_company_count: int = 40
    log_level: str = "info"

    @field_validator("twingate_network")
    @classmethod
    def _check_network(cls, value: str) -> str:
        if not _LABEL_RE.match(value):
            raise ValueError("TWINGATE_NETWORK must match ^[a-z0-9-]+$")
        return value

    @field_validator("twingate_host")
    @classmethod
    def _check_host(cls, value: str) -> str:
        value = value.strip().lower()
        if _base_domain(value) is None:
            raise ValueError(
                f"TWINGATE_HOST must be one of {sorted(ISSUERS)} or <shard>.<one of those>"
            )
        return value

    @field_validator("gat_expected_resource_id")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @property
    def issuer(self) -> str:
        """Expected `iss` claim for the configured host."""
        base = _base_domain(self.twingate_host)
        assert base is not None
        return ISSUERS[base]

    @property
    def jwks_url(self) -> str:
        """JWKS URL, derived from configuration only."""
        return f"https://{self.twingate_network}.{self.twingate_host}/api/v1/jwk/ec"

    @property
    def bootstrap_admin_emails(self) -> frozenset[str]:
        """Lowercased emails from BOOTSTRAP_ADMINS."""
        return frozenset(e.strip().lower() for e in self.bootstrap_admins.split(",") if e.strip())
