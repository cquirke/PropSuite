"""Assumptions with provenance.

Every model / vehicle / as-built input lives here, never as a hard-coded constant.
Each value records where it came from (shown in tooltips and in the report's source column):

    source      meaning
    "user"      typed, measured or imported from a team file (.ric / .ork / log)
    "ai"        proposed by the AI assistant and accepted by a user
    "default"   placeholder shipped with the plugin - shown grey italic until confirmed

Colour coding black = user / blue = AI applies to NOTES (see NOTE_COLORS), not to input values.

Keys are "<group>.<name>", e.g. "case_thermal.liner_mm", "vehicle.dry_mass_kg".
Values are stored in SI (or the unit given in the spec); display conversion is done by the GUI.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

SOURCE_COLORS = {"user": "#000000", "ai": "#000000", "default": "#8a8f98"}      # input values
NOTE_COLORS = {"light": {"user": "#000000", "ai": "#1a5fd0", "system": "#000000"},
               "dark": {"user": "#e8edf3", "ai": "#7fb2ff", "system": "#e8edf3"}}


@dataclass
class Assumption:
    key: str
    label: str
    value: object
    unit: str = ""
    source: str = "default"
    rationale: str = ""

    def to_dict(self):
        return asdict(self)


class AssumptionStore:
    def __init__(self):
        self.items: dict[str, Assumption] = {}

    def declare(self, group: str, spec) -> None:
        """Register placeholders for a parameter spec [(name, label, default, unit), ...] if missing."""
        for name, label, default, unit in spec:
            key = f"{group}.{name}"
            if key not in self.items:
                self.items[key] = Assumption(key, label, default, unit, "default",
                                             "Plugin placeholder - confirm or replace")

    def get(self, key, fallback=None):
        a = self.items.get(key)
        return fallback if a is None else a.value

    def group(self, group: str) -> dict:
        p = group + "."
        return {k[len(p):]: a.value for k, a in self.items.items() if k.startswith(p)}

    def set(self, key, value, source="user", rationale="", label=None, unit=None):
        a = self.items.get(key)
        if a is None:
            a = Assumption(key, label or key, value, unit or "", source, rationale)
            self.items[key] = a
        a.value, a.source = value, source
        if rationale or source == "user":
            a.rationale = rationale or "Entered by user"
        if label:
            a.label = label
        if unit is not None:
            a.unit = unit

    def in_group(self, group: str) -> list[Assumption]:
        return [a for k, a in self.items.items() if k.startswith(group + ".")]

    def counts(self) -> dict:
        c = {"user": 0, "ai": 0, "default": 0}
        for a in self.items.values():
            c[a.source] = c.get(a.source, 0) + 1
        return c

    def to_list(self):
        return [a.to_dict() for a in self.items.values()]

    @classmethod
    def from_list(cls, items):
        s = cls()
        for d in items:
            s.items[d["key"]] = Assumption(**d)
        return s
