"""Post-flight analysis: Kalman filter, events, saturation check, drag and thrust reconstruction."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.spatial.transform import Rotation

from ..core.atmosphere import isa
from ..core.context import RocketParams
from ..core.units import G0
from .log import FlightLog


@dataclass
class FlightAnalysis:
    t: np.ndarray
    h: np.ndarray                 # Kalman-smoothed altitude, m
    v: np.ndarray                 # vertical velocity, m/s
    a_vert: np.ndarray | None     # vertical kinematic acceleration from IMU, m/s^2
    a_axial: np.ndarray | None    # axial kinematic acceleration (body z), m/s^2
    tilt_deg: np.ndarray | None
    saturated: np.ndarray         # bool mask
    events: dict = field(default_factory=dict)      # name -> time (s)
    numbers: dict = field(default_factory=dict)     # key results
    descent: list = field(default_factory=list)     # (t0, t1, rate m/s, label)
    drag: dict = field(default_factory=dict)        # arrays: t, mach, cd, cda_m
    thrust: dict = field(default_factory=dict)      # arrays: t, force, saturated
    warnings: list = field(default_factory=list)


def kalman_altitude(t, z, a_in=None, sigma_z=2.0, sigma_a=3.0, sigma_a_noimu=30.0):
    """Constant-acceleration-input Kalman filter + RTS smoother for altitude / vertical velocity.

    State x = [h, v]; input a (IMU vertical acceleration, if available); measurement z = baro altitude.
    """
    n = len(t)
    x = np.zeros((n, 2))
    P = np.zeros((n, 2, 2))
    xp = np.zeros((n, 2))
    Pp = np.zeros((n, 2, 2))
    F_all = []
    x[0] = [z[0], 0.0]
    P[0] = np.diag([sigma_z ** 2, 25.0])
    H = np.array([[1.0, 0.0]])
    R = np.array([[sigma_z ** 2]])
    for k in range(1, n):
        dt = t[k] - t[k - 1]
        F = np.array([[1, dt], [0, 1]])
        B = np.array([0.5 * dt ** 2, dt])
        has_a = a_in is not None and np.isfinite(a_in[k - 1])
        u = a_in[k - 1] if has_a else 0.0
        q = (sigma_a if has_a else sigma_a_noimu) ** 2
        Q = q * np.array([[dt ** 4 / 4, dt ** 3 / 2], [dt ** 3 / 2, dt ** 2]])
        xp[k] = F @ x[k - 1] + B * u
        Pp[k] = F @ P[k - 1] @ F.T + Q
        F_all.append(F)
        y = z[k] - (H @ xp[k])[0]
        S = H @ Pp[k] @ H.T + R
        K = Pp[k] @ H.T / S[0, 0]
        x[k] = xp[k] + K[:, 0] * y
        P[k] = (np.eye(2) - K @ H) @ Pp[k]
    xs = x.copy()
    for k in range(n - 2, -1, -1):          # Rauch-Tung-Striebel smoother
        C = P[k] @ F_all[k].T @ np.linalg.inv(Pp[k + 1])
        xs[k] = x[k] + C @ (xs[k + 1] - xp[k + 1])
    return xs[:, 0], xs[:, 1]


def _haversine(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lon2 - lon1)
    h = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(h))


def analyze(log: FlightLog, rocket: RocketParams | None = None, motor_sim=None) -> FlightAnalysis:
    rocket = rocket or RocketParams()
    t, z = log.t, log.altitude
    warnings = list(log.notes)

    # ---- orientation and accelerations ------------------------------------
    a_vert = a_axial = tilt = None
    sat = np.zeros_like(t, dtype=bool)
    if log.accel_body is not None:
        acc = log.accel_body.copy()
        if log.accel_range:
            limit = log.accel_range - (G0 if log.accel_is_linear else 0.0)
            sat = np.any(np.abs(acc) > 0.97 * limit, axis=1)
            # plateau test: saturated values sit within a few % of the limit
        if log.quat is not None:
            rot = Rotation.from_quat(log.quat)
            world = rot.apply(acc)
            body_z = rot.apply(np.array([0.0, 0.0, 1.0]))
            tilt = np.degrees(np.arccos(np.clip(body_z[:, 2], -1, 1)))
            a_vert = world[:, 2] if log.accel_is_linear else world[:, 2] - G0
        a_axial = acc[:, 2] if log.accel_is_linear else acc[:, 2] - G0 * np.cos(np.radians(tilt if tilt is not None else 0))
    a_kf = None if a_vert is None else np.where(sat, np.nan, a_vert)
    h, v = kalman_altitude(t, z, a_kf)

    # ---- events --------------------------------------------------------------
    ev = {"log start": float(t[0])}
    i_apo = int(np.argmax(h))
    # liftoff: start of a sustained climb (> 12 m/s over 3 consecutive raw intervals)
    v_raw = np.diff(z) / np.diff(t)
    i_lo = 0
    for k in range(len(v_raw) - 3):
        if np.all(v_raw[k:k + 3] > 12.0):
            i_lo = k
            break
    t_lo = float(t[i_lo])
    ev["liftoff (climb start)"] = t_lo
    ev["apogee"] = float(t[i_apo])
    if sat.any():
        n_boost = int(np.sum(sat[: i_apo]))
        n_other = int(np.sum(sat[i_apo:]))
        msg = f"Accelerometer (range {log.accel_range / G0:.0f} g) saturated on {n_boost} ascent samples"
        if n_boost:
            msg += " - boost-phase thrust is clipped and can only be bounded from below"
        if n_other:
            msg += f"; {n_other} more after apogee (deployment shocks)"
        warnings.append(msg + ".")
    if a_axial is not None:
        boost = np.where(a_axial[: i_apo] > 0)[0]
        if len(boost):
            i_bo = boost[-1] + 1
            # first sign change after the first boost sample
            for k in range(boost[0], i_apo):
                if a_axial[k] < 0:
                    i_bo = k
                    break
            ev["burnout (accel < 0)"] = float(t[i_bo])
    if log.state is not None:
        st = log.state
        for k in np.where(np.diff(st) != 0)[0]:
            ev[f"logger state {int(st[k])}->{int(st[k + 1])}"] = float(t[k + 1])
    ev["log end"] = float(t[-1])

    # ---- descent segments ----------------------------------------------------------
    descent = []
    after = np.arange(i_apo, len(t))
    if log.state is not None:
        bounds = [i_apo] + [k + 1 for k in np.where(np.diff(log.state) != 0)[0] if k + 1 > i_apo] + [len(t) - 1]
    else:
        bounds = [i_apo, len(t) - 1]
    for a_, b_ in zip(bounds[:-1], bounds[1:]):
        a2 = a_ + max(2, int(0.15 * (b_ - a_)))
        if t[b_] - t[a2] > 5.0 and b_ - a2 > 5:
            rate = np.polyfit(t[a2:b_], h[a2:b_], 1)[0]
            label = f"state {int(log.state[a2])}" if log.state is not None else "descent"
            descent.append((float(t[a2]), float(t[b_]), float(-rate), label))

    # ---- key numbers -----------------------------------------------------------------
    _, _, _, a_sound = isa(rocket.launch_altitude_m + h)
    asc = slice(0, i_apo + 1)
    vmax_i = int(np.argmax(v[asc]))
    nums = {
        "apogee_m": float(h[i_apo]),
        "apogee_ft": float(h[i_apo] / 0.3048),
        "raw_baro_apogee_m": float(np.max(z)),
        "time_to_apogee_s": float(t[i_apo] - t_lo),
        "max_vertical_velocity_m_s": float(v[vmax_i]),
        "max_mach_vertical_est": float(v[vmax_i] / a_sound[vmax_i]),
        "sample_rate_hz": float(log.sample_rate),
    }
    if "burnout (accel < 0)" in ev:
        nums["burn_time_from_log_s"] = ev["burnout (accel < 0)"] - t_lo
    if a_axial is not None:
        nums["max_axial_accel_g_measured"] = float(np.max(a_axial[asc]) / G0 + (1 if log.accel_is_linear else 0))
    if tilt is not None:
        bo = ev.get("burnout (accel < 0)", t[0])
        coast = (t >= bo) & (t <= t[i_apo] - 1)
        nums["tilt_at_burnout_deg"] = float(np.interp(bo, t, tilt))
        if coast.any():
            nums["max_tilt_coast_deg"] = float(np.max(tilt[coast]))
    if log.gyro is not None:
        nums["max_roll_rate_deg_s"] = float(np.max(np.abs(log.gyro[:, 2])))
    if log.lat is not None and np.isfinite(log.lat).any():
        ok = np.isfinite(log.lat) & np.isfinite(log.lon) & (np.abs(log.lat) > 0.1)
        la, lo = log.lat[ok], log.lon[ok]
        nums["gps_drift_m"] = float(_haversine(la[0], lo[0], la[-1], lo[-1]))
        nums["gps_max_range_m"] = float(np.max(_haversine(la[0], lo[0], la, lo)))
    for (t0, t1, rate, label) in descent:
        nums[f"descent_rate_{label.replace(' ', '_')}_m_s"] = rate
    if log.sample_rate < 50:
        warnings.append(f"Sample rate {log.sample_rate:.1f} Hz is too low to resolve the thrust curve "
                        "(use >= 200 Hz, e.g. Blue Raven high-rate log).")

    res = FlightAnalysis(t, h, v, a_vert, a_axial, tilt, sat, ev, nums, descent, warnings=warnings)

    # ---- drag from the coast phase --------------------------------------------------
    if a_axial is not None and tilt is not None and "burnout (accel < 0)" in ev:
        bo = ev["burnout (accel < 0)"]
        m = (t > bo + 0.5) & (t < t[i_apo] - 2.0) & (tilt < 60) & ~sat
        if m.sum() > 3:
            speed = v[m] / np.cos(np.radians(tilt[m]))
            _, _, rho, a_s = isa(rocket.launch_altitude_m + h[m])
            d_over_m = -(a_axial[m] + G0 * np.cos(np.radians(tilt[m])))
            cda_m = 2 * d_over_m / (rho * speed ** 2)
            mass_coast = rocket.dry_mass_kg + rocket.motor_dry_mass_kg
            area = np.pi * rocket.diameter_m ** 2 / 4
            res.drag = {"t": t[m], "mach": speed / a_s, "cd": cda_m * mass_coast / area, "cda_over_m": cda_m,
                        "speed": speed}
            res.numbers["ballistic_CdA_over_m_m2_kg_median"] = float(np.median(cda_m))
            res.numbers["Cd_coast_median"] = float(np.median(res.drag["cd"]))
            if rocket.assumed:
                res.warnings.append("Cd uses ASSUMED rocket mass/diameter; Cd*A/m is measured directly.")

    # ---- thrust reconstruction  F = m(a_axial + g cos(theta)) + D ----------------------
    if a_axial is not None and tilt is not None and "burnout (accel < 0)" in ev:
        bo = ev["burnout (accel < 0)"]
        b = (t <= bo) & (t >= t_lo)
        prop_mass = motor_sim.propellant_mass if motor_sim is not None else 0.0
        m0 = rocket.dry_mass_kg + rocket.motor_dry_mass_kg + prop_mass
        frac = np.clip((t[b] - t_lo) / max(bo - t_lo, 1e-6), 0, 1)
        mass = m0 - prop_mass * frac
        cd = res.numbers.get("Cd_coast_median", rocket.cd)
        _, _, rho, _ = isa(rocket.launch_altitude_m + h[b])
        speed = np.abs(v[b]) / np.cos(np.radians(np.clip(tilt[b], 0, 60)))
        drag = 0.5 * rho * speed ** 2 * cd * np.pi * rocket.diameter_m ** 2 / 4
        force = mass * (a_axial[b] + G0 * np.cos(np.radians(tilt[b]))) + drag
        res.thrust = {"t": t[b] - t_lo, "force": force, "saturated": sat[b], "lower_bound": bool(sat[b].any())}
    return res
