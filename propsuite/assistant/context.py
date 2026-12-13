"""Compact JSON description of the session for the AI (numbers + provenance)."""
from __future__ import annotations


def _r(v):
    try:
        return round(float(v), 4)
    except (TypeError, ValueError):
        return str(v)


def session_context(session) -> dict:
    def describe(a):
        item = {"key": a.key, "label": a.label, "value": a.value, "unit": a.unit, "source": a.source}
        if a.key.startswith("fault."):
            item["use"] = "hypothetical what-if scenario input, NOT flight data"
        return item

    stale = ("asbuilt.none.",) if session.flights else ()          # placeholders created before any flight existed
    ctx = {"assumptions": [describe(a) for a in session.assumptions.items.values() if not a.key.startswith(stale)],
           "notes": [{"page": n["page"], "source": n["source"], "text": n["text"]} for n in session.notes],
           "flights": [{"id": f.id, "file": f.name, "verdict": f.assessment.verdict if f.assessment else None}
                       for f in session.flights]}
    if session.ork is not None:
        ctx["openrocket"] = {"file": session.ork_name, "simulation": session.ork_sim,
                             "rocket": session.ork.name, "geometry": {k: v for k, v in session.ork.geometry.items()
                                                                       if k != "components"}}
    if session.sim is not None:
        ctx["motor"] = {"name": session.motor.name, "grains": len(session.motor.grains),
                        **{k: _r(v) for k, v in session.sim.summary().items()}, "alerts": session.sim.alerts}
    if session.analysis is not None:
        ctx["flight"] = {"numbers": {k: _r(v) for k, v in session.analysis.numbers.items()},
                         "events_s": {k: _r(v) for k, v in session.analysis.events.items()},
                         "warnings": session.analysis.warnings}
    if session.assessment is not None:
        a = session.assessment
        ctx["assessment"] = {"verdict": a.verdict, "metrics": [{k: _r(v) for k, v in m.items()} for m in a.table()],
                             "notes": a.notes, "as_built": {k: _r(v) for k, v in a.as_built_info.items() if k != "grains"}}
    for name, res in session.model_results.items():
        if not name.startswith("_"):
            ctx[name] = {k: _r(v) for k, v in res.table.items()}
    return ctx


def key_facts(session) -> list[str]:
    """Plain-English statements of the key results. Small local models misread signs and units in raw JSON,
    so every comparison is spelled out (higher/lower, PASS/FAIL) and the AI is told to quote these."""
    facts = []
    if session.sim is not None:
        summary = session.sim.summary()
        facts.append("Motor prediction (" + session.motor.name + "): " + ", ".join(f"{k} = {_r(v)}" for k, v in summary.items()))
    if session.ork is not None:
        facts.append(f"OpenRocket file {session.ork_name}, simulation '{session.ork_sim}'.")
    if session.assessment is not None:
        a = session.assessment
        record = session.flight_record() if hasattr(session, "flight_record") else None
        facts.append(f"Assessment of {record.label if record else 'the active flight'}: overall verdict {a.verdict}.")
        if record is not None:
            def value(name):
                item = session.assumptions.items.get(f"asbuilt.{record.id}.{name}")
                return (item.value, item.source) if item is not None else (None, None)
            temp, temp_src = value("propellant_temp_C")
            ref, _ = value("reference_temp_C")
            if temp is not None:
                facts.append(f"Propellant temperature for this flight: {temp} C ({temp_src}); burn-rate reference "
                             f"temperature {ref} C. " + ("No temperature correction was applied because they are equal."
                                                         if temp == ref else ""))
        for m in a.metrics:
            if m.predicted is None or m.measured is None:
                continue
            dev = getattr(m, "deviation_pct", None)
            status = getattr(m, "status", "")
            if dev is None or status == "N/A":
                continue
            direction = "HIGHER" if dev > 0 else "LOWER"
            facts.append(f"{m.name}: predicted {_r(m.predicted)} {m.unit}, measured {_r(m.measured)} {m.unit}; "
                         f"the flight value is {abs(dev):.1f}% {direction} than predicted; tolerance +/-{m.tolerance_pct:g}%; {status}.")
        facts += [f"Assessment note: {n}" for n in a.notes]
    if session.fault_cases:
        facts.append("Fault what-if cases (" + ", ".join(c.get("name", "?") for c in session.fault_cases) + ") and all "
                     "'fault.*' inputs are hypothetical scenarios, not measurements from any flight.")
    placeholders = [x.label for x in session.assumptions.items.values() if x.source == "default"]
    if placeholders:
        facts.append(f"{len(placeholders)} inputs are still placeholders (unconfirmed), e.g. " + "; ".join(placeholders[:8]) + ".")
    return facts
