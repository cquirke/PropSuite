"""Figures shared by the GUI and the report (kept Qt-free so reports work headless)."""
from __future__ import annotations

import numpy as np
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Rectangle


def motor_figure(session) -> Figure:
    sim, tr, motor = session.sim, session.sim_transient, session.motor
    fig = Figure(figsize=(11, 7), layout="constrained")
    gs = fig.add_gridspec(2, 3)
    a1 = fig.add_subplot(gs[0, :2])
    a2 = fig.add_subplot(gs[1, :2])
    a3 = fig.add_subplot(gs[0, 2])
    a4 = fig.add_subplot(gs[1, 2])
    a1.plot(sim.time, sim.force, lw=2, label=sim.label)
    a2.plot(sim.time, sim.pressure / 1e6, lw=2, label=sim.label)
    if tr is not None:
        a1.plot(tr.time, tr.force, "--", lw=1.5, label=tr.label)
        a2.plot(tr.time, tr.pressure / 1e6, "--", lw=1.5, label=tr.label)
    a1.set(ylabel="Thrust (N)", title=f"{motor.name}: {sim.designation}, I = {sim.impulse:.0f} N s, Isp = {sim.isp:.1f} s")
    a2.set(xlabel="Time (s)", ylabel="Chamber pressure (MPa)")
    a1.legend(fontsize=8)
    a3.plot(sim.time, sim.kn, "C2")
    a3.set(xlabel="Time (s)", ylabel="Kn", title="Burn area / throat area")
    for ax in (a1, a2, a3):
        ax.grid(alpha=0.3)
    # grain cross-section (openMotor face image for any grain type) + side view of the stack
    g = motor.grains[0]
    try:
        img = g.face_image(201)
        a4.imshow(np.ma.filled(img.astype(float), np.nan), cmap="copper_r", extent=(-1, 1, -1, 1), origin="lower",
                  vmin=0, vmax=1.4)
    except Exception:
        pass
    x0 = 1.35
    total = sum(gr.length for gr in motor.grains)
    zc = -1.0
    for gr in motor.grains:
        h = 2.0 * gr.length / total * 0.97
        a4.add_patch(Rectangle((x0, zc), 1.0 * gr.diameter / g.diameter, h, facecolor="#e8c39e", edgecolor="k"))
        core = gr.core_diameter
        if core:
            w = core / g.diameter
            a4.add_patch(Rectangle((x0 + (1.0 * gr.diameter / g.diameter - w) / 2, zc), w, h, facecolor="white", edgecolor="k"))
        zc += 2.0 * gr.length / total
    a4.text(0, -1.18, "cross-section", ha="center", fontsize=8)
    a4.text(x0 + 0.5, -1.18, "stack (fwd at top)", ha="center", fontsize=8)
    a4.set_xlim(-1.1, x0 + 1.15)
    a4.set_ylim(-1.3, 1.1)
    a4.set_aspect("equal")
    kinds = sorted({gr.type for gr in motor.grains})
    a4.set_title(f"{len(motor.grains)} grain(s): {', '.join(kinds)}")
    a4.axis("off")
    return fig


def trajectory_figure(session) -> Figure:
    trajs = session.model_results.get("_trajectories", [])
    fig = Figure(figsize=(11, 4.5), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    for tr in trajs:
        a1.plot(tr.t, tr.h, label=tr.label)
        a2.plot(tr.t, tr.v, label=tr.label)
    if session.ork is not None:
        so = session.ork.simulation(session.ork_sim)
        if so is not None and so.has_data:
            t_or, h_or = so.col("Time"), so.col("Altitude")
            m = t_or <= t_or[int(np.nanargmax(h_or))] + 3
            a1.plot(t_or[m], h_or[m], "C2--", lw=1.6, label=f"OpenRocket: {so.name.strip()}")
            a2.plot(t_or[m], so.col("Vertical velocity")[m], "C2--", lw=1.6, label=f"OpenRocket: {so.name.strip()}")
    an = session.analysis
    if an is not None:
        t_lo = an.events.get("liftoff (climb start)", 0.0)
        m = an.t <= an.events["apogee"] + 2
        a1.plot(an.t[m] - t_lo, an.h[m], "k.", ms=3, label="flight log (Kalman)")
        a2.plot(an.t[m] - t_lo, an.v[m], "k.", ms=3, label="flight log (Kalman)")
    a1.set(xlabel="Time from liftoff (s)", ylabel="Altitude AGL (m)", title="Predicted vs measured altitude")
    a2.set(xlabel="Time from liftoff (s)", ylabel="Velocity (m/s)", title="Velocity")
    for ax in (a1, a2):
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    return fig


def fault_figure(nominal, faulty, name) -> Figure:
    fig = Figure(figsize=(11, 4.2), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    a1.plot(nominal.time, nominal.force, "k", lw=2, label="nominal")
    a1.plot(faulty.time, faulty.force, "C3", lw=1.6, label=name)
    a2.plot(nominal.time, nominal.pressure / 1e6, "k", lw=2, label="nominal")
    a2.plot(faulty.time, faulty.pressure / 1e6, "C3", lw=1.6, label=name)
    a1.set(xlabel="Time (s)", ylabel="Thrust (N)",
           title=f"Impulse {nominal.impulse:.0f} -> {faulty.impulse:.0f} N s ({100 * (faulty.impulse / nominal.impulse - 1):+.1f}%)")
    a2.set(xlabel="Time (s)", ylabel="Pc (MPa)",
           title=f"Peak Pc {nominal.pressure.max() / 1e6:.2f} -> {faulty.pressure.max() / 1e6:.2f} MPa")
    for ax in (a1, a2):
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    return fig
