"""Dynamic adapter registration and registry discovery."""

from __future__ import annotations

import importlib
import pkgutil
from typing import Type
from urllib.parse import urlparse

from app.adapters.base import BaseStoreAdapter
from app.browser.manager import BrowserSessionManager
from app.config import AppYamlConfig, load_yaml_config

_ADAPTER_CLASSES: dict[str, Type[BaseStoreAdapter]] = {}
_DISCOVERED = False


def register_adapter(store_id: str):
    """Class decorator registering a BaseStoreAdapter subclass under store_id."""

    def _decorator(cls: Type[BaseStoreAdapter]) -> Type[BaseStoreAdapter]:
        _ADAPTER_CLASSES[store_id] = cls
        return cls

    return _decorator


def discover_adapters() -> dict[str, Type[BaseStoreAdapter]]:
    """Auto-import all adapter modules in app.adapters so decorators run."""
    global _DISCOVERED
    if not _DISCOVERED:
        import app.adapters as adapters_pkg

        for module_info in pkgutil.iter_modules(adapters_pkg.__path__):
            if module_info.name in ("base", "registry", "__init__"):
                continue
            importlib.import_module(f"app.adapters.{module_info.name}")
        _DISCOVERED = True
    return dict(_ADAPTER_CLASSES)


class AdapterRegistry:
    """Instantiates and holds store adapters configured in config/stores.yaml."""

    def __init__(
        self,
        browser_manager: BrowserSessionManager,
        yaml_config: AppYamlConfig | None = None,
    ) -> None:
        self.browser_manager = browser_manager
        self.config = yaml_config or load_yaml_config()
        self._adapters: dict[str, BaseStoreAdapter] = {}
        self.reload()

    def reload(self) -> None:
        classes = discover_adapters()
        self._adapters.clear()
        for store_id, store_cfg in self.config.stores.items():
            cls = classes.get(store_id)
            if cls is None:
                continue
            self._adapters[store_id] = cls(
                store_id=store_id,
                name=store_cfg.name,
                base_url=store_cfg.base_url,
                shipping_rule=store_cfg.shipping_pt,
                browser_manager=self.browser_manager,
            )

    def get(self, store_id: str) -> BaseStoreAdapter | None:
        return self._adapters.get(store_id)

    def all(self) -> dict[str, BaseStoreAdapter]:
        return dict(self._adapters)

    def detect_store_id_for_url(self, url: str) -> str | None:
        host = (urlparse(url).hostname or "").lower()
        for store_id, adapter in self._adapters.items():
            base_host = (urlparse(adapter.base_url).hostname or "").lower()
            if base_host and (host == base_host or host.endswith("." + base_host.removeprefix("www."))):
                return store_id
            if store_id == "bikeinn" and "tradeinn.com" in host:
                return store_id
            if store_id == "bike24" and "bike24." in host:
                return store_id
            if store_id == "bike_discount" and "bike-discount." in host:
                return store_id
            if store_id == "bike_components" and "bike-components." in host:
                return store_id
        return None
