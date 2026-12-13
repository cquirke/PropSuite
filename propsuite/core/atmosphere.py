"""Atmosphere models: ISA, and a site-anchored humid atmosphere for as-flown predictions."""
import numpy as np


def isa(alt_m):
    """Return (T [K], p [Pa], rho [kg/m^3], a [m/s]) at geometric altitude (m MSL)."""
    h = np.asarray(alt_m, dtype=float)
    t = np.where(h < 11000, 288.15 - 0.0065 * h, 216.65)
    p = np.where(h < 11000, 101325 * (t / 288.15) ** 5.25588,
                 22632.06 * np.exp(-9.80665 * (h - 11000) / (287.053 * 216.65)))
    rho = p / (287.053 * t)
    a = np.sqrt(1.4 * 287.053 * t)
    return t, p, rho, a


def saturation_vapour_pressure(t_c):
    """Magnus formula, Pa."""
    return 610.94 * np.exp(17.625 * t_c / (t_c + 243.04))


def site_atmosphere(h_agl, site_pressure_pa, air_temp_c, rel_humidity_pct):
    """(T, p, rho, a) above a pad with measured station pressure, temperature and humidity.

    Standard lapse rate from the measured pad temperature; humidity lowers density
    (moist air is lighter: rho = p_d/(R_d T) + p_v/(R_v T)).
    """
    h = np.asarray(h_agl, dtype=float)
    t0 = air_temp_c + 273.15
    t = np.maximum(t0 - 0.0065 * h, 216.65)
    p = site_pressure_pa * (t / t0) ** 5.25588
    pv = np.clip(rel_humidity_pct, 0, 100) / 100 * saturation_vapour_pressure(t - 273.15)
    pv = np.minimum(pv, 0.5 * p)
    rho = (p - pv) / (287.053 * t) + pv / (461.495 * t)
    a = np.sqrt(1.4 * 287.053 * t)
    return t, p, rho, a
