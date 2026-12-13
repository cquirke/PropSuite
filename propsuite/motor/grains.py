"""Grain geometry.

Every grain is an adapter around the bundled openMotor 0.6.2 grain class of the same type, so all
openMotor grain types are supported (BATES, End Burner, Finocyl, Moon Burner, Star Grain, X Core,
C Grain, D Grain, Rod and Tube, Conical, Custom Grain) with openMotor's exact geometry.
FMM grains use openMotor's fast-marching regression maps (scikit-fmm).  [Eq. 5-8, 10]
"""
from __future__ import annotations

import copy
import types

from ..core.registry import register
from ..vendor.openmotor import motorlib

GRAIN_TYPES = list(motorlib.grains.grainTypes)


def circle_area(d: float) -> float:
    import math
    return math.pi * (d / 2) ** 2


class _Cfg:
    """Minimal config object for grain.simulationSetup (needs mapDim)."""
    def __init__(self, map_dim=750):
        self.map_dim = map_dim

    def getProperty(self, name):
        return {"mapDim": self.map_dim}[name]


class Grain:
    """Adapter: PropSuite grain interface on top of an openMotor grain object (self.om)."""

    def __init__(self, geom_name: str = "BATES", properties: dict | None = None, **kw):
        if geom_name not in motorlib.grains.grainTypes:
            raise ValueError(f"Unknown grain type {geom_name!r}; available: {', '.join(GRAIN_TYPES)}")
        self.type = geom_name
        self.om = motorlib.grains.grainTypes[geom_name]()
        props = dict(properties or {})
        props.update(kw)
        self.om.setProperties(props)
        self.extra_area = 0.0       # fault models: extra burning surface (m^2) ...
        self.extra_at = 0.0         # ... appearing at this regression depth (m)
        self._map_dim = 750
        self._ready = False

    # ---- properties ---------------------------------------------------------------
    @property
    def properties(self) -> dict:
        return self.om.getProperties()

    def _get(self, k):
        return self.om.getProperty(k)

    def _set(self, k, v):
        self.om.setProperties({k: v})
        self._ready = False

    diameter = property(lambda s: s._get("diameter"), lambda s, v: s._set("diameter", v))
    length = property(lambda s: s._get("length"), lambda s, v: s._set("length", v))

    @property
    def inhibited_ends(self):
        return self._get("inhibitedEnds") if "inhibitedEnds" in self.om.props else "Both"

    @inhibited_ends.setter
    def inhibited_ends(self, v):
        if "inhibitedEnds" in self.om.props:
            self._set("inhibitedEnds", v)

    @property
    def core_diameter(self):
        for k in ("coreDiameter", "aftCoreDiameter"):
            if k in self.om.props:
                return self._get(k)
        return None

    @core_diameter.setter
    def core_diameter(self, v):
        if "coreDiameter" in self.om.props:
            self._set("coreDiameter", v)

    # ---- geometry -------------------------------------------------------------------
    def setup(self, map_dim: int | None = None) -> None:
        if map_dim:
            self._map_dim = map_dim
        if not self._ready:
            self.om.simulationSetup(_Cfg(self._map_dim))
            self._ready = True

    @property
    def wall_web(self):
        self.setup()
        return self.om.wallWeb

    def surface_area(self, x):
        self.setup()
        return float(self.om.getSurfaceAreaAtRegression(x))

    def volume(self, x):
        self.setup()
        return float(self.om.getVolumeAtRegression(x))

    def web_left(self, x):
        self.setup()
        return float(self.om.getWebLeft(x))

    def face_area(self, x):
        self.setup()
        return float(self.om.getFaceArea(x)) if hasattr(self.om, "getFaceArea") else 0.0

    def port_area(self, x):
        self.setup()
        p = self.om.getPortArea(x)
        return float(p) if p is not None else 0.0

    def end_positions(self, x):
        return tuple(self.om.getEndPositions(x))

    def regressed_length(self, x):
        z0, z1 = self.end_positions(x)
        return z1 - z0

    def mass_flux(self, mass_in, dt, x, dx, position, density):
        """Mass flux at an axial position (openMotor 0.4 formulation, used by the native solver)  [Eq. 24]"""
        z0, z1 = self.end_positions(x)
        if position < z0:
            return mass_in / circle_area(self.diameter)
        if position <= z1:
            if self.inhibited_ends == "Top":
                top, core_len = 0.0, position
            else:
                top = self.face_area(x + dx) * dx * density
                core_len = position - (z0 + dx)
            core = (self.port_area(x + dx) - self.port_area(x)) * core_len * density
            port = self.port_area(x + dx)
            return (mass_in + (top + core) / dt) / port if port > 0 else 0.0
        vol_slice = self.volume(x) - self.volume(x + dx)
        return (mass_in + vol_slice * density / dt) / circle_area(self.diameter)

    def peak_mass_flux(self, mass_in, dt, x, dx, density):
        return self.mass_flux(mass_in, dt, x, dx, self.end_positions(x)[1], density)

    def face_image(self, map_dim=301):
        return self.om.getFaceImage(map_dim)

    # ---- faults -------------------------------------------------------------------------
    def with_extra_area(self, area, at=0.0):
        """Copy of this grain with extra burning surface (crack, debond) that appears at regression `at` and
        burns until the grain's web is gone. The openMotor grain object itself is patched (bound method), so the
        openMotor engine, the native solver and the transient model all see the same surface."""
        g = copy.deepcopy(self)
        g.extra_area, g.extra_at = area, at
        g.om._ps_extra, g.om._ps_extra_at = area, at
        original = type(g.om).getSurfaceAreaAtRegression

        def patched(om_self, reg):
            a = original(om_self, reg)
            if reg >= om_self._ps_extra_at and om_self.getWebLeft(reg) > 0:
                a += om_self._ps_extra
            return a
        g.om.getSurfaceAreaAtRegression = types.MethodType(patched, g.om)
        g._ready = False
        return g

    def to_dict(self):
        return {"type": self.type, "properties": self.properties}

    def __repr__(self):
        return f"Grain({self.type!r}, {self.properties})"


@register("grain", "BATES", title="BATES (cylindrical core)")
class BatesGrain(Grain):
    def __init__(self, diameter, length, core_diameter, inhibited_ends="Neither"):
        super().__init__("BATES", {"diameter": diameter, "length": length, "coreDiameter": core_diameter,
                                   "inhibitedEnds": inhibited_ends})


for _name in GRAIN_TYPES:
    if _name != "BATES":
        register("grain", _name, title=f"{_name} (openMotor 0.6.2)")(Grain)
