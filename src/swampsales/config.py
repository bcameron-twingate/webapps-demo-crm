"""Application settings, read from environment variables."""

import re
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Twingate host -> GAT `iss` value.
ISSUERS: dict[str, str] = {
    "twingate.com": "twingate",
}

_NETWORK_RE = re.compile(r"^[a-z0-9-]+$")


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
        if not _NETWORK_RE.match(value):
            raise ValueError("TWINGATE_NETWORK must match ^[a-z0-9-]+$")
        return value

    @field_validator("twingate_host")
    @classmethod
    def _check_host(cls, value: str) -> str:
        if value not in ISSUERS:
            raise ValueError(f"TWINGATE_HOST must be one of {sorted(ISSUERS)}")
        return value

    @field_validator("gat_expected_resource_id")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @property
    def issuer(self) -> str:
        """Expected `iss` claim for the configured host."""
        return ISSUERS[self.twingate_host]

    @property
    def jwks_url(self) -> str:
        """JWKS URL, derived from configuration only."""
        return f"https://{self.twingate_network}.{self.twingate_host}/api/v1/jwk/ec"

    @property
    def bootstrap_admin_emails(self) -> frozenset[str]:
        """Lowercased emails from BOOTSTRAP_ADMINS."""
        return frozenset(e.strip().lower() for e in self.bootstrap_admins.split(",") if e.strip())
