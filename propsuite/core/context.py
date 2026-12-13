"""Shared session state: everything a project file stores and every page reads."""
from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from typing import Any

from .assumptions import AssumptionStore

# Vehicle inputs are assumptions with provenance (placeholders until entered or imported from OpenRocket)
VEHICLE_SPEC = [
    ("dry_mass_kg", "Rocket dry mass, no motor", 18.0, "kg"),
    ("motor_dry_mass_kg", "Motor hardware (empty) mass", 2.6, "kg"),
    ("diameter_m", "Body diameter", 0.1016, "m"),
    ("cd", "Drag coefficient for prediction", 0.55, ""),
    ("rail_length_m", "Launch rail length", 5.2, "m"),
    ("rail_inclination_deg", "Rail inclination from horizontal", 85.0, "deg"),
    ("launch_altitude_m", "Site elevation MSL", 1000.0, "m"),
    ("length_m", "Rocket length", 3.0, "m"),
    ("nose_length_m", "Nose cone length", 0.55, "m"),
    ("fin_count", "Number of fins", 4, ""),
    ("fin_root_m", "Fin root chord", 0.25, "m"),
    ("fin_tip_m", "Fin tip chord", 0.10, "m"),
    ("fin_span_m", "Fin span", 0.12, "m"),
    ("latitude", "Site latitude", 31.0472, "deg"),
    ("longitude", "Site longitude", -103.5269, "deg"),
]


@dataclass
class RocketParams:
    dry_mass_kg: float = 18.0
    motor_dry_mass_kg: float = 2.6
    diameter_m: float = 0.1016
    cd: float = 0.55
    rail_length_m: float = 5.2
    rail_inclination_deg: float = 85.0
    launch_altitude_m: float = 1000.0
    length_m: float = 3.0
    nose_length_m: float = 0.55
    fin_count: int = 4
    fin_root_m: float = 0.25
    fin_tip_m: float = 0.10
    fin_span_m: float = 0.12
    latitude: float = 31.0472
    longitude: float = -103.5269
    assumed: bool = True
    name: str = "Team rocket"
    cd_mach: Any = None              # optional (mach[], cd[]) table, e.g. from OpenRocket


@dataclass
class FlightRecord:
    """One flight log in the project (the raw file is embedded in the .psproj)."""
    id: str
    name: str
    data: bytes = b""
    importer: str = ""
    kwargs: dict = field(default_factory=dict)
    source_path: str = ""
    label: str = ""
    log: Any = None
    analysis: Any = None
    assessment: Any = None

    def meta(self):
        return {"id": self.id, "name": self.name, "importer": self.importer, "kwargs": self.kwargs,
                "source_path": self.source_path, "label": self.label}


@dataclass
class Session:
    motor: Any = None
    sim: Any = None
    sim_transient: Any = None
    flights: list = field(default_factory=list)          # [FlightRecord]
    active_flight: str | None = None
    ork: Any = None                                      # OpenRocket import (OrkDocument) or None
    ork_bytes: bytes = b""
    ork_name: str = ""
    ork_sim: str = ""                                    # selected OpenRocket simulation name
    assumptions: AssumptionStore = field(default_factory=AssumptionStore)
    model_results: dict = field(default_factory=dict)
    fault_cases: list = field(default_factory=list)
    notes: list = field(default_factory=list)            # [{"page","text","source": user|ai,"time"}]
    path: str | None = None
    dirty: bool = False

    def __post_init__(self):
        self.assumptions.declare("vehicle", VEHICLE_SPEC)

    # ---- flights -----------------------------------------------------------------------
    def flight_record(self, fid=None) -> FlightRecord | None:
        fid = fid or self.active_flight
        return next((f for f in self.flights if f.id == fid), None)

    def add_flight(self, name, data, importer="", kwargs=None, source_path="") -> FlightRecord:
        n = 1
        ids = {f.id for f in self.flights}
        while f"F{n}" in ids:
            n += 1
        rec = FlightRecord(f"F{n}", name, data, importer, kwargs or {}, source_path, label=f"F{n} {name}")
        self.flights.append(rec)
        self.active_flight = rec.id
        return rec

    def remove_flight(self, fid):
        self.flights = [f for f in self.flights if f.id != fid]
        for k in [k for k in self.assumptions.items if f".{fid}." in k]:
            del self.assumptions.items[k]
        self.active_flight = self.flights[-1].id if self.flights else None

    # Convenience accessors for the active flight (used by models, reports, the AI)
    @property
    def flight(self):
        r = self.flight_record()
        return r.log if r else None

    @property
    def analysis(self):
        r = self.flight_record()
        return r.analysis if r else None

    @property
    def assessment(self):
        r = self.flight_record()
        return r.assessment if r else None

    @property
    def flight_file(self):
        r = self.flight_record()
        return {"name": r.name, "bytes": r.data, "importer": r.importer} if r else {}

    # ---- notes ------------------------------------------------------------------------------
    def add_note(self, page, text, source="user"):
        self.notes.append({"page": page, "text": text, "source": source,
                           "time": _dt.datetime.now().strftime("%Y-%m-%d %H:%M")})
        self.dirty = True

    def page_notes(self, page):
        return [n for n in self.notes if n["page"] == page]

    @property
    def rocket(self) -> RocketParams:
        vals = self.assumptions.group("vehicle")
        known = {k: v for k, v in vals.items() if k in RocketParams.__dataclass_fields__}
        rp = RocketParams(**known)
        rp.assumed = any(a.source == "default" for a in self.assumptions.in_group("vehicle")
                         if a.key.split(".")[1] in ("dry_mass_kg", "diameter_m", "motor_dry_mass_kg"))
        if self.ork is not None and self.ork_sim:
            sim = self.ork.simulation(self.ork_sim)
            if sim is not None and sim.cd_mach is not None:
                rp.cd_mach = sim.cd_mach
        return rp


@dataclass
class ModelResult:
    """What every model returns: figures, a summary table and notes (method limitations only;
    numeric assumptions live in the AssumptionStore and are listed automatically)."""
    title: str
    figures: list = field(default_factory=list)
    table: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    data: dict = field(default_factory=dict)
    assumption_group: str = ""
