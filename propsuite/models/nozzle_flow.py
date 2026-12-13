"""Quasi-1D isentropic nozzle flow field + Bartz throat heat transfer.

Fluent-style output: axisymmetric contour maps of Mach, static pressure,
static temperature and velocity, plus wall heat-transfer coefficient.
Quasi-1D means properties are uniform across each cross-section; boundary
layers, shocks inside the nozzle and 2D expansion effects are not resolved.
"""
from __future__ import annotations

import numpy as np
from matplotlib.figure import Figure
from scipy.optimize import brentq

from ..core.context import ModelResult
from ..core.registry import register
from .common import gas_properties
from .common import operating_point as get_operating_point


def area_mach(M, k):
    return (1 / M) * ((2 / (k + 1)) * (1 + (k - 1) / 2 * M ** 2)) ** ((k + 1) / (2 * (k - 1)))


def mach_from_area(ratio, k, supersonic):
    if abs(ratio - 1) < 1e-9:
        return 1.0
    if supersonic:
        return brentq(lambda M: area_mach(M, k) - ratio, 1.0 + 1e-9, 50)
    return brentq(lambda M: area_mach(M, k) - ratio, 1e-6, 1.0 - 1e-9)


def nozzle_contour(motor, n=300):
    nz = motor.nozzle
    rc = max(g.diameter for g in motor.grains) / 2
    rt, re = nz.throat / 2, nz.exit / 2
    lc = (rc - rt) / np.tan(np.radians(max(nz.conv_angle, 5)))
    lt = max(nz.throat_length, 1e-4)
    ld = (re - rt) / np.tan(np.radians(max(nz.div_angle, 2)))
    x = np.linspace(-lc - 0.03, lt + ld, n)
    r = np.where(x < -lc, rc, np.where(x < 0, rt + (-x) * np.tan(np.radians(nz.conv_angle)),
                 np.where(x < lt, rt, rt + (x - lt) * np.tan(np.radians(nz.div_angle)))))
    return x, np.minimum(r, rc)


@register("model", "nozzle_flow", title="Nozzle flow field (quasi-1D) + Bartz heat flux", order=10,
          category="Fluid", nav="Nozzle flow field",
          params=[("operating_point", "Operating point (peak/average)", "peak", ""),
                  ("wall_temp_K", "Nozzle wall temperature", 1200.0, "K"),
                  ("ambient_Pa", "Ambient pressure", 101325.0, "Pa"),
                  ("throat_rc_factor", "Throat radius of curvature / throat radius", 1.5, "")])
def run(session, operating_point: str = "peak", wall_temp_K: float = 1200.0, ambient_Pa: float = 101325.0,
        throat_rc_factor: float = 1.5):
    motor = session.motor
    t_op, pc = get_operating_point(session, operating_point)
    gp = gas_properties(motor, pc)
    k, R, Tc = gp["k"], gp["R"], gp["T"]
    x, r = nozzle_contour(motor)
    at = np.pi * (motor.nozzle.throat / 2) ** 2
    area = np.pi * r ** 2
    i_t = int(np.argmin(r))
    M = np.array([mach_from_area(a / at, k, i > i_t) for i, a in enumerate(area)])
    T = Tc / (1 + (k - 1) / 2 * M ** 2)
    P = pc * (T / Tc) ** (k / (k - 1))
    u = M * np.sqrt(k * R * T)
    pe = P[-1]
    cstar = motor.propellant.cstar(pc)

    # Bartz (sigma = 1): h = 0.026/Dt^0.2 (mu^0.2 cp / Pr^0.6) (Pc/c*)^0.8 (Dt/rc)^0.1 (At/A)^0.9
    dt_ = motor.nozzle.throat
    rcurv = throat_rc_factor * dt_ / 2
    h_g = (0.026 / dt_ ** 0.2 * (gp["mu"] ** 0.2 * gp["cp"] / gp["Pr"] ** 0.6) * (pc / cstar) ** 0.8
           * (dt_ / rcurv) ** 0.1 * (at / area) ** 0.9)
    recovery = gp["Pr"] ** (1 / 3)
    t_aw = T * (1 + recovery * (k - 1) / 2 * M ** 2)
    q = h_g * (t_aw - wall_temp_K)

    # ---- Fluent-style contour figure ----------------------------------------------
    fig = Figure(figsize=(11, 7.5), layout="constrained")
    axs = fig.subplots(2, 2)
    yy = np.linspace(-r.max(), r.max(), 160)
    X, Y = np.meshgrid(x * 1000, yy * 1000)
    inside = np.abs(Y) <= np.interp(X / 1000, x, r) * 1000
    fields = [(M, "Mach number", "turbo"), (P / 1e6, "Static pressure (MPa)", "viridis"),
              (T, "Static temperature (K)", "inferno"), (u, "Velocity (m/s)", "plasma")]
    for ax, (fld, label, cmap) in zip(axs.flat, fields):
        Z = np.where(inside, np.interp(X / 1000, x, fld), np.nan)
        cf = ax.contourf(X, Y, Z, levels=40, cmap=cmap)
        ax.contour(X, Y, Z, levels=10, colors="k", linewidths=0.3, alpha=0.5)
        ax.plot(x * 1000, r * 1000, "k", lw=2)
        ax.plot(x * 1000, -r * 1000, "k", lw=2)
        ax.set_aspect("equal")
        ax.set_title(label)
        ax.set_xlabel("Axial position from throat (mm)")
        fig.colorbar(cf, ax=ax, shrink=0.8)
    fig.suptitle(f"Nozzle flow field at t = {t_op:.2f} s, Pc = {pc / 1e6:.2f} MPa (quasi-1D isentropic, axisymmetric view)")

    fig2 = Figure(figsize=(11, 4), layout="constrained")
    a1, a2 = fig2.subplots(1, 2)
    a1.plot(x * 1000, h_g / 1000, "C3")
    a1.set(xlabel="Axial position from throat (mm)", ylabel="h_g (kW/m^2 K)", title="Bartz gas-side heat-transfer coefficient")
    a1.grid(alpha=0.3)
    a2.plot(x * 1000, q / 1e6, "C1")
    a2.set(xlabel="Axial position from throat (mm)", ylabel="q (MW/m^2)",
           title=f"Wall heat flux (wall at {wall_temp_K:.0f} K)")
    a2.grid(alpha=0.3)

    notes = ["Method: quasi-1D isentropic flow, uniform properties across each section; no boundary layer or 2D expansion.",
             "Nozzle contour built from the conical convergence/divergence angles of the motor definition.",
             "Bartz correlation with boundary-layer correction factor sigma = 1."]
    if pe < 0.4 * ambient_Pa:
        notes.append(f"Exit pressure {pe / 1e3:.1f} kPa < 0.4 Pa: flow separation likely (Summerfield criterion).")
    table = {"Chamber pressure (MPa)": pc / 1e6, "Expansion ratio": motor.nozzle.expansion_ratio(),
             "Exit Mach": M[-1], "Exit pressure (kPa)": pe / 1e3, "Exit temperature (K)": T[-1],
             "Exit velocity (m/s)": u[-1], "Peak heat flux at throat (MW/m^2)": float(np.max(q)) / 1e6,
             "Gas k / T_c (K)": f"{k:.3f} / {Tc:.0f}"}
    return ModelResult("Nozzle flow field", [fig, fig2], table, notes,
                       {"x": x, "r": r, "M": M, "P": P, "T": T, "u": u, "h_g": h_g, "q": q}, assumption_group="nozzle_flow")

