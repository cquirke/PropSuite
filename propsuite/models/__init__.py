"""Engineering models. Each module registers itself with @register("model", ...).

A model is run(session, **params) -> ModelResult with a `params` spec in its registry
metadata. The params are assumptions with provenance (session.assumptions, group = model
name); the GUI builds the form, colours values by source and the report lists them.
"""
from . import case_structural, case_thermal, nozzle_flow, vibroacoustics  # noqa: F401
