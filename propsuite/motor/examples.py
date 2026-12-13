"""Example motors shipped with PropSuite."""
from __future__ import annotations

from .grains import BatesGrain
from .motor import Motor, SimConfig
from .nozzle import Nozzle
from .propellant import Propellant, PropellantTab


def m1845_motor(timestep: float = 0.01) -> Motor:
    """AeroTech M1845-class reload modelled from the team's 2025 MLX inputs.

    Exit diameter (44.7 mm) is an assumption: not given in the MLX.
    Nozzle efficiency 0.937 was fitted so total impulse matches the certified 8307 N s.
    """
    a_mpa, n = 0.00423, 0.41
    prop = Propellant("M1845 (MLX inputs)", 1702.6,
                      [PropellantTab(a=a_mpa / 1e6 ** n, n=n, k=1.203, t=3184.0, m=8314.0 / 319.7)])
    grains = [BatesGrain(diameter=0.085, length=0.150, core_diameter=0.028575) for _ in range(3)]
    nozzle = Nozzle(throat=0.0214376, exit=0.0446757, efficiency=0.937, div_angle=14.75, conv_angle=45.0)
    return Motor(prop, grains, nozzle, SimConfig(timestep=timestep), name="M1845")
