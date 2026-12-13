"""Units. Solvers and project files are ALWAYS SI; the Imperial preference only changes display."""
from __future__ import annotations

import re

G0 = 9.80665            # m/s^2
R_UNIVERSAL = 8314.0    # J/(kmol K)  (openMotor uses 8314)
PSI = 6894.757          # Pa
INCH = 0.0254           # m
LBF = 4.448222          # N
FT = 0.3048             # m
LB = 0.45359237         # kg


def mpa(pa: float) -> float:
    return pa / 1e6


def burn_rate_coeff_to_si(a: float, n: float, pressure_unit_pa: float) -> float:
    return a / pressure_unit_pa ** n


# SI unit -> (imperial unit, factor, offset): imperial = si * factor + offset
IMPERIAL = {
    "m": ("ft", 1 / FT, 0), "mm": ("in", 1 / 25.4, 0), "kg": ("lb", 1 / LB, 0), "N": ("lbf", 1 / LBF, 0),
    "N s": ("lbf s", 1 / LBF, 0), "Pa": ("psi", 1 / PSI, 0), "MPa": ("psi", 1e6 / PSI, 0), "kPa": ("psi", 1e3 / PSI, 0),
    "m/s": ("ft/s", 1 / FT, 0), "m_s": ("ft/s", 1 / FT, 0), "kg/m^3": ("lb/in^3", 1 / 27679.9, 0),
    "C": ("F", 9 / 5, 32), "K": ("R", 9 / 5, 0), "m^2": ("ft^2", 1 / FT ** 2, 0), "W/m^2K": ("BTU/hr ft^2 F", 0.17611, 0),
    "MW/m^2": ("BTU/s in^2", 0.6116, 0), "g": ("oz", 1 / 28.349523, 0), "W/mK": ("BTU/hr ft F", 0.577789, 0),
    "J/kgK": ("BTU/lb F", 0.000238846, 0), "kg/s": ("lb/s", 1 / LB, 0), "m/(s MPa^n)": ("m/(s MPa^n)", 1, 0),
}


class UnitSystem:
    def __init__(self, system="SI"):
        self.system = system

    @property
    def imperial(self):
        return self.system == "Imperial"

    def to_display(self, value, unit):
        if not self.imperial or unit not in IMPERIAL or not isinstance(value, (int, float)):
            return value, unit
        u, f, o = IMPERIAL[unit]
        return value * f + o, u

    def from_display(self, value, unit):
        if not self.imperial or unit not in IMPERIAL:
            return value
        _, f, o = IMPERIAL[unit]
        return (value - o) / f

    def label(self, unit):
        return IMPERIAL[unit][0] if self.imperial and unit in IMPERIAL else unit

    _pat = re.compile(r"\(([^()]+)\)\s*$")

    def convert_labelled(self, label: str, value):
        """Convert a table entry whose label ends with '(unit)' or '_unit'. Returns (label, value)."""
        if not self.imperial or not isinstance(value, (int, float)):
            return label, value
        m = self._pat.search(label)
        if m and m.group(1) in IMPERIAL:
            v, u = self.to_display(value, m.group(1))
            return label[: m.start()] + f"({u})", v
        for suffix, unit in (("_m_s", "m/s"), ("_kg", "kg"), ("_N", "N"), ("_Ns", "N s"), ("_MPa", "MPa"), ("_m", "m")):
            if label.endswith(suffix):
                v, u = self.to_display(value, unit)
                return label[: -len(suffix)] + f" ({u})", v
        return label, value


units = UnitSystem()
