"""Transient radial heat conduction through liner + motor case (Mechanical-style thermal).

Two stations along the motor:
  * grain junction  - liner exposed to hot gas for the whole burn
  * under a grain   - liner shielded until the web burns through (BATES burnout)
After burnout the case keeps heating from stored energy (heat soak).
Implicit finite differences in r; convection inside, convection + radiation outside.
Liner ablation is approximated by capping the liner surface temperature (no recession).
All numeric inputs are assumptions (see the assumption table / colours).
"""
from __future__ import annotations

import numpy as np
from matplotlib.figure import Figure

from ..core.context import ModelResult
from ..core.registry import register
from .common import gas_properties

PARAMS = [
    ("liner_mm", "Liner thickness", 1.5, "mm"),
    ("liner_k", "Liner conductivity", 0.30, "W/mK"),
    ("liner_rho", "Liner density", 1400.0, "kg/m^3"),
    ("liner_cp", "Liner specific heat", 1500.0, "J/kgK"),
    ("case_mm", "Case wall thickness", 3.2, "mm"),
    ("case_k", "Case conductivity (Al 6061)", 167.0, "W/mK"),
    ("case_rho", "Case density", 2700.0, "kg/m^3"),
    ("case_cp", "Case specific heat", 896.0, "J/kgK"),
    ("ablation_K", "Liner ablation surface temperature cap", 1000.0, "K"),
    ("exposure_fraction", "Fraction of burn the under-grain liner is exposed", 0.05, ""),
    ("h_post", "Inner h after burnout", 15.0, "W/m^2K"),
    ("h_out", "Outer convection to airframe air", 10.0, "W/m^2K"),
    ("emissivity", "Case outer emissivity", 0.3, ""),
    ("soak_s", "Post-burnout soak time", 60.0, "s"),
    ("ambient_K", "Ambient temperature", 300.0, "K"),
]


def solve_wall(t_end, dt, layers, h_in_fn, t_gas_fn, h_out, t_amb, eps_out=0.3, nodes_per_layer=25, t_cap=None):
    """layers = [(r_inner, thickness, (k, rho, cp)), ...] -> times, radii, T[t, r]."""
    r_edges = [layers[0][0]]
    props = []
    for r_in, thick, mat in layers:
        r_edges.extend(np.linspace(r_in, r_in + thick, nodes_per_layer + 1)[1:])
        props.extend([mat] * nodes_per_layer)
    r_edges = np.array(r_edges)
    rc = 0.5 * (r_edges[:-1] + r_edges[1:])
    dr = np.diff(r_edges)
    k = np.array([p[0] for p in props])
    rc_p = np.array([p[1] * p[2] for p in props])
    n = len(rc)
    T = np.full(n, t_amb)
    times = np.arange(0, t_end + dt, dt)
    out = np.zeros((len(times), n))
    out[0] = T
    vol = rc * dr
    k_face = 2 * k[:-1] * k[1:] / (k[:-1] + k[1:])
    g_face = k_face * r_edges[1:-1] / (rc[1:] - rc[:-1])
    sigma = 5.670374e-8
    base = np.zeros((n, n))
    for i in range(n - 1):
        base[i, i] += g_face[i]
        base[i + 1, i + 1] += g_face[i]
        base[i, i + 1] -= g_face[i]
        base[i + 1, i] -= g_face[i]
    for it, t in enumerate(times[1:], start=1):
        A = base.copy()
        A[np.arange(n), np.arange(n)] += rc_p * vol / dt
        b = rc_p * vol / dt * T
        hi = h_in_fn(t)
        A[0, 0] += hi * r_edges[0]
        b[0] += hi * r_edges[0] * t_gas_fn(t)
        ho = h_out + eps_out * sigma * (T[-1] ** 2 + t_amb ** 2) * (T[-1] + t_amb)
        A[-1, -1] += ho * r_edges[-1]
        b[-1] += ho * r_edges[-1] * t_amb
        T_new = np.linalg.solve(A, b)
        if t_cap is not None and T_new[0] > t_cap:
            A[0, 0] += 1e9
            b[0] += 1e9 * t_cap
            T_new = np.linalg.solve(A, b)
        T = T_new
        out[it] = T
    return times, rc, out


@register("model", "case_thermal", title="Motor case thermal (transient conduction, heat soak)", order=20,
          category="Thermal", nav="Case heating", params=PARAMS)
def run(session, **p):
    motor, sim = session.motor, session.sim
    gp = gas_properties(motor, float(np.max(sim.pressure)))
    r_in = max(g.diameter for g in motor.grains) / 2
    liner = (p["liner_k"], p["liner_rho"], p["liner_cp"])
    case = (p["case_k"], p["case_rho"], p["case_cp"])
    layers = [(r_in, p["liner_mm"] / 1000, liner), (r_in + p["liner_mm"] / 1000, p["case_mm"] / 1000, case)]
    t_burn = sim.burn_time
    g_flux = float(np.max(sim.mass_flux)) if np.max(sim.mass_flux) > 0 else sim.propellant_mass / t_burn / (np.pi * r_in ** 2)
    d_port = 2 * r_in
    re = g_flux * d_port / gp["mu"]
    h_gas = 0.023 * re ** 0.8 * gp["Pr"] ** 0.4 * (gp["cp"] * gp["mu"] / gp["Pr"]) / d_port
    t_exp = t_burn * (1 - p["exposure_fraction"])

    def h_junction(t):
        return h_gas if t <= t_burn else p["h_post"]

    def h_under(t):
        return h_gas if t_exp <= t <= t_burn else (p["h_post"] if t > t_burn else 0.0)

    def t_gas(t):
        amb = p["ambient_K"]
        return gp["T"] if t <= t_burn else amb + (gp["T"] - amb) * np.exp(-(t - t_burn) / 0.5)

    args = (p["h_out"], p["ambient_K"], p["emissivity"])
    tj, r, Tj = solve_wall(t_burn + p["soak_s"], 0.02, layers, h_junction, t_gas, *args, t_cap=p["ablation_K"])
    tu, _, Tu = solve_wall(t_burn + p["soak_s"], 0.02, layers, h_under, t_gas, *args, t_cap=p["ablation_K"])

    fig = Figure(figsize=(11, 4.5), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    for ax, T, title in ((a1, Tj, "Grain junction (exposed whole burn)"), (a2, Tu, "Under grain (exposed at burnout)")):
        cf = ax.contourf(tj, (r - r_in) * 1000, (T - 273.15).T, levels=40, cmap="inferno")
        ax.axhline(p["liner_mm"], color="w", lw=1, ls="--")
        ax.text(tj[-1] * 0.98, p["liner_mm"] + 0.1, "liner | case", color="w", ha="right", fontsize=8)
        ax.axvline(t_burn, color="c", lw=1, ls=":")
        ax.set(xlabel="Time (s)", ylabel="Depth from bore (mm)", title=title)
        ax.set_xscale("symlog", linthresh=t_burn)
        fig.colorbar(cf, ax=ax, label="Temperature (C)")
    fig.suptitle("Transient temperature field through liner and case wall")
    fig2 = Figure(figsize=(11, 4), layout="constrained")
    b1, b2 = fig2.subplots(1, 2)
    b1.plot(tj, Tj[:, -1] - 273.15, label="case outer, junction")
    b1.plot(tu, Tu[:, -1] - 273.15, label="case outer, under grain")
    b1.plot(tj, Tj[:, 0] - 273.15, "--", label="liner surface, junction")
    b1.axvline(t_burn, color="k", ls=":", lw=1)
    b1.set(xlabel="Time (s)", ylabel="Temperature (C)", title="Wall temperatures (heat soak after burnout)")
    b1.legend(fontsize=8)
    b1.grid(alpha=0.3)
    for i in np.linspace(0, len(tj) - 1, 7).astype(int):
        b2.plot((r - r_in) * 1000, Tj[i] - 273.15, label=f"t = {tj[i]:.1f} s")
    b2.axvline(p["liner_mm"], color="k", lw=0.8, ls="--")
    b2.set(xlabel="Depth from bore (mm)", ylabel="Temperature (C)", title="Through-wall profiles at junction")
    b2.legend(fontsize=7)
    b2.grid(alpha=0.3)
    i_peak = int(np.argmax(Tu[:, -1]))
    session.model_results["_case_outer_temp"] = (tj, Tj[:, -1])
    return ModelResult(
        "Motor case thermal", [fig, fig2],
        {"Gas-side h, Dittus-Boelter (W/m^2K)": h_gas, "Burn time (s)": t_burn,
         "Peak liner surface temp, junction (C)": float(Tj[:, 0].max() - 273.15),
         "Peak case outer temp, under grain (C)": float(Tu[:, -1].max() - 273.15),
         "Peak case outer temp, junction hot spot (C)": float(Tj[:, -1].max() - 273.15),
         "Time of peak case temp, under grain (s)": float(tu[i_peak])},
        ["Method: 1D radial conduction; axial spreading in the case is ignored, so the junction over-predicts.",
         "Gas-side h from Dittus-Boelter with the simulated peak port mass flux."],
        {"t": tj, "r": r, "T_junction": Tj, "T_under": Tu}, assumption_group="case_thermal")
