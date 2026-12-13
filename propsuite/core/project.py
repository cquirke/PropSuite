"""Project files (*.psproj): zip with project.json (inputs, provenance, notes; SI units) plus the
embedded flight logs and OpenRocket file, so a project is self-contained. Results are recomputed
on open (Run > Run all)."""
from __future__ import annotations

import json
import os
import tempfile
import zipfile

from .. import __version__
from .assumptions import AssumptionStore
from .context import FlightRecord, Session

FORMAT = 3


def save_project(session: Session, path: str) -> str:
    from ..motor.ric import motor_to_dict
    doc = {
        "format": FORMAT, "propsuite": __version__,
        "motor": motor_to_dict(session.motor) if session.motor is not None else None,
        "motor_name": session.motor.name if session.motor is not None else None,
        "assumptions": session.assumptions.to_list(),
        # source paths are stored as file names only: the data is embedded, and full paths leak user names/folders
        "flights": [{**f.meta(), "source_path": os.path.basename(f.source_path or "")} for f in session.flights],
        "active_flight": session.active_flight,
        "ork": {"name": session.ork_name, "simulation": session.ork_sim} if session.ork_bytes else None,
        "fault_cases": session.fault_cases, "notes": session.notes,
        "models_run": [k for k in session.model_results if not k.startswith("_")],
        "summary": session.sim.summary() if session.sim is not None else None,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(doc, indent=1, default=float))
        for f in session.flights:
            z.writestr(f"attachments/flights/{f.id}/{f.name}", f.data)
        if session.ork_bytes:
            z.writestr(f"attachments/openrocket/{session.ork_name}", session.ork_bytes)
    session.path = path
    session.dirty = False
    return path


def load_project(path: str):
    from ..motor.ric import motor_from_dict
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        doc = json.loads(z.read("project.json"))
        s = Session()
        s.assumptions = AssumptionStore.from_list(doc.get("assumptions", []))
        if doc.get("motor"):
            s.motor = motor_from_dict(doc["motor"], name=doc.get("motor_name") or "motor")
        for m in doc.get("flights", []):
            rec = FlightRecord(**{k: m.get(k, "") for k in ("id", "name", "importer", "source_path", "label")},
                               kwargs=m.get("kwargs") or {})
            key = f"attachments/flights/{rec.id}/{rec.name}"
            rec.data = z.read(key) if key in names else b""
            s.flights.append(rec)
        if doc.get("flight"):          # format 2 (single flight)
            f = doc["flight"]
            rec = FlightRecord("F1", f["name"], importer=f.get("importer", ""), kwargs=f.get("kwargs") or {},
                               label=f"F1 {f['name']}")
            key = "attachments/" + f["name"]
            rec.data = z.read(key) if key in names else b""
            s.flights.append(rec)
        s.active_flight = doc.get("active_flight") or (s.flights[0].id if s.flights else None)
        if doc.get("ork"):
            s.ork_name, s.ork_sim = doc["ork"]["name"], doc["ork"].get("simulation", "")
            key = f"attachments/openrocket/{s.ork_name}"
            if key in names:
                s.ork_bytes = z.read(key)
                from ..vehicle.openrocket import load_ork_bytes
                s.ork = load_ork_bytes(s.ork_bytes, s.ork_name)
        s.fault_cases = doc.get("fault_cases", [])
        s.notes = [n if isinstance(n, dict) else {"page": "project", "text": str(n), "source": "user", "time": ""}
                   for n in doc.get("notes", [])]
    s.path = path
    return s, doc


def flight_file_bytes(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def bytes_to_temp(name: str, data: bytes) -> str:
    d = tempfile.mkdtemp(prefix="propsuite_")
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(data)
    return p


def project_contents(session) -> dict:
    """What an imported project can contribute (for the import dialog)."""
    return {"motor": session.motor.name if session.motor is not None else None,
            "flights": [f.label or f.name for f in session.flights],
            "openrocket": f"{session.ork_name} ({session.ork_sim})" if session.ork is not None else None,
            "notes": len(session.notes),
            "inputs": sum(1 for k, a in session.assumptions.items.items()
                          if a.source != "default" and not k.startswith(("asbuilt.", "motor."))),
            "faults": len(session.fault_cases)}


def merge_project(target, source, parts, overwrite_inputs=False, source_name="project") -> list[str]:
    """Copy selected parts of `source` into `target` without removing anything from `target`.

    parts: subset of {"motor", "flights", "openrocket", "notes", "inputs", "faults"}.
    Flights get new ids in the target (F1, F2, ...) and carry their as-built inputs with them.
    Inputs (vehicle, criteria, model parameters) only fill placeholders unless overwrite_inputs=True;
    placeholders from the source never overwrite anything."""
    import dataclasses
    import re
    summary = []
    active = target.active_flight
    flight_map = {}
    if "motor" in parts and source.motor is not None:
        target.motor = source.motor
        for key, a in source.assumptions.items.items():
            if key.startswith("motor."):
                target.assumptions.items[key] = dataclasses.replace(a)
        summary.append(f"motor {source.motor.name}")
    if "flights" in parts:
        for rec in source.flights:
            new = target.add_flight(rec.name, rec.data, rec.importer, dict(rec.kwargs), rec.source_path)
            if rec.label.startswith(rec.id):
                new.label = new.id + rec.label[len(rec.id):]
            flight_map[rec.id] = new.id
        if flight_map:
            summary.append(f"{len(flight_map)} flight(s)")
        target.active_flight = active or target.active_flight
    for key, a in source.assumptions.items.items():
        m = re.match(r"asbuilt\.(F\d+)\.(.+)", key)
        if m:
            if m.group(1) in flight_map:
                new_key = f"asbuilt.{flight_map[m.group(1)]}.{m.group(2)}"
                target.assumptions.items[new_key] = dataclasses.replace(a, key=new_key)
            continue
        if key.startswith(("asbuilt.", "motor.")) or "inputs" not in parts or a.source == "default":
            continue
        mine = target.assumptions.items.get(key)
        if mine is None or mine.source == "default" or overwrite_inputs:
            target.assumptions.items[key] = dataclasses.replace(a)
    if "inputs" in parts:
        summary.append("inputs" + (" (overwrite)" if overwrite_inputs else " (placeholders filled)"))
    if "openrocket" in parts and source.ork is not None:
        target.ork, target.ork_bytes = source.ork, source.ork_bytes
        target.ork_name, target.ork_sim = source.ork_name, source.ork_sim
        summary.append(f"OpenRocket {source.ork_name}")
    if "notes" in parts and source.notes:
        for n in source.notes:
            target.notes.append({**n, "imported_from": source_name})
        summary.append(f"{len(source.notes)} note(s)")
    if "faults" in parts and source.fault_cases:
        added = [c for c in source.fault_cases if c not in target.fault_cases]
        target.fault_cases.extend(added)
        summary.append(f"{len(added)} fault case(s)")
    target.dirty = True
    return summary or ["nothing selected"]
