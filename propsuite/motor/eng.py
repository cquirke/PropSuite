"""RASP .eng thrust curves (certified / manufacturer curves) as a prediction source."""
from __future__ import annotations

import numpy as np

from .motor import SimResult


def load_eng(path: str) -> SimResult:
    """Return a SimResult holding the curve (time, force) and propellant mass from the header."""
    rows, header = [], None
    for line in open(path, encoding="utf8", errors="ignore"):
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        parts = line.split()
        if header is None:
            header = parts          # name dia(mm) len(mm) delays prop_mass(kg) total_mass(kg) mfr
            continue
        rows.append((float(parts[0]), float(parts[1])))
    t = np.array([0.0] + [r[0] for r in rows])
    f = np.array([0.0] + [r[1] for r in rows])
    prop = float(header[4]) if header and len(header) > 4 else 0.0
    z = np.zeros((len(t), 1))
    mass = np.tile([[prop]], (len(t), 1))
    res = SimResult(t, z[:, 0], z[:, 0], f, z[:, 0], z[:, 0], mass, z, z, z, z, [],
                    label=f"certified curve {header[0] if header else ''}")
    res.meta = {"name": header[0] if header else "", "diameter_mm": float(header[1]) if header else 0.0,
                "length_mm": float(header[2]) if header else 0.0, "total_mass_kg": float(header[5]) if header else 0.0}
    return res
