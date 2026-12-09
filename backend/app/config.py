"""Application settings and YAML store registry configuration."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "stores.yaml"
DEFAULT_DB_PATH = REPO_ROOT / "data" / "app.db"
DEFAULT_PROFILES_DIR = REPO_ROOT / "data" / "profiles"


class ShippingRuleConfig(BaseModel):
    """Configurable Portugal shipping rules for a store."""

    model: Literal["flat_rate", "tiered_threshold", "weight_range"] = "flat_rate"
    base_rate_eur: float = Field(default=9.99, ge=0.0)
    max_rate_eur: float | None = Field(default=None, ge=0.0)
    threshold_eur: float | None = Field(default=None, ge=0.0)
    above_threshold_rate_eur: float | None = Field(default=None, ge=0.0)
    bulky_surcharge_eur: float = Field(default=0.0, ge=0.0)
    notes: str = ""


class BrowserConfig(BaseModel):
    """Per-store Playwright browser engine and binary configuration."""

    engine: Literal["chromium", "firefox", "webkit"] = "chromium"
    channel: str | None = None
    executable_path: str | None = None
    headless: bool = True

    @field_validator("channel", "executable_path", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class StoreConfig(BaseModel):
    """Store entry defined in config/stores.yaml."""

    name: str
    base_url: str
    enabled: bool = True
    shipping_pt: ShippingRuleConfig = Field(default_factory=ShippingRuleConfig)
    browser: BrowserConfig = Field(default_factory=BrowserConfig)


class GlobalSettingsConfig(BaseModel):
    """Global settings in config/stores.yaml."""

    search_cache_ttl_minutes: int = Field(default=60, ge=1)
    price_refresh_ttl_minutes: int = Field(default=30, ge=1)
    default_search_limit: int = Field(default=5, ge=1, le=20)
    country: str = "PT"
    vat_rate: float = 0.23


class AppYamlConfig(BaseModel):
    """Root structure of config/stores.yaml."""

    settings: GlobalSettingsConfig = Field(default_factory=GlobalSettingsConfig)
    stores: dict[str, StoreConfig] = Field(default_factory=dict)


def get_config_path() -> Path:
    return Path(os.environ.get("BIKE_AGG_CONFIG_PATH", str(DEFAULT_CONFIG_PATH)))


def get_db_path() -> Path:
    return Path(os.environ.get("BIKE_AGG_DB_PATH", str(DEFAULT_DB_PATH)))


def get_profiles_dir() -> Path:
    return Path(os.environ.get("BIKE_AGG_PROFILES_DIR", str(DEFAULT_PROFILES_DIR)))


@lru_cache(maxsize=4)
def load_yaml_config(config_path: str | None = None) -> AppYamlConfig:
    path = Path(config_path) if config_path else get_config_path()
    if not path.exists():
        return AppYamlConfig()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AppYamlConfig.model_validate(raw)
