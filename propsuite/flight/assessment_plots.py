"""Figures for the propulsion assessment."""
import numpy as np
from matplotlib.figure import Figure


def scorecard(asmt) -> Figure:
    fig = Figure(figsize=(10, 4.8), layout="constrained")
    ax = fig.subplots()
    ms = [m for m in asmt.metrics]
    y = np.arange(len(ms))[::-1]
    for yi, m in zip(y, ms):
        tol = m.tolerance_pct
        ax.barh(yi, 2 * tol, left=-tol, color="#dfeedd", height=0.7)
        d = m.deviation_pct
        if np.isfinite(d):
            ax.barh(yi, d, color="#2e8b57" if m.status == "PASS" else "#c0392b", height=0.35)
            ax.text(d + (1 if d >= 0 else -1), yi + 0.3, f"{d:+.1f}%  {m.status}", va="center",
                    ha="left" if d >= 0 else "right", fontsize=8.5, weight="bold")
        else:
            ax.text(0, yi, "no flight data", va="center", ha="center", fontsize=8, color="0.4")
    ax.set_yticks(y, [f"{m.name} (+/-{m.tolerance_pct:g}%)" for m in ms])
    ax.axvline(0, color="k", lw=0.8)
    lim = max([abs(m.deviation_pct) for m in ms if np.isfinite(m.deviation_pct)] + [m.tolerance_pct for m in ms]) * 1.6
    ax.set_xlim(-lim, lim)
    ax.set_xlabel("Measured vs as-flown prediction (%)   green band = tolerance")
    ax.set_title(f"Propulsion scorecard: {asmt.verdict}", fontsize=13, weight="bold",
                 color="#2e8b57" if asmt.verdict == "PASS" else "#c0392b")
    ax.grid(axis="x", alpha=0.3)
    return fig


def thrust_compare(asmt) -> Figure:
    fig = Figure(figsize=(10, 4.6), layout="constrained")
    ax = fig.subplots()
    ax.plot(asmt.nominal.time, asmt.nominal.force, "k--", lw=1.4, label=f"nominal design ({asmt.nominal.impulse:.0f} N s)")
    ax.plot(asmt.as_built.time, asmt.as_built.force, "C0", lw=2, label=f"as-flown prediction ({asmt.as_built.impulse:.0f} N s)")
    fl = asmt.flight_thrust
    if fl:
        ax.plot(fl["t"], fl["force"], "o", color="C3", ms=4, alpha=0.7, label="from flight velocity (per sample)")
        avg = fl["impulse"] / fl["burn_time"]
        ax.hlines(avg, 0, fl["burn_time"], color="C3", lw=2.5, label=f"flight average ({fl['impulse']:.0f} N s / {fl['burn_time']:.2f} s)")
    ax.set(xlabel="Time from ignition (s)", ylabel="Thrust (N)", title="Thrust: prediction vs flight")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    return fig


def trajectory_compare(asmt, analysis) -> Figure:
    fig = Figure(figsize=(10, 4.4), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    tr = asmt.trajectory
    a1.plot(tr.t, tr.h, "C0", lw=2, label="PropSuite 1-DOF prediction")
    a2.plot(tr.t, tr.v, "C0", lw=2, label="PropSuite 1-DOF prediction")
    if getattr(asmt, "or_series", None) is not None:
        t_or, h_or, v_or = asmt.or_series
        m = t_or <= t_or[int(np.nanargmax(h_or))] + 3
        a1.plot(t_or[m], h_or[m], "C2--", lw=1.6, label="OpenRocket simulation")
        a2.plot(t_or[m], v_or[m], "C2--", lw=1.6, label="OpenRocket simulation")
    if analysis is not None:
        t0 = analysis.events.get("liftoff (climb start)", 0.0)
        m = (analysis.t >= t0 - 1) & (analysis.t <= analysis.events["apogee"] + 1)
        a1.plot(analysis.t[m] - t0, analysis.h[m], "k.", ms=3, label="flight (Kalman)")
        a2.plot(analysis.t[m] - t0, analysis.v[m], "k.", ms=3, label="flight (Kalman)")
    a1.set(xlabel="Time from liftoff (s)", ylabel="Altitude AGL (m)", title="Altitude")
    a2.set(xlabel="Time from liftoff (s)", ylabel="Vertical velocity (m/s)", title="Velocity")
    for ax in (a1, a2):
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    return fig


def as_built(asmt) -> Figure:
    fig = Figure(figsize=(10, 4.2), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    info = asmt.as_built_info
    g = info["grains"]
    rho_n = info["density_nominal"]
    a1.bar([f"G{x['grain']}" for x in g], [100 * (x["density"] / rho_n - 1) for x in g], color="C0")
    a1.axhline(0, color="k", lw=0.8)
    a1.set(ylabel="Density vs nominal (%)", title=f"As-built density (overall {100 * (info['density_ratio'] - 1):+.2f}%)")
    a1.grid(axis="y", alpha=0.3)
    a2.bar(["burn-rate factor", "propellant mass"], [100 * (info["burn_rate_factor"] - 1),
           100 * (info["propellant_mass_kg"] / asmt.nominal.propellant_mass - 1)], color=["C1", "C2"])
    a2.axhline(0, color="k", lw=0.8)
    a2.set(ylabel="Change vs nominal (%)", title=f"Temperature effect (dT = {info['dT_K']:+.0f} K) and loaded mass")
    a2.grid(axis="y", alpha=0.3)
    return fig


def compare_flights(records) -> Figure:
    """Deviation per metric for every assessed flight (grouped bars) - is the motor consistent?"""
    recs = [r for r in records if r.assessment is not None]
    fig = Figure(figsize=(10, 4.8), layout="constrained")
    ax = fig.subplots()
    if not recs:
        ax.text(0.5, 0.5, "No assessed flights yet", ha="center", va="center", transform=ax.transAxes)
        return fig
    names = [m.name for m in recs[0].assessment.metrics]
    x = np.arange(len(names))
    w = 0.8 / len(recs)
    for i, r in enumerate(recs):
        dev = [m.deviation_pct for m in r.assessment.metrics]
        ax.bar(x + i * w - 0.4 + w / 2, dev, w, label=f"{r.label} ({r.assessment.verdict})")
    tol = [m.tolerance_pct for m in recs[0].assessment.metrics]
    for xi, t in zip(x, tol):
        ax.fill_between([xi - 0.45, xi + 0.45], -t, t, color="#dfeedd", zorder=0)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xticks(x, names, rotation=15)
    ax.set_ylabel("Measured vs prediction (%)")
    ax.set_title("Flight-to-flight comparison (green = tolerance band)")
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    return fig
