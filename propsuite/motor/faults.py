"""Fault / anomaly models for post-flight "what if" studies.

Each fault takes a nominal Motor and returns a modified copy. Register new ones
with @register("fault", name, title=..., params=[...]).  The AI assistant (Phase 5)
will call these as tools, so every fault is deterministic, physics-based code.
"""
from __future__ import annotations

import copy
import math

from ..core.registry import register


def _copy(motor):
    return copy.deepcopy(motor)


@register("fault", "propellant_temperature", title="Cold / hot motor (burn-rate temperature sensitivity)", order=1,
          params=[("delta_T_C", "Propellant temperature minus reference", -30.0, "C"),
                  ("sigma_p", "Temperature sensitivity sigma_p", 0.002, "1/K")])
def propellant_temperature(motor, delta_T_C=-30.0, sigma_p=0.002):
    """a' = a exp(sigma_p dT). sigma_p ~0.1-0.3 %/K for AP composites (assumed default 0.2 %/K)."""
    m = _copy(motor)
    for tab in m.propellant.tabs:
        tab.a *= math.exp(sigma_p * delta_T_C)
    return m


@register("fault", "grain_crack", title="Grain crack (extra burning surface)", order=2,
          params=[("grain_index", "Grain number (1 = forward)", 1, ""),
                  ("crack_depth_mm", "Crack depth", 15.0, "mm"),
                  ("crack_length_mm", "Crack length", 100.0, "mm"),
                  ("opens_at_web_fraction", "Opens at fraction of web burned", 0.0, "")])
def grain_crack(motor, grain_index=3, crack_depth_mm=15.0, crack_length_mm=100.0, opens_at_web_fraction=0.0):
    m = _copy(motor)
    i = int(grain_index) - 1
    g = m.grains[i]
    m.grains[i] = g.with_extra_area(2 * crack_depth_mm / 1000 * crack_length_mm / 1000, opens_at_web_fraction * g.wall_web)
    return m


@register("fault", "liner_debond", title="Liner debond (outer surface burning)", order=3,
          params=[("grain_index", "Grain number (1 = forward)", 1, ""),
                  ("fraction_of_length", "Debonded fraction of grain length", 0.3, "")])
def liner_debond(motor, grain_index=2, fraction_of_length=0.3):
    m = _copy(motor)
    i = int(grain_index) - 1
    g = m.grains[i]
    m.grains[i] = g.with_extra_area(math.pi * g.diameter * g.length * fraction_of_length, 0.0)
    return m


@register("fault", "throat_erosion", title="Nozzle throat erosion", order=4,
          params=[("erosion_coeff", "Erosion coefficient", 5e-11, "m/(s Pa)")])
def throat_erosion(motor, erosion_coeff=5e-11):
    m = _copy(motor)
    m.nozzle.erosion_coeff = erosion_coeff
    return m


@register("fault", "slag_buildup", title="Slag deposition in throat", order=5,
          params=[("slag_coeff", "Slag coefficient", 1500.0, "(m Pa)/s")])
def slag_buildup(motor, slag_coeff=1500.0):
    m = _copy(motor)
    m.nozzle.slag_coeff = slag_coeff
    return m


@register("fault", "throat_obstruction", title="Partial throat obstruction (debris)", order=6,
          params=[("area_blocked_pct", "Throat area blocked", 15.0, "%")])
def throat_obstruction(motor, area_blocked_pct=15.0):
    m = _copy(motor)
    m.nozzle.throat *= math.sqrt(1 - area_blocked_pct / 100)
    return m


@register("fault", "nozzle_efficiency", title="Degraded nozzle / combustion efficiency", order=7,
          params=[("efficiency", "Nozzle efficiency", 0.85, "")])
def nozzle_efficiency(motor, efficiency=0.85):
    m = _copy(motor)
    m.nozzle.efficiency = efficiency
    return m
