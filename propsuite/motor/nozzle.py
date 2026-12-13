"""Nozzle - port of openMotor motorlib/nozzle.py.  [Eq. 14-19]"""
from __future__ import annotations

import math
from dataclasses import dataclass

from scipy.optimize import brentq

from .grains import circle_area


def e_ratio_from_p_ratio(k: float, p_ratio: float) -> float:
    """A_t/A_e as a function of P_e/P_c  [Eq. 14]"""
    return (((k + 1) / 2) ** (1 / (k - 1)) * p_ratio ** (1 / k)
            * (((k + 1) / (k - 1)) * (1 - p_ratio ** ((k - 1) / k))) ** 0.5)


@dataclass
class Nozzle:
    throat: float                 # m
    exit: float                   # m
    efficiency: float = 1.0
    div_angle: float = 15.0       # deg
    conv_angle: float = 45.0      # deg
    throat_length: float = 0.0    # m
    slag_coeff: float = 0.0       # (m*Pa)/s
    erosion_coeff: float = 0.0    # m/(s*Pa)

    def to_dict(self) -> dict:
        return {"throat": self.throat, "exit": self.exit, "efficiency": self.efficiency, "divAngle": self.div_angle,
                "convAngle": self.conv_angle, "throatLength": self.throat_length, "slagCoeff": self.slag_coeff,
                "erosionCoeff": self.erosion_coeff}

    def expansion_ratio(self) -> float:
        return (self.exit / self.throat) ** 2

    def throat_area(self, d_throat: float = 0.0) -> float:
        return circle_area(self.throat + d_throat)

    def exit_area(self) -> float:
        return circle_area(self.exit)

    def exit_pressure(self, k: float, p_chamber: float) -> float:
        """Supersonic root of A_t/A_e = f(P_e/P_c)  [Eq. 15]

        openMotor uses scipy.fsolve from P_e = 0; bracketing the supersonic branch
        returns the same root and cannot converge to the subsonic one.
        """
        eps = self.expansion_ratio()
        if eps <= 1.0 or p_chamber <= 0:
            return p_chamber
        p_crit = (2 / (k + 1)) ** (k / (k - 1))
        ratio = brentq(lambda pr: 1 / eps - e_ratio_from_p_ratio(k, pr), 1e-12, p_crit, xtol=1e-15, rtol=1e-14)
        return ratio * p_chamber

    def divergence_loss(self) -> float:
        """[Eq. 18a]"""
        return (1 + math.cos(math.radians(self.div_angle))) / 2

    def throat_loss(self, d_throat: float = 0.0) -> float:
        """[Eq. 18b]"""
        aspect = self.throat_length / (self.throat + d_throat)
        return 0.95 if aspect > 0.45 else 0.99 - 0.0333 * aspect

    @staticmethod
    def skin_loss() -> float:
        """[Eq. 18c]"""
        return 0.99
