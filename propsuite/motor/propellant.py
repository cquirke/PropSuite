"""Propellant model - port of openMotor motorlib/propellant.py.  [Eq. 1-4]"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..core.units import R_UNIVERSAL


@dataclass
class PropellantTab:
    """Combustion properties valid between min_pressure and max_pressure (Pa)."""
    a: float                  # burn-rate coefficient, m/(s*Pa^n)
    n: float                  # burn-rate exponent
    k: float                  # ratio of specific heats
    t: float                  # combustion temperature, K
    m: float                  # exhaust molar mass, g/mol
    min_pressure: float = 0.0
    max_pressure: float = 7e7


@dataclass
class Propellant:
    name: str
    density: float                                   # kg/m^3
    tabs: list[PropellantTab] = field(default_factory=list)

    def combustion_properties(self, pressure: float) -> PropellantTab:
        """Tab containing `pressure`, otherwise the tab with the nearest bound.  [Eq. 3]"""
        closest = None
        closest_dist = 1e100
        for tab in self.tabs:
            if tab.min_pressure < pressure < tab.max_pressure:
                return tab
            if abs(pressure - tab.min_pressure) < closest_dist:
                closest = tab
                closest_dist = abs(pressure - tab.min_pressure)
            if abs(pressure - tab.max_pressure) < closest_dist:
                closest = tab
                closest_dist = abs(pressure - tab.max_pressure)
        return closest

    def burn_rate(self, pressure: float) -> float:
        """r = a P^n  [Eq. 4]"""
        tab = self.combustion_properties(pressure)
        return tab.a * pressure ** tab.n

    def cstar(self, pressure: float) -> float:
        """Ideal characteristic velocity  [Eq. 2]"""
        tab = self.combustion_properties(pressure)
        k = tab.k
        num = (k * R_UNIVERSAL / tab.m * tab.t) ** 0.5
        den = k * ((2 / (k + 1)) ** ((k + 1) / (k - 1))) ** 0.5
        return num / den

    def in_range(self, pressure: float) -> bool:
        return any(t.min_pressure < pressure < t.max_pressure for t in self.tabs)

    def to_dict(self) -> dict:
        return {"name": self.name, "density": self.density,
                "tabs": [{"a": t.a, "n": t.n, "k": t.k, "t": t.t, "m": t.m, "minPressure": t.min_pressure,
                          "maxPressure": t.max_pressure} for t in self.tabs]}

    @classmethod
    def from_dict(cls, d: dict) -> "Propellant":
        tabs = [PropellantTab(a=t["a"], n=t["n"], k=t["k"], t=t["t"], m=t["m"],
                              min_pressure=t.get("minPressure", 0.0),
                              max_pressure=t.get("maxPressure", 7e7)) for t in d["tabs"]]
        return cls(name=d.get("name", "propellant"), density=d["density"], tabs=tabs)
