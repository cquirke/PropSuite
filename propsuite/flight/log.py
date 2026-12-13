"""Common in-memory format for every flight computer."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class FlightLog:
    source: str                           # importer name
    path: str
    t: np.ndarray                         # s
    altitude: np.ndarray                  # m above the first sample (baro)
    accel_body: np.ndarray | None = None  # N x 3, m/s^2 (body x, y, z = axial)
    accel_is_linear: bool = False         # True if gravity already removed (BNO055 'linear accel')
    quat: np.ndarray | None = None        # N x 4 (x, y, z, w), body -> world
    gyro: np.ndarray | None = None        # N x 3, deg/s
    lat: np.ndarray | None = None
    lon: np.ndarray | None = None
    temperature: np.ndarray | None = None
    state: np.ndarray | None = None       # logger flight-state code if present
    accel_range: float | None = None      # sensor full-scale, m/s^2 (for saturation checks)
    notes: list = field(default_factory=list)   # assumptions made while importing
    raw_columns: list = field(default_factory=list)

    @property
    def sample_rate(self) -> float:
        return 1.0 / float(np.median(np.diff(self.t)))
