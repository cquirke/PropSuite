"""Trajectory coupling.

* simulate_1dof  - built-in, fast, always available: vertical flight with thrust curve,
                   ISA atmosphere, constant C_D, mass decreasing with delivered impulse.
* simulate_rocketpy - 6-DOF through RocketPy (if installed), using the motor simulation
                   as a GenericMotor thrust source.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp

from ..core.atmosphere import isa, site_atmosphere
from ..core.context import RocketParams
from ..core.units import G0


@dataclass
class Trajectory:
    t: np.ndarray
    h: np.ndarray
    v: np.ndarray
    a: np.ndarray
    mach: np.ndarray
    label: str

    @property
    def apogee(self) -> float:
        return float(np.max(self.h))

    def summary(self) -> dict:
        i = int(np.argmax(self.h))
        return {"model": self.label, "apogee_m": self.apogee, "apogee_ft": self.apogee / 0.3048,
                "time_to_apogee_s": float(self.t[i]), "max_velocity_m_s": float(np.max(self.v)),
                "max_mach": float(np.max(self.mach)), "max_accel_g": float(np.max(self.a) / G0)}


def simulate_1dof(sim, rocket: RocketParams, cd: float | None = None, *, mass0: float | None = None,
                  cda_over_m: float | None = None, exit_area: float | None = None, p_ref: float | None = None,
                  site: tuple | None = None) -> Trajectory:
    """1-DOF flight along the rail direction.

    Coupling options (all optional):
      mass0       measured liftoff mass (kg)
      cda_over_m  drag parameter Cd*A/m measured in coast (overrides cd): D = 0.5 rho v^2 (CdA/m) m_coast
      exit_area, p_ref  altitude correction of thrust: F(h) = F_sim + (p_ref - p(h)) A_e
      site        (station pressure Pa, air temp C, RH %) -> humid, site-anchored atmosphere
    """
    cd = rocket.cd if cd is None else cd
    area = np.pi * rocket.diameter_m ** 2 / 4
    tf, ff = sim.time, sim.force
    cum = np.concatenate([[0.0], np.cumsum(ff[1:] * np.diff(tf))])
    total = cum[-1] if cum[-1] > 0 else 1.0
    m_prop = sim.propellant_mass
    m0 = mass0 if mass0 else rocket.dry_mass_kg + rocket.motor_dry_mass_kg + m_prop
    m_burnt = m0 - m_prop
    sin_incl = np.sin(np.radians(rocket.rail_inclination_deg))

    def atmo(h):
        if site is not None:
            return site_atmosphere(max(h * sin_incl, 0.0), *site)
        return isa(rocket.launch_altitude_m + max(h * sin_incl, 0.0))

    def thrust(t, h=0.0):
        f = float(np.interp(t, tf, ff, right=0.0))
        if f > 0 and exit_area and p_ref:
            f += (p_ref - float(atmo(h)[1])) * exit_area
        return f

    def mass(t):
        return m0 - m_prop * float(np.interp(t, tf, cum, right=total)) / total

    def rhs(t, y):
        h, v = y
        rho = float(atmo(h)[2])
        if cda_over_m:
            drag = 0.5 * rho * v * abs(v) * cda_over_m * m_burnt
        elif getattr(rocket, "cd_mach", None) is not None:
            mach_tab, cd_tab = rocket.cd_mach
            mach = abs(v) / float(atmo(h)[3])
            drag = 0.5 * rho * v * abs(v) * float(np.interp(mach, mach_tab, cd_tab)) * area
        else:
            drag = 0.5 * rho * v * abs(v) * cd * area
        a = (thrust(t, h) - drag) / mass(t) - G0 * sin_incl
        if h <= 0 and a < 0 and t < 1.0:
            a = 0.0
        return [v, a]

    def apogee(t, y):
        return y[1] if t > 0.5 else 1.0
    apogee.terminal = True
    apogee.direction = -1
    sol = solve_ivp(rhs, (0, 200), [0.0, 0.0], max_step=0.01, events=apogee, rtol=1e-8)
    t, h, v = sol.t, sol.y[0], sol.y[1]
    a = np.array([rhs(ti, [hi, vi])[1] for ti, hi, vi in zip(t, h, v)])
    a_s = np.array([float(atmo(hi)[3]) for hi in h])
    drag_lab = (f"CdA/m {cda_over_m:.2e}" if cda_over_m else
                "Cd(M) from OpenRocket" if getattr(rocket, "cd_mach", None) is not None else f"C_D {cd:.2f}")
    label = f"1-DOF (rail {rocket.rail_inclination_deg:.0f} deg, {drag_lab})"
    return Trajectory(t, h * sin_incl, v, a, np.abs(v) / a_s, label)


def rocketpy_available() -> bool:
    try:
        import rocketpy  # noqa: F401
        return True
    except Exception:
        return False


def simulate_rocketpy(sim, motor, rocket: RocketParams, cd: float | None = None) -> Trajectory:
    """6-DOF flight with RocketPy using the PropSuite thrust curve."""
    from rocketpy import Environment, Flight, GenericMotor, Rocket

    cd = rocket.cd if cd is None else cd
    grains = motor.grains
    chamber_h = sum(g.length for g in grains)
    curve = [(float(t), float(f)) for t, f in zip(sim.time, sim.force)]
    gm = GenericMotor(thrust_source=curve, burn_time=float(sim.time[-1]),
                      chamber_radius=max(g.diameter for g in grains) / 2, chamber_height=chamber_h,
                      chamber_position=chamber_h / 2 + 0.05, propellant_initial_mass=sim.propellant_mass,
                      nozzle_radius=motor.nozzle.exit / 2, dry_mass=rocket.motor_dry_mass_kg,
                      center_of_dry_mass_position=chamber_h / 2, dry_inertia=(0.2, 0.2, 0.005),
                      nozzle_position=0)
    r = rocket.diameter_m / 2
    m = rocket.dry_mass_kg
    i_long = m * (3 * r ** 2 + rocket.length_m ** 2) / 12
    rk = Rocket(radius=r, mass=m, inertia=(i_long, i_long, m * r ** 2 / 2), power_off_drag=cd, power_on_drag=cd,
                center_of_mass_without_motor=0.55 * rocket.length_m, coordinate_system_orientation="tail_to_nose")
    rk.add_motor(gm, position=0.0)
    rk.add_nose(length=rocket.nose_length_m, kind="von karman", position=rocket.length_m)
    rk.add_trapezoidal_fins(n=rocket.fin_count, root_chord=rocket.fin_root_m, tip_chord=rocket.fin_tip_m,
                            span=rocket.fin_span_m, position=rocket.fin_root_m + 0.02)
    env = Environment(latitude=rocket.latitude, longitude=rocket.longitude, elevation=rocket.launch_altitude_m)
    env.set_atmospheric_model(type="standard_atmosphere")
    fl = Flight(rocket=rk, environment=env, rail_length=rocket.rail_length_m,
                inclination=rocket.rail_inclination_deg, heading=0, terminate_on_apogee=True, max_time_step=0.05)
    t = np.linspace(0, fl.t_final, 600)
    h = np.array([fl.z(ti) for ti in t]) - env.elevation
    v = np.array([fl.speed(ti) for ti in t])
    a = np.array([fl.acceleration(ti) for ti in t])
    mach = np.array([fl.mach_number(ti) for ti in t])
    return Trajectory(t, h, v, a, mach, f"RocketPy 6-DOF (C_D {cd:.2f})")
