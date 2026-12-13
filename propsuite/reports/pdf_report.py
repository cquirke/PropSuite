"""PDF reports.  mode = "brief": verdict, scorecard, thrust comparison, key tables, assumptions.
                 mode = "extended": everything run in the session.
Assumptions are listed with their provenance colour: black = user, blue = AI, grey = placeholder.
"""
from __future__ import annotations

import datetime as _dt
import platform
import textwrap

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from .. import __version__
from ..core.assumptions import SOURCE_COLORS


def _fmt(v):
    if isinstance(v, (float, np.floating)):
        v = float(v)
        return "-" if not np.isfinite(v) else f"{v:.4g}"
    return str(v)


class _Pages:
    def __init__(self, path, title):
        self.pdf = PdfPages(path)
        self.title = title
        self.n = 0

    def _frame(self, fig, heading):
        self.n += 1
        fig.text(0.06, 0.965, heading, fontsize=14, weight="bold", color="#12355b", va="top")
        fig.text(0.06, 0.025, f"{self.title}  |  PropSuite {__version__}", fontsize=7, color="0.4")
        fig.text(0.94, 0.025, f"page {self.n}", fontsize=7, color="0.4", ha="right")

    def text_page(self, heading, blocks):
        fig = Figure(figsize=(8.5, 11))
        self._frame(fig, heading)
        y = 0.93

        def newpage():
            nonlocal fig, y
            self.pdf.savefig(fig)
            fig = Figure(figsize=(8.5, 11))
            self._frame(fig, heading + " (cont.)")
            y = 0.93
        for kind, content in blocks:
            if kind == "h":
                y -= 0.01
                fig.text(0.06, y, content, fontsize=11, weight="bold", va="top")
                y -= 0.03
            elif kind == "verdict":
                col = "#2e8b57" if content == "PASS" else ("#c0392b" if content == "FAIL" else "#b07d12")
                fig.text(0.06, y, f"Propulsion verdict: {content}", fontsize=20, weight="bold", color=col, va="top")
                y -= 0.05
            elif kind == "p":
                for line in textwrap.wrap(content, 105) or [""]:
                    fig.text(0.06, y, line, fontsize=9, va="top")
                    y -= 0.018
                y -= 0.008
            elif kind == "table":
                for k, v in content.items():
                    fig.text(0.08, y, str(k), fontsize=8.6, va="top")
                    fig.text(0.62, y, _fmt(v), fontsize=8.6, va="top", family="monospace")
                    y -= 0.0175
                    if y < 0.08:
                        newpage()
                y -= 0.01
            elif kind == "metrics":
                cols = [0.08, 0.33, 0.47, 0.61, 0.73, 0.84]
                for c, h in zip(cols, ["Metric", "Predicted", "Measured", "Deviation", "Tolerance", "Status"]):
                    fig.text(c, y, h, fontsize=8.6, weight="bold", va="top")
                y -= 0.02
                for m in content:
                    vals = [f"{m['metric']} ({m['unit']})", _fmt(m["predicted"]), _fmt(m["measured"]),
                            "-" if not np.isfinite(m["deviation_pct"]) else f"{m['deviation_pct']:+.1f}%",
                            f"+/-{m['tolerance_pct']:g}%", m["status"]]
                    for i, (c, v) in enumerate(zip(cols, vals)):
                        col = {"PASS": "#2e8b57", "FAIL": "#c0392b"}.get(v, "k") if i == 5 else "k"
                        fig.text(c, y, v, fontsize=8.4, va="top", color=col, weight="bold" if i == 5 else "normal")
                    y -= 0.018
                y -= 0.01
            elif kind == "assumptions":
                fig.text(0.08, y, "Colour key:", fontsize=8, va="top")
                for i, (src, lab) in enumerate((("user", "user input"), ("ai", "AI-proposed"), ("default", "placeholder"))):
                    fig.text(0.18 + i * 0.16, y, lab, fontsize=8, va="top", color=SOURCE_COLORS[src],
                             style="italic" if src == "default" else "normal")
                y -= 0.024
                for a in content:
                    col = SOURCE_COLORS.get(a.source, "k")
                    sty = "italic" if a.source == "default" else "normal"
                    fig.text(0.08, y, a.label[:58], fontsize=8, va="top", color=col, style=sty)
                    fig.text(0.56, y, f"{_fmt(a.value)} {a.unit}", fontsize=8, va="top", color=col, style=sty, family="monospace")
                    fig.text(0.74, y, a.source, fontsize=7.5, va="top", color=col, style=sty)
                    y -= 0.016
                    if a.rationale and a.source == "ai":
                        for line in textwrap.wrap(a.rationale, 110)[:2]:
                            fig.text(0.1, y, line, fontsize=6.8, va="top", color=col)
                            y -= 0.013
                    if y < 0.08:
                        newpage()
                y -= 0.01
            elif kind == "bullets":
                for item in content:
                    for i, line in enumerate(textwrap.wrap(str(item), 100)):
                        fig.text(0.08, y, ("- " if i == 0 else "  ") + line, fontsize=8.6, va="top")
                        y -= 0.017
                        if y < 0.08:
                            newpage()
                y -= 0.008
        self.pdf.savefig(fig)

    def figure_page(self, heading, fig_src, caption=""):
        w, h = fig_src.get_size_inches()
        fig_src.set_size_inches(10.5, 10.5 * h / w)
        self.n += 1
        fig_src.text(0.01, 0.995, heading, fontsize=9, color="#12355b", va="top", weight="bold")
        if caption:
            fig_src.text(0.01, 0.003, caption, fontsize=7, color="0.35", va="bottom")
        self.pdf.savefig(fig_src)

    def close(self):
        self.pdf.close()


def export_report(session, path, title="PropSuite report", author="", mode="extended"):
    """Write the report to PDF, or to Word when path ends in .docx."""
    from ..flight import assessment_plots as ap
    from ..flight import plots as fplots
    from ..gui_figures import fault_figure, motor_figure, trajectory_figure

    if path.lower().endswith(".docx"):
        from .docx_report import DocxPages
        P = DocxPages(path, title)
    else:
        P = _Pages(path, title)
    store = session.assumptions
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    a = session.assessment
    cover = [("p", f"{'Brief' if mode == 'brief' else 'Extended'} report   |   Author: {author or '-'}   |   {now}   |   "
                   f"PropSuite {__version__}, Python {platform.python_version()}")]
    if a is not None:
        cover += [("verdict", a.verdict), ("metrics", a.table()), ("h", "Assessment notes"), ("bullets", a.notes)]
    c = store.counts()
    cover += [("h", "Input provenance"),
              ("p", f"{c.get('user', 0)} user inputs (black), {c.get('ai', 0)} AI-proposed (blue), "
                    f"{c.get('default', 0)} placeholders (grey) still to be confirmed.")]
    if session.motor is not None and session.sim is not None:
        s = session.sim.summary()
        cover += [("h", "Motor"), ("table", {"Motor": session.motor.name, "Designation": s["designation"],
                                             "Total impulse (N s)": s["total_impulse_Ns"], "Isp (s)": s["isp_s"],
                                             "Burn time (s)": s["burn_time_s"], "Peak pressure (MPa)": s["peak_pressure_MPa"]})]
    if session.flight is not None:
        cover += [("h", "Flight log"), ("p", f"{session.flight_file.get('name', session.flight.path)} (importer {session.flight.source})")]
    P.text_page(title, cover)

    if a is not None:
        P.figure_page("Propulsion scorecard", ap.scorecard(a))
        P.figure_page("Thrust: as-flown prediction vs flight", ap.thrust_compare(a))
        if mode == "extended":
            P.figure_page("Trajectory: prediction vs flight", ap.trajectory_compare(a, session.analysis))
            P.figure_page("As-built corrections", ap.as_built(a))

    if mode == "extended":
        if session.sim is not None:
            summ = {k.replace("_", " "): v for k, v in session.sim.summary().items()}
            if session.sim_transient is not None:
                summ["transient impulse (N s)"] = session.sim_transient.impulse
                summ["transient burn time (s)"] = session.sim_transient.burn_time
            P.text_page("Motor internal ballistics", [("p", "Quasi-steady solver ported from openMotor (verified to ~1e-16); "
                                                            "transient 0D solver adds ignition rise and blow-down."),
                                                      ("table", summ), ("h", "Alerts"), ("bullets", session.sim.alerts or ["none"])])
            P.figure_page("Motor performance", motor_figure(session))
        for name, (_m, res_f, params) in session.model_results.get("_faults", {}).items():
            P.figure_page(f"Fault study: {name}", fault_figure(session.sim, res_f, name),
                          "Parameters: " + ", ".join(f"{k}={v}" for k, v in params.items()))
        if session.analysis is not None:
            an = session.analysis
            P.text_page("Flight log and data quality", [("table", {k.replace("_", " "): v for k, v in an.numbers.items()}),
                                                        ("h", "Events (s from log start)"), ("table", an.events),
                                                        ("h", "Data-quality warnings"), ("bullets", an.warnings or ["none"])])
            P.figure_page("Flight overview", fplots.overview(session.flight, an))
            P.figure_page("Drag and thrust reconstruction", fplots.drag_thrust(an, session.sim))
        if session.model_results.get("_trajectories"):
            P.figure_page("Trajectory", trajectory_figure(session))
        for name, res in session.model_results.items():
            if name.startswith("_"):
                continue
            blocks = [("table", res.table), ("h", "Method limitations / notes"), ("bullets", res.notes)]
            if res.assumption_group:
                blocks += [("h", "Assumptions used"), ("assumptions", store.in_group(res.assumption_group))]
            P.text_page(res.title, blocks)
            for i, fig in enumerate(res.figures):
                P.figure_page(f"{res.title} ({i + 1})", fig)

    groups = ["asbuilt", "criteria", "vehicle", "flightlog", "motor"] if mode == "brief" else None
    items = [x for x in store.items.values() if groups is None or x.key.split(".")[0] in groups]
    P.text_page("Appendix: assumptions and inputs", [("assumptions", items)])
    P.close()
    return path
