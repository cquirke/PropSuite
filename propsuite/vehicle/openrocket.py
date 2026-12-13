"""OpenRocket (.ork) import.

Reads the rocket design (nose, body tubes, transitions, fins, materials), every motor configuration
(designation and thrust curve) and every stored simulation (launch conditions, flight summary and the
recorded time series: mass, motor mass, thrust, drag coefficient vs Mach, altitude, velocity).

What PropSuite takes from it:
  vehicle inputs     dry mass = Mass(t0) - Motor mass(t0); motor hardware = Motor mass at end of burn;
                     diameter, length, nose, main fin set, rail length/angle, site altitude/lat/lon
  drag               Cd(Mach) table from the simulation's coast phase (used by the 1-DOF model)
  prediction source  OpenRocket thrust curve + predicted apogee / burnout velocity / time to apogee
"""
from __future__ import annotations

import gzip
import io
import os
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import numpy as np


def _num(text, default=None):
    if text is None:
        return default
    parts = str(text).replace("auto", "").split()
    try:
        return float(parts[-1]) if parts else default
    except ValueError:
        return default


@dataclass
class OrkMotor:
    configid: str
    designation: str
    manufacturer: str
    diameter: float
    length: float
    t: np.ndarray
    thrust: np.ndarray
    mass: np.ndarray

    def sim_result(self):
        from ..motor.motor import SimResult
        t = np.concatenate([[0.0], self.t]) if self.t[0] > 0 else self.t
        f = np.concatenate([[0.0], self.thrust]) if self.t[0] > 0 else self.thrust
        m = self.mass if len(self.mass) == len(t) else np.interp(t, self.t, self.mass)
        prop = float(m[0] - m[-1]) if len(m) else 0.0
        z = np.zeros(len(t))
        res = SimResult(t, z, z, f, z, z, np.tile([[prop]], (len(t), 1)), z[:, None], z[:, None], z[:, None],
                        z[:, None], [], label=f"OpenRocket curve {self.manufacturer} {self.designation}".strip())
        res.meta = {"designation": self.designation, "manufacturer": self.manufacturer}
        return res


@dataclass
class OrkSim:
    name: str
    configid: str
    conditions: dict
    summary: dict
    data: dict = field(default_factory=dict)          # column -> np.ndarray
    motor: OrkMotor | None = None

    def col(self, *names):
        for n in names:
            if n in self.data:
                return self.data[n]
        return None

    @property
    def has_data(self):
        return self.col("Time") is not None and len(self.col("Time")) > 3

    @property
    def burnout_time(self):
        t, thrust = self.col("Time"), self.col("Thrust")
        if t is None or thrust is None:
            return None
        on = np.where(thrust > 0.01 * np.nanmax(thrust))[0]
        return float(t[on[-1]]) if len(on) else None

    @property
    def cd_mach(self):
        """(mach, cd) from the coast phase, binned by Mach (median per bin)."""
        t, cd, mach = self.col("Time"), self.col("Drag coefficient"), self.col("Mach number")
        alt = self.col("Altitude")
        if t is None or cd is None or mach is None:
            return None
        bo = self.burnout_time or 0.0
        apo = float(t[int(np.nanargmax(alt))]) if alt is not None else t[-1]
        m = (t > bo + 0.2) & (t < apo - 0.5) & np.isfinite(cd) & np.isfinite(mach) & (mach > 0.05)
        if m.sum() < 5:
            return None
        bins = np.linspace(mach[m].min(), mach[m].max(), 12)
        idx = np.digitize(mach[m], bins)
        mm, cc = [], []
        for b in np.unique(idx):
            sel = idx == b
            if sel.sum() >= 2:
                mm.append(float(np.median(mach[m][sel])))
                cc.append(float(np.median(cd[m][sel])))
        order = np.argsort(mm)
        return (np.array(mm)[order], np.array(cc)[order]) if len(mm) >= 2 else None

    def vehicle_values(self):
        mass, mmass = self.col("Mass"), self.col("Motor mass")
        out = {}
        if mass is not None and mmass is not None:
            out["dry_mass_kg"] = float(mass[0] - mmass[0])
            bo = self.burnout_time
            t = self.col("Time")
            out["motor_dry_mass_kg"] = float(np.interp(bo, t, mmass)) if bo else float(mmass[-1])
        c = self.conditions
        if "launchrodlength" in c:
            out["rail_length_m"] = c["launchrodlength"]
        if "launchrodangle" in c:
            out["rail_inclination_deg"] = 90.0 - c["launchrodangle"]
        for k_src, k_dst in (("launchaltitude", "launch_altitude_m"), ("launchlatitude", "latitude"),
                             ("launchlongitude", "longitude")):
            if k_src in c:
                out[k_dst] = c[k_src]
        cdm = self.cd_mach
        if cdm is not None:
            sub = cdm[1][cdm[0] < 0.8]
            out["cd"] = float(np.median(sub if len(sub) else cdm[1]))
        return out

    def predicted(self):
        """OpenRocket predictions used by the assessment."""
        s = self.summary
        out = {"apogee": s.get("maxaltitude"), "t_apo": s.get("timetoapogee"), "max_velocity": s.get("maxvelocity")}
        t, v = self.col("Time"), self.col("Total velocity", "Vertical velocity")
        bo = self.burnout_time
        if t is not None and v is not None and bo:
            out["v_bo"] = float(np.interp(bo, t, v))
        return out


@dataclass
class OrkDocument:
    name: str
    filename: str
    geometry: dict
    motors: dict
    simulations: list

    def simulation(self, name) -> OrkSim | None:
        return next((s for s in self.simulations if s.name == name), None)

    def default_simulation(self):
        with_data = [s for s in self.simulations if s.has_data]
        return (with_data or self.simulations or [None])[0]


def _xml_text(data: bytes) -> str:
    if data[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(data))
        name = next((n for n in z.namelist() if n.endswith(".ork")), z.namelist()[0])
        return z.read(name).decode("utf8")
    if data[:2] == b"\x1f\x8b":
        return gzip.decompress(data).decode("utf8")
    return data.decode("utf8")


def load_ork_bytes(data: bytes, filename="rocket.ork") -> OrkDocument:
    root = ET.fromstring(_xml_text(data))
    rocket = root.find("rocket")
    geom = {"length_m": 0.0, "diameter_m": 0.0, "nose_length_m": None, "fins": None, "components": []}
    best_fin = None
    for stage in rocket.iter("stage"):
        subs = stage.find("subcomponents")
        if subs is None:
            continue
        for comp in subs:
            tag, name = comp.tag, comp.findtext("name") or comp.tag
            length = _num(comp.findtext("length"), 0.0)
            if tag in ("nosecone", "bodytube", "transition"):
                geom["length_m"] += length
                geom["components"].append((tag, name, length))
                r = _num(comp.findtext("radius")) or _num(comp.findtext("aftradius")) or _num(comp.findtext("outerradius"))
                if r:
                    geom["diameter_m"] = max(geom["diameter_m"], 2 * r)
                if tag == "nosecone" and geom["nose_length_m"] is None:
                    geom["nose_length_m"] = length
            for fin in comp.iter("trapezoidfinset"):
                n = int(_num(fin.findtext("fincount"), 0))
                root_c, tip_c, span = (_num(fin.findtext(k), 0.0) for k in ("rootchord", "tipchord", "height"))
                area = n * 0.5 * (root_c + tip_c) * span
                if best_fin is None or area > best_fin["area"]:
                    best_fin = {"count": n, "root": root_c, "tip": tip_c, "span": span, "area": area,
                                "thickness": _num(fin.findtext("thickness"), 0.0), "name": fin.findtext("name")}
    geom["fins"] = best_fin
    motors = {}
    for mot in rocket.iter("motor"):
        cid = mot.get("configid", "")
        pts = [p.text.split(",") for p in mot.findall("thrustcurvepoint") if p.text]
        arr = np.array([[float(x) for x in p] for p in pts]) if pts else np.zeros((0, 4))
        motors[cid] = OrkMotor(cid, mot.findtext("designation") or "", mot.findtext("manufacturer") or "",
                               _num(mot.findtext("diameter"), 0.0), _num(mot.findtext("length"), 0.0),
                               arr[:, 0] if len(arr) else np.zeros(0), arr[:, 1] if len(arr) else np.zeros(0),
                               arr[:, 3] if arr.shape[1] > 3 else np.zeros(0))
    sims = []
    for s in root.iter("simulation"):
        cond = s.find("conditions")
        c = {}
        if cond is not None:
            for el in cond:
                v = _num(el.text)
                if v is not None:
                    c[el.tag] = v
            cid = cond.findtext("configid") or ""
        else:
            cid = ""
        fd = s.find("flightdata")
        summ = {k: _num(v) for k, v in (fd.attrib.items() if fd is not None else [])}
        data = {}
        br = s.find(".//databranch")
        if br is not None:
            cols = br.get("types", "").split(",")
            rows = [p.text.split(",") for p in br.findall("datapoint") if p.text]
            if rows:
                arr = np.array([[float(x) if x not in ("", "NaN") else np.nan for x in r] for r in rows])
                data = {c_: arr[:, i] for i, c_ in enumerate(cols) if i < arr.shape[1]}
        sims.append(OrkSim(s.findtext("name") or "simulation", cid, c, summ, data, motors.get(cid)))
    return OrkDocument(rocket.findtext("name") or os.path.splitext(filename)[0], filename, geom, motors, sims)


def load_ork(path: str) -> OrkDocument:
    with open(path, "rb") as f:
        return load_ork_bytes(f.read(), os.path.basename(path))


def apply_to_vehicle(doc: OrkDocument, sim: OrkSim | None, store):
    """Write geometry + simulation-derived vehicle values into the assumption store (source = user, from file)."""
    why = f"from {doc.filename}" + (f", simulation '{sim.name}'" if sim else "")
    g = doc.geometry
    vals = {"diameter_m": g["diameter_m"], "length_m": g["length_m"]}
    if g["nose_length_m"]:
        vals["nose_length_m"] = g["nose_length_m"]
    if g["fins"]:
        vals.update({"fin_count": g["fins"]["count"], "fin_root_m": g["fins"]["root"], "fin_tip_m": g["fins"]["tip"],
                     "fin_span_m": g["fins"]["span"]})
    if sim is not None:
        vals.update(sim.vehicle_values())
    for k, v in vals.items():
        if v is not None:
            store.set(f"vehicle.{k}", round(float(v), 6) if k != "fin_count" else int(v), "user", why)
    return vals
