"""Flight-log importers. Add a new flight computer with @register("importer", name).

Status (v0):
  bno055_telemetry  VERIFIED on FLIGHT02 (custom BNO055 board / telemetry stream)
  blue_raven        column aliases only - VERIFY against a real Blue Raven CSV export
  featherweight_gps column aliases only - VERIFY against a real Featherweight tracker export
  generic           any CSV/XLSX with time + altitude columns
"""
from __future__ import annotations

import csv
import os

import numpy as np

from ..core.registry import register, registry
from .log import FlightLog


def read_table(path: str) -> tuple[list[str], dict[str, np.ndarray]]:
    """Read CSV or XLSX into {column: float array}. Non-numeric cells become NaN."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        rows = list(wb.worksheets[0].iter_rows(values_only=True))
    else:
        with open(path, newline="", encoding="utf-8-sig") as f:
            sample = f.read(4096)
            f.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
            rows = list(csv.reader(f, dialect))
    header = [str(h).strip() for h in rows[0]]
    cols: dict[str, list] = {h: [] for h in header}
    for row in rows[1:]:
        if row is None or all(c in (None, "") for c in row):
            continue
        for h, c in zip(header, row):
            try:
                cols[h].append(float(c))
            except (TypeError, ValueError):
                cols[h].append(np.nan)
    return header, {h: np.asarray(v, dtype=float) for h, v in cols.items()}


def _find(cols: dict, aliases: list[str]):
    low = {k.lower().replace(" ", "").replace("_", ""): k for k in cols}
    for a in aliases:
        key = a.lower().replace(" ", "").replace("_", "")
        if key in low:
            return cols[low[key]]
    return None


@register("importer", "bno055_telemetry", title="Team BNO055 telemetry (seq, quaternions, cal_stat)",
          verified=True, order=1)
def import_bno055(path: str, sample_rate_hz: float = 4.0) -> FlightLog:
    """Custom BNO055-based board (format of FLIGHT02).

    * No time column: time = (seq - seq0) / sample_rate_hz. 4 Hz was estimated from coast-phase
      physics on FLIGHT02 - confirm with the board firmware and edit if different.
    * ax, ay, az are BNO055 *linear* acceleration (gravity removed) in fusion mode, which has a
      fixed +/-4 g range: values pinned near 29.4 m/s^2 = 4 g - 1 g are saturated.
    """
    header, c = read_table(path)
    seq = c["seq"]
    good = ~np.isnan(seq)
    t = (seq[good] - seq[good][0]) / sample_rate_hz
    sel = lambda name: c[name][good] if name in c else None  # noqa: E731
    alt = sel("altitude_m")
    log = FlightLog(
        source="bno055_telemetry", path=path, t=t, altitude=alt - alt[0],
        accel_body=np.column_stack([sel("ax"), sel("ay"), sel("az")]), accel_is_linear=True,
        quat=np.column_stack([sel("qx"), sel("qy"), sel("qz"), sel("qw")]),
        gyro=np.column_stack([sel("gx"), sel("gy"), sel("gz")]),
        lat=sel("lat"), lon=sel("lon"), temperature=sel("temp"), state=sel("state"),
        accel_range=4 * 9.80665, raw_columns=header)
    gaps = np.diff(seq[good])
    log.notes.append(f"Time base assumed: seq counter at {sample_rate_hz:g} Hz (no timestamp column in file).")
    if np.any(gaps > 1):
        log.notes.append(f"{int(np.sum(gaps > 1))} gaps in seq (dropped packets), largest {int(gaps.max())} samples.")
    log.notes.append(f"Altitude zeroed at first sample ({alt[0]:.1f} m in file).")
    return log


ALIASES = {
    "t": ["time", "flight time", "time (s)", "t", "flighttime", "time_s", "seconds"],
    "alt": ["baro altitude", "altitude", "altitude_m", "alt", "baro alt (ft)", "altitude (m)", "agl"],
    "ax": ["accel x", "ax", "acc x", "accx"],
    "ay": ["accel y", "ay", "acc y", "accy"],
    "az": ["accel z", "az", "axial accel", "acc z", "accz", "accel axial"],
    "lat": ["lat", "latitude"],
    "lon": ["lon", "long", "longitude"],
}


def _generic(path: str, source: str, time_scale: float = 1.0, alt_scale: float = 1.0) -> FlightLog:
    header, c = read_table(path)
    t = _find(c, ALIASES["t"])
    alt = _find(c, ALIASES["alt"])
    if t is None or alt is None:
        raise ValueError(f"Could not find time/altitude columns in {header}. Add aliases in importers.py.")
    acc = [_find(c, ALIASES[k]) for k in ("ax", "ay", "az")]
    log = FlightLog(source=source, path=path, t=(t - t[0]) * time_scale, altitude=(alt - alt[0]) * alt_scale,
                    accel_body=np.column_stack(acc) if all(a is not None for a in acc) else None,
                    lat=_find(c, ALIASES["lat"]), lon=_find(c, ALIASES["lon"]), raw_columns=header)
    log.notes.append(f"Imported with column aliases ({source}); verify units and axis conventions.")
    return log


@register("importer", "blue_raven", title="Featherweight Blue Raven CSV (UNVERIFIED aliases)", order=2)
def import_blue_raven(path: str, altitude_in_feet: bool = True) -> FlightLog:
    log = _generic(path, "blue_raven", alt_scale=0.3048 if altitude_in_feet else 1.0)
    log.notes.append("Blue Raven column names are not yet verified against a real export (task for Phase 1).")
    return log


@register("importer", "featherweight_gps", title="Featherweight GPS tracker CSV (UNVERIFIED aliases)", order=3)
def import_featherweight_gps(path: str, altitude_in_feet: bool = True) -> FlightLog:
    log = _generic(path, "featherweight_gps", alt_scale=0.3048 if altitude_in_feet else 1.0)
    log.notes.append("Featherweight GPS column names are not yet verified against a real export.")
    return log


@register("importer", "generic", title="Generic CSV/XLSX (time + altitude columns)", order=9)
def import_generic(path: str) -> FlightLog:
    return _generic(path, "generic")


def detect_importer(path: str) -> str:
    header, _ = read_table(path)
    names = {h.lower() for h in header}
    if {"seq", "qw", "cal_stat"} <= names:
        return "bno055_telemetry"
    return "generic"


def import_flight(path: str, importer: str | None = None, **kwargs) -> FlightLog:
    name = importer or detect_importer(path)
    return registry.get("importer", name)(path, **kwargs)
