"""Plugin registry.

Every feature that future teams may want to extend is registered by *kind*:

    kind            examples
    ----            --------
    "grain"         BATES, (future: finocyl, star ...)
    "importer"      bno055_telemetry, blue_raven, featherweight_gps, generic_csv
    "model"         nozzle_flow, case_thermal, case_structural, chamber_acoustics
    "gui_page"      pages shown in the left navigation bar of the desktop app

Adding a feature = write a function/class and decorate it:

    from propsuite.core import register

    @register("model", "my_new_model", title="My new model")
    def run_my_model(context): ...

Nothing else has to be edited: the GUI and report exporter discover
registered items at start-up.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Entry:
    kind: str
    name: str
    obj: Any
    meta: dict = field(default_factory=dict)


class Registry:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, Entry]] = {}

    def add(self, kind: str, name: str, obj: Any, **meta) -> Any:
        self._items.setdefault(kind, {})[name] = Entry(kind, name, obj, meta)
        return obj

    def get(self, kind: str, name: str) -> Any:
        try:
            return self._items[kind][name].obj
        except KeyError as exc:
            known = ", ".join(self.names(kind)) or "none"
            raise KeyError(f"No {kind} named {name!r} (registered: {known})") from exc

    def entries(self, kind: str) -> list[Entry]:
        items = list(self._items.get(kind, {}).values())
        return sorted(items, key=lambda e: (e.meta.get("order", 100), e.name))

    def names(self, kind: str) -> list[str]:
        return [e.name for e in self.entries(kind)]


registry = Registry()


def register(kind: str, name: str, **meta) -> Callable[[Any], Any]:
    """Decorator that adds a function or class to the global registry."""
    def decorator(obj: Any) -> Any:
        return registry.add(kind, name, obj, **meta)
    return decorator
