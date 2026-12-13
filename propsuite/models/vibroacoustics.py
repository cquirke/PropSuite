"""Sound and structural vibration.

1. Chamber acoustic modes (closed-closed cylinder, frozen sound speed): f_nL = n c / (2 L),
   tangential / radial port modes f = alpha c / (pi D_port(t)) that fall as the port grows.
2. Structural modes:
   * rocket free-free bending (Euler-Bernoulli, uniform tube): f_n = lambda_n^2 / (2 pi L^2) sqrt(EI / mu)
   * rocket axial free-free: f_n = n / (2 L) sqrt(EA / mu)
   * motor case ring (breathing) frequency: f_ring = sqrt(E / (rho (1 - nu^2))) / (2 pi R)
   * motor case axial free-free: f = c / (2 L_case), c = sqrt(E / rho)
3. Coincidence check: acoustic modes passing within +/- band of a structural mode during the burn
   can drive resonance (amplification ~ Q = 1 / (2 zeta)).
4. Launch noise: Eldred (NASA SP-8072) acoustic efficiency, hemispherical spreading.
First-order screening; not a combustion-stability or coupled vibro-acoustic FE analysis.
"""
from __future__ import annotations

import numpy as np
from matplotlib.figure import Figure

from ..core.context import ModelResult
from ..core.registry import register
from .common import gas_properties

PARAMS = [
    ("airframe_E_GPa", "Airframe tube modulus", 20.0, "GPa"),
    ("airframe_wall_mm", "Airframe wall thickness", 2.5, "mm"),
    ("case_E_GPa", "Motor case modulus", 69.0, "GPa"),
    ("case_rho", "Motor case density", 2700.0, "kg/m^3"),
    ("case_nu", "Motor case Poisson ratio", 0.33, ""),
    ("damping_ratio", "Structural damping ratio zeta", 0.02, ""),
    ("coincidence_band_pct", "Coincidence band", 10.0, "%"),
    ("acoustic_efficiency", "Jet acoustic efficiency (Eldred)", 0.005, ""),
    ("max_distance_m", "Max distance for noise plot", 1000.0, "m"),
]
LAMBDA = [4.7300, 7.8532, 10.9956]


def bending_shape(lam, x):
    s = (np.cosh(lam) - np.cos(lam)) / (np.sinh(lam) - np.sin(lam))
    phi = np.cosh(lam * x) + np.cos(lam * x) - s * (np.sinh(lam * x) + np.sin(lam * x))
    return phi / np.max(np.abs(phi))


@register("model", "vibroacoustics", title="Sound and structural vibration", order=40, category="Vibro-acoustics",
          nav="Sound & vibration", params=PARAMS)
def run(session, **p):
    motor, sim, rk = session.motor, session.sim, session.rocket
    gp = gas_properties(motor, float(np.max(sim.pressure)))
    c = np.sqrt(gp["k"] * gp["R"] * gp["T"])
    l_ch = sum(g.length for g in motor.grains) + 0.02 * len(motor.grains)
    d_core0 = min(getattr(g, "core_diameter", g.diameter / 3) for g in motor.grains)
    d_port = np.minimum(d_core0 + 2 * sim.regression[:, 0], max(g.diameter for g in motor.grains))
    acoustic = {"1L": np.full_like(sim.time, c / (2 * l_ch)), "2L": np.full_like(sim.time, c / l_ch),
                "1T": 1.8412 * c / (np.pi * d_port), "1R": 3.8317 * c / (np.pi * d_port)}
    L, D = rk.length_m, rk.diameter_m
    t = p["airframe_wall_mm"] / 1000
    E = p["airframe_E_GPa"] * 1e9
    I = np.pi / 64 * (D ** 4 - (D - 2 * t) ** 4)
    A = np.pi / 4 * (D ** 2 - (D - 2 * t) ** 2)
    mass = rk.dry_mass_kg + rk.motor_dry_mass_kg + sim.propellant_mass / 2
    mu = mass / L
    structural = {f"rocket bending {i + 1}": lam ** 2 / (2 * np.pi * L ** 2) * np.sqrt(E * I / mu)
                  for i, lam in enumerate(LAMBDA)}
    structural["rocket axial 1"] = 1 / (2 * L) * np.sqrt(E * A / mu)
    Ec, rhoc = p["case_E_GPa"] * 1e9, p["case_rho"]
    r_case = max(g.diameter for g in motor.grains) / 2
    structural["case ring (breathing)"] = np.sqrt(Ec / (rhoc * (1 - p["case_nu"] ** 2))) / (2 * np.pi * r_case)
    structural["case axial 1"] = np.sqrt(Ec / rhoc) / (2 * l_ch)
    band = p["coincidence_band_pct"] / 100
    hits = []
    for an, fa in acoustic.items():
        for sn, fs in structural.items():
            m = np.abs(fa - fs) <= band * fs
            if m.any():
                hits.append((an, sn, float(sim.time[m][0]), float(sim.time[m][-1]), float(fs)))
    mdot = sim.propellant_mass / sim.burn_time
    k = gp["k"]
    pe_pc = float(np.max(sim.exit_pressure)) / float(np.max(sim.pressure))
    ve = np.sqrt(2 * k / (k - 1) * gp["R"] * gp["T"] * (1 - pe_pc ** ((k - 1) / k)))
    lw = 10 * np.log10(p["acoustic_efficiency"] * 0.5 * mdot * ve ** 2 / 1e-12)
    dist = np.logspace(1, np.log10(p["max_distance_m"]), 100)
    spl = lw - 20 * np.log10(dist) - 8.0

    fig = Figure(figsize=(11, 5), layout="constrained")
    ax = fig.subplots()
    for name, f in acoustic.items():
        ax.plot(sim.time, f, lw=2, label=f"acoustic {name}")
    for i, (name, f) in enumerate(structural.items()):
        col = f"C{(i + 4) % 10}"
        ax.axhline(f, color=col, ls="--", lw=1.2)
        ax.axhspan(f * (1 - band), f * (1 + band), color=col, alpha=0.08)
        ax.text(sim.time[-1], f, f" {name} {f:.0f} Hz", va="center", fontsize=7)
    for an, sn, t0, t1, fs in hits:
        ax.plot([t0, t1], [fs, fs], color="red", lw=4, alpha=0.6)
    ax.set(xlabel="Time (s)", ylabel="Frequency (Hz)", yscale="log",
           title="Interference (Campbell) diagram: chamber acoustics vs structural modes (red = coincidence)")
    ax.legend(fontsize=8, loc="upper left")
    ax.grid(alpha=0.3, which="both")
    ax.set_xlim(0, sim.time[-1] * 1.35)

    fig2 = Figure(figsize=(11, 4.4), layout="constrained")
    b1, b2 = fig2.subplots(1, 2)
    x = np.linspace(0, 1, 200)
    sc = None
    for i, lam in enumerate(LAMBDA):
        phi = bending_shape(lam, x)
        sc = b1.scatter(x * L, phi + 2.4 * i, c=np.abs(phi), cmap="turbo", s=6, vmin=0, vmax=1)
        b1.plot(x * L, np.full_like(x, 2.4 * i), color="0.7", lw=0.8)
        b1.text(L * 1.01, 2.4 * i, f"mode {i + 1}\n{structural[f'rocket bending {i + 1}']:.0f} Hz", fontsize=8, va="center")
    fig2.colorbar(sc, ax=b1, label="|normalised displacement|")
    b1.set(xlabel="Position along rocket (m)", yticks=[], title="Rocket free-free bending mode shapes", xlim=(0, L * 1.2))
    b2.semilogx(dist, spl, "C3", lw=2)
    for level, lab in ((140, "140 dB impulse-noise limit"), (120, "120 dB pain threshold"), (85, "85 dB protection action level")):
        b2.axhline(level, color="k", lw=0.8, ls="--")
        b2.text(dist[1], level + 1, lab, fontsize=7)
    b2.set(xlabel="Distance from pad (m)", ylabel="OASPL (dB re 20 uPa)", title="Launch noise (Eldred method)")
    b2.grid(alpha=0.3, which="both")

    table = {"Chamber sound speed (m/s)": c, "Acoustic 1L (Hz)": float(acoustic["1L"][0]),
             "Acoustic 1T ignition / burnout (Hz)": f"{acoustic['1T'][0]:.0f} / {acoustic['1T'][-1]:.0f}"}
    table.update({f"{k_} (Hz)": v for k_, v in structural.items()})
    table["Coincidences in band"] = len(hits)
    table["Resonant amplification Q = 1/(2 zeta)"] = 1 / (2 * p["damping_ratio"])
    table["Distance to 120 dB (m)"] = float(10 ** ((lw - 8 - 120) / 20))
    table["Distance to 85 dB (m)"] = float(10 ** ((lw - 8 - 85) / 20))
    notes = ["Method: uniform-beam and thin-ring formulas; real airframes have joints, payload masses and fins.",
             "Chamber modes use frozen sound speed; this screens for coincidences, it does not predict instability."]
    notes += [f"Coincidence: acoustic {a} with {s_} ({fs:.0f} Hz) from {t0:.2f} to {t1:.2f} s" for a, s_, t0, t1, fs in hits]
    return ModelResult("Sound and structural vibration", [fig, fig2], table, notes,
                       {"acoustic": acoustic, "structural": structural, "distance": dist, "spl": spl},
                       assumption_group="vibroacoustics")
