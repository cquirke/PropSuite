"""Standard flight-analysis figures (used by the GUI and the report)."""
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import Figure

from ..core.units import G0


def _shade_sat(ax, an):
    """Shade each contiguous run of saturated accelerometer samples."""
    if not an.saturated.any():
        return
    idx = np.where(an.saturated)[0]
    runs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
    dt = float(np.median(np.diff(an.t)))
    for j, run in enumerate(runs):
        ax.axvspan(an.t[run[0]] - dt / 2, an.t[run[-1]] + dt / 2, color="red", alpha=0.15,
                   label="accel saturated" if j == 0 else None)


def overview(log, an) -> Figure:
    fig = Figure(figsize=(10, 7), layout="constrained")
    axs = fig.subplots(3, 1, sharex=True)
    axs[0].plot(log.t, log.altitude, ".", ms=3, color="0.6", label="baro (raw)")
    axs[0].plot(an.t, an.h, "C0", lw=1.6, label="Kalman / RTS smoothed")
    axs[0].set_ylabel("Altitude AGL (m)")
    axs[1].plot(an.t, an.v, "C1", lw=1.5)
    axs[1].set_ylabel("Vertical velocity (m/s)")
    if an.a_axial is not None:
        axs[2].plot(an.t, an.a_axial / G0, "C2", lw=1.0, label="axial (body z)")
    if an.a_vert is not None:
        axs[2].plot(an.t, an.a_vert / G0, "C3", lw=1.0, alpha=0.7, label="vertical (world)")
    axs[2].set_ylabel("Kinematic accel (g)")
    axs[2].set_xlabel("Time from log start (s)")
    for ax in axs:
        ax.grid(alpha=0.3)
        _shade_sat(ax, an)
        for name, tt in an.events.items():
            if name not in ("log start", "log end"):
                ax.axvline(tt, color="k", lw=0.7, ls="--", alpha=0.5)
    for name, tt in an.events.items():
        if name not in ("log start", "log end"):
            axs[0].text(tt, axs[0].get_ylim()[1] * 0.97, " " + name, rotation=90, va="top", fontsize=7)
    axs[0].legend(fontsize=8, loc="center right")
    axs[2].legend(fontsize=8, loc="upper right")
    fig.suptitle("Flight overview")
    return fig


def attitude(log, an) -> Figure:
    fig = Figure(figsize=(10, 4.2), layout="constrained")
    axs = fig.subplots(1, 2)
    if an.tilt_deg is not None:
        axs[0].plot(an.t, an.tilt_deg, "C4")
        axs[0].set(xlabel="Time (s)", ylabel="Tilt from vertical (deg)", title="Attitude")
    if log.gyro is not None:
        axs[1].plot(log.t, log.gyro[:, 2], "C5", lw=0.8, label="roll rate (gz)")
        axs[1].plot(log.t, log.gyro[:, 0], "C6", lw=0.6, alpha=0.6, label="gx")
        axs[1].plot(log.t, log.gyro[:, 1], "C7", lw=0.6, alpha=0.6, label="gy")
        axs[1].set(xlabel="Time (s)", ylabel="Rate (deg/s)", title="Body rates")
        axs[1].legend(fontsize=8)
    for ax in axs:
        ax.grid(alpha=0.3)
        _shade_sat(ax, an)
    return fig


def ground_track(log, an) -> Figure:
    fig = Figure(figsize=(5.5, 5), layout="constrained")
    ax = fig.subplots()
    if log.lat is not None:
        ok = np.isfinite(log.lat) & (np.abs(log.lat) > 0.1)
        lat0, lon0 = log.lat[ok][0], log.lon[ok][0]
        x = (log.lon[ok] - lon0) * 111320 * np.cos(np.radians(lat0))
        y = (log.lat[ok] - lat0) * 110540
        sc = ax.scatter(x, y, c=an.h[ok], s=8, cmap="viridis")
        fig.colorbar(sc, ax=ax, label="Altitude (m)")
        ax.plot(x[0], y[0], "g^", ms=10, label="pad")
        ax.plot(x[-1], y[-1], "rv", ms=10, label="last fix")
        ax.legend(fontsize=8)
    ax.set(xlabel="East (m)", ylabel="North (m)", title="GPS ground track")
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(alpha=0.3)
    return fig


def drag_thrust(an, motor_sim=None) -> Figure:
    fig = Figure(figsize=(10, 4.2), layout="constrained")
    axs = fig.subplots(1, 2)
    if an.drag:
        axs[0].plot(an.drag["mach"], an.drag["cd"], "o", ms=4, color="C0")
        axs[0].axhline(np.median(an.drag["cd"]), color="C3", ls="--", label=f"median {np.median(an.drag['cd']):.2f}")
        axs[0].set(xlabel="Mach", ylabel="C_D (coast)", title="Drag from coast phase")
        axs[0].legend(fontsize=8)
    if an.thrust:
        th = an.thrust
        axs[1].plot(th["t"], th["force"], "o-", ms=3, label="reconstructed from IMU")
        if th["saturated"].any():
            axs[1].plot(th["t"][th["saturated"]], th["force"][th["saturated"]], "rx",
                        label="saturated (lower bound)")
    if motor_sim is not None:
        axs[1].plot(motor_sim.time, motor_sim.force, "k--", lw=1.2, label="motor simulation")
    axs[1].set(xlabel="Time from liftoff (s)", ylabel="Thrust (N)", title="Thrust reconstruction")
    axs[1].legend(fontsize=8)
    for ax in axs:
        ax.grid(alpha=0.3)
    return fig


def compare_logs(records) -> Figure:
    """Altitude and velocity of every analysed flight, aligned at liftoff."""
    fig = Figure(figsize=(10, 4.4), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    for r in records:
        an = r.analysis
        t0 = an.events.get("liftoff (climb start)", 0.0)
        m = an.t >= t0 - 1
        a1.plot(an.t[m] - t0, an.h[m], lw=1.4, label=r.label)
        a2.plot(an.t[m] - t0, an.v[m], lw=1.2, label=r.label)
    a1.set(xlabel="Time from liftoff (s)", ylabel="Altitude AGL (m)", title="All flights: altitude")
    a2.set(xlabel="Time from liftoff (s)", ylabel="Vertical velocity (m/s)", title="All flights: velocity")
    for ax in (a1, a2):
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    return fig
