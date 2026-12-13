"""Helpers shared by models."""
from __future__ import annotations

import numpy as np

from ..core.units import R_UNIVERSAL


def gas_properties(motor, pressure):
    """k, R, T, cp, mu, Pr of the chamber gas from the propellant tab at `pressure`."""
    tab = motor.propellant.combustion_properties(pressure)
    k, T = tab.k, tab.t
    R = R_UNIVERSAL / tab.m
    cp = k * R / (k - 1)
    # NASA SP-125 style viscosity estimate mu = 46.6e-10 M^0.5 T_R^0.6 [lb/(in s)] -> Pa s
    mu = 46.6e-10 * 17.858 * tab.m ** 0.5 * (1.8 * T) ** 0.6
    pr = 4 * k / (9 * k - 5)
    return {"k": k, "R": R, "T": T, "cp": cp, "mu": mu, "Pr": pr}


def operating_point(session, which: str = "peak"):
    """(time, chamber pressure) from the current simulation."""
    sim = session.sim
    if which == "average":
        return float(sim.time[len(sim.time) // 2]), float(np.mean(sim.pressure))
    i = int(np.argmax(sim.pressure))
    return float(sim.time[i]), float(sim.pressure[i])
