"""Transient (filling / emptying) chamber model - "L1" of the fidelity ladder.

Same grain, propellant and nozzle objects as the quasi-steady solver, but the
chamber gas mass is a state variable:

    d(m_g)/dt = rho_p A_b r  -  m_dot_nozzle(P)          [Eq. 11]
    dx/dt     = a P^n                                     [Eq. 4]
    P         = m_g R T / V_free(x)

Captures ignition pressure rise and post-burnout blow-down (tail-off), which
the quasi-steady model cannot. Integrated with a stiff solver (Radau).
Optional c* efficiency (eta_cstar) lowers the effective R*T  [Eq. 13].
"""
from __future__ import annotations

import numpy as np
from scipy.integrate import solve_ivp

from ..core.units import R_UNIVERSAL
from .motor import Motor, SimResult


def _nozzle_mass_flow(p, p_amb, at, k, rt):
    """Choked (or subsonic) isentropic nozzle mass flow, kg/s."""
    if p <= p_amb:
        return 0.0
    crit = (2 / (k + 1)) ** (k / (k - 1))
    if p_amb / p <= crit:
        gamma_fn = np.sqrt(k) * (2 / (k + 1)) ** ((k + 1) / (2 * (k - 1)))
        return p * at * gamma_fn / np.sqrt(rt)
    pr = p_amb / p
    return at * p * np.sqrt(2 * k / ((k - 1) * rt) * (pr ** (2 / k) - pr ** ((k + 1) / k)))


def simulate_transient(motor: Motor, eta_cstar: float = 1.0, t_end: float | None = None,
                       dt_out: float = 0.002) -> SimResult:
    grains = [g for g in motor.grains]
    for g in grains:
        g.setup()
    cfg, prop = motor.config, motor.propellant
    rho = prop.density
    thres = cfg.burnout_web_thres

    def gas(p):
        tab = prop.combustion_properties(p)
        rt = (R_UNIVERSAL / tab.m) * tab.t * eta_cstar ** 2
        return tab, rt

    def burning_area(x):
        return sum(g.surface_area(x) for g in grains if g.web_left(x) > thres)

    def rhs(_t, y):
        x, mg = y
        vol = motor.free_volume([x] * len(grains))
        tab, rt = gas(max(cfg.amb_pressure, 1.0))
        p = max(mg * rt / vol, 1.0)
        tab, rt = gas(p)
        r = tab.a * p ** tab.n if burning_area(x) > 0 else 0.0
        m_gen = rho * burning_area(x) * r
        m_out = _nozzle_mass_flow(p, cfg.amb_pressure, motor.nozzle.throat_area(), tab.k, rt)
        # gas that fills the volume vacated by burnt propellant is part of m_gen
        return [r, m_gen - m_out]

    web0 = min(g.web_left(0) for g in grains) if grains else 0.0
    if t_end is None:
        r0 = prop.burn_rate(motor.ideal_pressure(motor.calc_kn([0.0] * len(grains), 0.0), cfg.igniter_pressure))
        t_end = 3.0 * max(g.wall_web for g in grains) / max(r0, 1e-6) + 1.0
    vol0 = motor.free_volume([0.0] * len(grains))
    _, rt0 = gas(cfg.igniter_pressure)
    y0 = [0.0, cfg.igniter_pressure * vol0 / rt0]

    def burnt_out(_t, y):
        vol = motor.free_volume([y[0]] * len(grains))
        _, rt = gas(cfg.amb_pressure)
        return y[1] * rt / vol - 1.05 * cfg.amb_pressure if burning_area(y[0]) == 0 else 1.0
    burnt_out.terminal = True
    burnt_out.direction = -1

    sol = solve_ivp(rhs, (0.0, t_end), y0, method="Radau", max_step=0.01, rtol=1e-7, atol=[1e-9, 1e-7],
                    dense_output=True, events=burnt_out)
    t = np.arange(0.0, sol.t[-1], dt_out)
    xs, mgs = sol.sol(t)
    n = len(grains)
    kn, p_arr, f_arr, pe_arr, mass = [], [], [], [], []
    for x, mg in zip(xs, mgs):
        vol = motor.free_volume([x] * n)
        _, rt = gas(cfg.amb_pressure)
        p = mg * rt / vol
        tab, rt = gas(p)
        p = mg * rt / vol
        kn.append(motor.calc_kn([x] * n, 0.0))
        pe = motor.nozzle.exit_pressure(tab.k, p) if p > cfg.amb_pressure * 1.2 else cfg.amb_pressure
        p_arr.append(p)
        pe_arr.append(pe)
        f_arr.append(motor.force(p, 0.0, pe))
        mass.append([g.volume(x) * rho if g.web_left(x) > thres else 0.0 for g in grains])
    mass = np.array(mass)
    zeros = np.zeros_like(mass)
    res = SimResult(t, np.array(kn), np.array(p_arr), np.array(f_arr), np.array(pe_arr), np.zeros_like(t),
                    mass, zeros, zeros, np.tile(xs[:, None], (1, n)), zeros, [],
                    label=f"transient 0D (eta_c* = {eta_cstar:.2f})")
    return res
