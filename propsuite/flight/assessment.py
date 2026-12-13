"""Propulsion assessment: how close did the flown motor come to the prediction?

Prediction ("as-flown"): the nominal motor (.ric / design) is corrected with as-built data
    * measured grain dimensions and masses  -> geometry + actual propellant density (voids)
    * propellant temperature                -> a' = a exp(sigma_p (T_p - T_ref))
    * station pressure                      -> nozzle back-pressure at ignition
then flown in a coupled 1-DOF trajectory with altitude-corrected thrust
F(h) = F + (p_site - p(h)) A_e and a humid, site-anchored atmosphere. Drag can be taken
from the flight's own coast phase (Cd*A/m), which isolates the motor from aero errors.

Measured ("from flight"):
    burn time        accelerometer sign change (resolution 1 / sample rate)
    total impulse    I = sum(m dv) + sum((D + m g cos(theta)) dt) from liftoff to burnout, using the
                     Kalman velocity, so it works even when the accelerometer is saturated
    average thrust   I / t_b ;  delivered Isp = I / (m_prop g0) with measured grain masses
    burnout velocity, apogee, time to apogee

Scorecard: deviation (%) of each metric vs. its tolerance (team criteria) -> PASS / FAIL.
All inputs are assumptions with provenance (group "asbuilt" and "criteria").
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

from ..core.atmosphere import site_atmosphere
from ..core.units import G0
from ..vehicle.trajectory import simulate_1dof

ASBUILT_SPEC = [
    ("propellant_temp_C", "Propellant temperature at ignition", 21.0, "C"),
    ("reference_temp_C", "Reference temperature of burn-rate data", 21.0, "C"),
    ("sigma_p", "Burn-rate temperature sensitivity sigma_p", 0.002, "1/K"),
    ("air_temp_C", "Air temperature at pad", 21.0, "C"),
    ("humidity_pct", "Relative humidity at pad", 50.0, "%"),
    ("site_pressure_Pa", "Station pressure at pad", 89875.0, "Pa"),
    ("liftoff_mass_kg", "Measured liftoff mass (0 = sum of components)", 0.0, "kg"),
    ("drag_source", "Drag for prediction: measured / vehicle", "measured", ""),
]

CRITERIA_SPEC = [
    ("total_impulse_pct", "Total impulse tolerance", 10.0, "%"),
    ("burn_time_pct", "Burn time tolerance", 10.0, "%"),
    ("average_thrust_pct", "Average thrust tolerance", 10.0, "%"),
    ("burnout_velocity_pct", "Burnout velocity tolerance", 7.0, "%"),
    ("apogee_pct", "Apogee tolerance", 7.0, "%"),
    ("time_to_apogee_pct", "Time to apogee tolerance", 7.0, "%"),
]

GRAIN_FIELDS = [("mass_g", "mass", "g"), ("od_mm", "OD", "mm"), ("core_mm", "core", "mm"), ("length_mm", "length", "mm")]


def ab_group(fid):
    return f"asbuilt.{fid}" if fid else "asbuilt"


def declare_grain_assumptions(store, motor, fid=None):
    """Placeholder as-built grain data = nominal design values (grey until measured)."""
    rho = motor.propellant.density
    for i, g in enumerate(motor.grains, start=1):
        g.setup()
        core = g.core_diameter
        nominal = {"mass_g": g.volume(0) * rho * 1000, "od_mm": g.diameter * 1000,
                   "core_mm": core * 1000 if core is not None else None, "length_mm": g.length * 1000}
        for f, lab, unit in GRAIN_FIELDS:
            key = f"{ab_group(fid)}.grain{i}.{f}"
            if key not in store.items and nominal[f] is not None:
                store.set(key, round(nominal[f], 3), "default", "Nominal design value - replace with measurement",
                          label=f"Grain {i} {lab}", unit=unit)


@dataclass
class Metric:
    name: str
    unit: str
    predicted: float
    measured: float
    tolerance_pct: float
    note: str = ""

    @property
    def deviation_pct(self):
        if not np.isfinite(self.measured) or self.predicted == 0:
            return float("nan")
        return 100 * (self.measured - self.predicted) / self.predicted

    @property
    def status(self):
        d = self.deviation_pct
        if not np.isfinite(d):
            return "N/A"
        return "PASS" if abs(d) <= self.tolerance_pct else "FAIL"


@dataclass
class Assessment:
    metrics: list
    nominal: object                 # SimResult nominal
    as_built: object                # SimResult as-built prediction
    trajectory: object              # Trajectory (as-flown prediction)
    flight_thrust: dict             # t, F (from velocity), saturated mask
    as_built_info: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    @property
    def verdict(self):
        st = [m.status for m in self.metrics if m.status != "N/A"]
        if not st:
            return "INCOMPLETE"
        return "PASS" if all(s == "PASS" for s in st) else "FAIL"

    def table(self):
        return [{"metric": m.name, "unit": m.unit, "predicted": m.predicted, "measured": m.measured,
                 "deviation_pct": m.deviation_pct, "tolerance_pct": m.tolerance_pct, "status": m.status, "note": m.note}
                for m in self.metrics]


def build_as_built_motor(session, fid=None):
    store = session.assumptions
    grp = ab_group(fid)
    ab = store.group(grp)
    motor = copy.deepcopy(session.motor)
    declare_grain_assumptions(store, session.motor, fid)
    info = {"grains": []}
    total_mass = 0.0
    total_vol = 0.0
    for i, g in enumerate(motor.grains, start=1):
        g.diameter = store.get(f"{grp}.grain{i}.od_mm") / 1000
        core = store.get(f"{grp}.grain{i}.core_mm")
        if core is not None:
            g.core_diameter = core / 1000
        g.length = store.get(f"{grp}.grain{i}.length_mm") / 1000
        g.setup()
        m = store.get(f"{grp}.grain{i}.mass_g") / 1000
        v = g.volume(0)
        total_mass += m
        total_vol += v
        info["grains"].append({"grain": i, "mass_kg": m, "volume_m3": v, "density": m / v})
    rho_nom = session.motor.propellant.density
    rho_meas = total_mass / total_vol
    motor.propellant.density = rho_meas
    dT = ab["propellant_temp_C"] - ab["reference_temp_C"]
    factor = math.exp(ab["sigma_p"] * dT)
    for tab in motor.propellant.tabs:
        tab.a *= factor
    motor.config.amb_pressure = ab["site_pressure_Pa"]
    motor.name = session.motor.name + " (as-built)"
    info.update({"density_nominal": rho_nom, "density_measured": rho_meas,
                 "density_ratio": rho_meas / rho_nom, "burn_rate_factor": factor,
                 "propellant_mass_kg": total_mass, "dT_K": dT})
    return motor, info


def flight_impulse(session, prop_mass, mass0, cda_over_m, fid=None):
    """Impulse from liftoff to burnout using Kalman velocity (robust to accelerometer saturation)."""
    rec = session.flight_record(fid)
    an = rec.analysis if rec else None
    if an is None:
        return None
    ab = session.assumptions.group(ab_group(rec.id if rec else None))
    t_lo = an.events.get("liftoff (climb start)", an.t[0])
    t_bo = an.events.get("burnout (accel < 0)")
    if t_bo is None:
        return None
    m = (an.t >= t_lo) & (an.t <= t_bo)
    t = an.t[m]
    tilt = np.radians(np.clip(an.tilt_deg[m] if an.tilt_deg is not None else np.zeros(m.sum()), 0, 60))
    v_path = np.maximum(an.v[m], 0) / np.cos(tilt)
    mass = mass0 - prop_mass * np.clip((t - t_lo) / (t_bo - t_lo), 0, 1)
    _, _, rho, _ = site_atmosphere(an.h[m], ab["site_pressure_Pa"], ab["air_temp_C"], ab["humidity_pct"])
    drag = 0.5 * rho * v_path ** 2 * cda_over_m * (mass0 - prop_mass)
    dt = np.diff(t)
    mid = lambda x: 0.5 * (x[1:] + x[:-1])  # noqa: E731
    momentum = np.sum(mid(mass) * np.diff(v_path))
    losses = np.sum((mid(drag) + mid(mass) * G0 * np.cos(mid(tilt))) * dt)
    impulse = momentum + losses + mass0 * 0.0
    force = np.gradient(v_path, t) * mass + drag + mass * G0 * np.cos(tilt)
    return {"impulse": impulse, "momentum": momentum, "losses": losses, "t": t - t_lo, "force": force,
            "burn_time": t_bo - t_lo, "v_burnout": float(v_path[-1]), "saturated": an.saturated[m]}


def assess(session, prediction=None, flight_id=None, source="design") -> Assessment:
    """Flight-vs-prediction comparison for one flight.

    source = "design"     as-built-corrected simulation of the motor design (.ric)
             "eng"        certified thrust curve given in `prediction` (SimResult)
             "openrocket" the selected OpenRocket simulation (thrust curve + its trajectory predictions)
    """
    store = session.assumptions
    rec = session.flight_record(flight_id)
    fid = rec.id if rec else None
    grp = ab_group(fid)
    store.declare(grp, ASBUILT_SPEC)
    store.declare("criteria", CRITERIA_SPEC)
    ab, crit = store.group(grp), store.group("criteria")
    rocket = session.rocket
    notes = []
    nominal = session.sim if session.sim is not None else session.motor.simulate()
    motor_ab, info = build_as_built_motor(session, fid)
    or_pred = None
    if source == "openrocket" and session.ork is not None:
        sim_or = session.ork.simulation(session.ork_sim) or session.ork.default_simulation()
        if sim_or is None or sim_or.motor is None:
            raise RuntimeError("The selected OpenRocket simulation has no motor configuration.")
        sim_ab = sim_or.motor.sim_result()
        or_pred = sim_or.predicted()
        notes.append(f"Prediction source: OpenRocket simulation '{sim_or.name}' ({sim_ab.label}); "
                     "as-built and temperature corrections are not applied to a fixed curve.")
    elif source == "eng" and prediction is not None:
        sim_ab = prediction
        notes.append(f"Prediction source: {prediction.label}; as-built geometry/temperature corrections not applied to a fixed curve.")
    else:
        sim_ab = motor_ab.simulate()
    prop_mass = info["propellant_mass_kg"]
    mass0 = ab["liftoff_mass_kg"] or (rocket.dry_mass_kg + rocket.motor_dry_mass_kg + prop_mass)

    an = rec.analysis if rec else None
    cda_m = an.numbers.get("ballistic_CdA_over_m_m2_kg_median") if an is not None else None
    use_measured = ab["drag_source"].strip().lower().startswith("meas") and cda_m
    traj = simulate_1dof(sim_ab, rocket, mass0=mass0, cda_over_m=cda_m if use_measured else None,
                         exit_area=motor_ab.nozzle.exit_area(), p_ref=ab["site_pressure_Pa"],
                         site=(ab["site_pressure_Pa"], ab["air_temp_C"], ab["humidity_pct"]))
    traj.label = "as-flown prediction"
    if not use_measured and or_pred is None:
        notes.append("Drag from vehicle C_D (not flight-measured): apogee comparison mixes aero and motor errors.")

    i_bo_pred = int(np.argmin(np.abs(traj.t - sim_ab.burn_time)))
    pred = {"impulse": sim_ab.impulse, "burn_time": sim_ab.burn_time, "avg_thrust": sim_ab.impulse / sim_ab.burn_time,
            "v_bo": float(traj.v[i_bo_pred]), "apogee": traj.apogee, "t_apo": float(traj.t[int(np.argmax(traj.h))])}
    if or_pred:
        pred.update({k: v for k, v in or_pred.items() if v is not None and k in pred})
    meas = {k: float("nan") for k in pred}
    fl = None
    if an is not None:
        fl = flight_impulse(session, prop_mass, mass0, cda_m or rocket.cd * math.pi * rocket.diameter_m ** 2 / 4
                            / max(mass0 - prop_mass, 1e-6), fid)
        meas["apogee"] = an.numbers["apogee_m"]
        meas["t_apo"] = an.numbers["time_to_apogee_s"]
        if fl is not None:
            meas.update({"impulse": fl["impulse"], "burn_time": fl["burn_time"],
                         "avg_thrust": fl["impulse"] / fl["burn_time"], "v_bo": fl["v_burnout"]})
        if an.saturated.any():
            notes.append("Accelerometer saturated during boost: impulse and thrust come from the Kalman velocity "
                         "(baro + unsaturated IMU), not from integrating acceleration.")
        rate = an.numbers.get("sample_rate_hz", 0)
        if rate:
            notes.append(f"Burn-time resolution is +/- {1 / rate:.2f} s at {rate:.0f} Hz logging.")
    metrics = [
        Metric("Total impulse", "N s", pred["impulse"], meas["impulse"], crit["total_impulse_pct"]),
        Metric("Burn time", "s", pred["burn_time"], meas["burn_time"], crit["burn_time_pct"]),
        Metric("Average thrust", "N", pred["avg_thrust"], meas["avg_thrust"], crit["average_thrust_pct"]),
        Metric("Burnout velocity", "m/s", pred["v_bo"], meas["v_bo"], crit["burnout_velocity_pct"]),
        Metric("Apogee", "m", pred["apogee"], meas["apogee"], crit["apogee_pct"]),
        Metric("Time to apogee", "s", pred["t_apo"], meas["t_apo"], crit["time_to_apogee_pct"]),
    ]
    if fl is not None:
        metrics.append(Metric("Delivered Isp", "s", sim_ab.impulse / (prop_mass * G0), fl["impulse"] / (prop_mass * G0),
                              crit["total_impulse_pct"], "uses measured grain masses"))
    defaults = [a.label for a in store.items.values()
                if a.source == "default" and (a.key.startswith(grp + ".") or a.key.startswith("vehicle.")
                                             and a.key.split(".")[1] in ("dry_mass_kg", "motor_dry_mass_kg", "diameter_m"))]
    if defaults:
        notes.append(f"{len(defaults)} as-built/vehicle inputs are still placeholders (grey) - the verdict is provisional.")
    a = Assessment(metrics, nominal, sim_ab, traj, fl or {}, info, notes)
    a.flight_id, a.source = fid, source
    a.or_series = None
    if source == "openrocket" and session.ork is not None:
        so = session.ork.simulation(session.ork_sim) or session.ork.default_simulation()
        if so is not None and so.has_data:
            a.or_series = (so.col("Time"), so.col("Altitude"), so.col("Vertical velocity"))
    if rec is not None:
        rec.assessment = a
    return a
