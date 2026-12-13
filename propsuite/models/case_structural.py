"""Motor case pressure stress (Lame thick-wall) with temperature-dependent yield (Mechanical-style)."""
from __future__ import annotations

import numpy as np
from matplotlib.figure import Figure

from ..core.context import ModelResult
from ..core.registry import register

# 6061-T6 yield strength vs temperature (short exposure, handbook trend) - material data, cite in reports
YIELD_6061 = ([20, 100, 150, 200, 250, 300], [276, 262, 214, 138, 62, 31])

PARAMS = [
    ("case_mm", "Case wall thickness", 3.2, "mm"),
    ("liner_mm", "Liner thickness (sets case bore)", 1.5, "mm"),
    ("yield_scale", "Yield strength scale vs 6061-T6 table", 1.0, ""),
    ("design_factor", "Required safety factor on yield", 1.5, ""),
]


def lame(p, ri, ro, r):
    c = p * ri ** 2 / (ro ** 2 - ri ** 2)
    return c * (1 + ro ** 2 / r ** 2), c * (1 - ro ** 2 / r ** 2), c


@register("model", "case_structural", title="Motor case stress and safety factor", order=30, category="Structural",
          nav="Case stress", params=PARAMS)
def run(session, **p):
    motor, sim = session.motor, session.sim
    ri = max(g.diameter for g in motor.grains) / 2 + p["liner_mm"] / 1000
    ro = ri + p["case_mm"] / 1000
    p_max = float(np.max(sim.pressure))
    r = np.linspace(ri, ro, 60)
    s_h, s_r, s_a = lame(p_max, ri, ro, r)
    vm = np.sqrt(0.5 * ((s_h - s_r) ** 2 + (s_r - s_a) ** 2 + (s_a - s_h) ** 2))
    sh_t, sr_t, sa_t = lame(sim.pressure, ri, ro, ri)
    vm_t = np.sqrt(0.5 * ((sh_t - sr_t) ** 2 + (sr_t - sa_t) ** 2 + (sa_t - sh_t) ** 2))
    temp = session.model_results.get("_case_outer_temp")
    case_T = np.interp(sim.time, temp[0], temp[1] - 273.15) if temp is not None else np.full_like(sim.time, 20.0)
    sy = np.interp(case_T, *YIELD_6061) * 1e6 * p["yield_scale"]
    sf = sy / np.maximum(vm_t, 1.0)
    fig = Figure(figsize=(11, 4.8), layout="constrained")
    a1, a2 = fig.subplots(1, 2)
    th = np.linspace(0, np.pi / 2, 90)
    R, TH = np.meshgrid(r, th)
    cf = a1.contourf(R * np.cos(TH) * 1000, R * np.sin(TH) * 1000, np.tile(vm / 1e6, (len(th), 1)), levels=30, cmap="jet")
    fig.colorbar(cf, ax=a1, label="von Mises (MPa)")
    a1.set_aspect("equal")
    a1.set(title=f"Case quarter-section at peak Pc = {p_max / 1e6:.2f} MPa", xlabel="mm", ylabel="mm")
    a2.plot(sim.time, sf, "C0", label="safety factor on yield")
    a2.axhline(p["design_factor"], color="r", ls="--", label=f"required {p['design_factor']:g}")
    a2.set(xlabel="Time (s)", ylabel="SF", title="Safety factor vs time", ylim=(0, min(20, float(np.max(sf)) * 1.1)))
    a2.legend(fontsize=8)
    a2.grid(alpha=0.3)
    sf_min = float(np.min(sf))
    return ModelResult(
        "Motor case structural", [fig],
        {"Peak chamber pressure (MPa)": p_max / 1e6, "Peak von Mises at bore (MPa)": float(vm[0] / 1e6),
         "Minimum safety factor on yield": sf_min,
         "Thin-wall yield pressure (MPa)": 276e6 * p["yield_scale"] * (ro - ri) / ri / 1e6,
         "Meets design factor": "YES" if sf_min >= p["design_factor"] else "NO"},
        ["Method: Lame thick-wall cylinder, closed ends; closures, threads and retaining rings not analysed.",
         "Material data: 6061-T6 short-exposure yield vs temperature (handbook trend).",
         "Case temperature from the thermal model when it has been run, otherwise 20 C."],
        {"r": r, "vm": vm, "sf": sf}, assumption_group="case_structural")
