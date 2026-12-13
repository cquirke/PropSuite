"""Thermochemistry through NASA CEA (RocketCEA, optional).

Generates propellant combustion properties (T, M, k, c*) from composition so
tabs are not typed in by hand. Composite propellants are defined with CEA
reactant cards; add new formulations to FORMULATIONS.
"""
from __future__ import annotations

FORMULATIONS = {
    # name: (label, CEA card)
    "AP/HTPB/Al 70/14/16": """
oxid NH4CLO4(I) wt%=70.0 t(k)=298.15
fuel HTPB C 7.3165 H 10.3360 O 0.1063 wt%=14.0
h,cal=1200.0 t(k)=298.15 rho=0.9220
fuel AL(cr) AL 1.0 wt%=16.0
h,cal=0.0 t(k)=298.15 rho=2.7
""",
    "AP/HTPB 80/20 (non-aluminized)": """
oxid NH4CLO4(I) wt%=80.0 t(k)=298.15
fuel HTPB C 7.3165 H 10.3360 O 0.1063 wt%=20.0
h,cal=1200.0 t(k)=298.15 rho=0.9220
""",
}
_registered: set[str] = set()


def cea_available() -> bool:
    try:
        import rocketcea  # noqa: F401
        return True
    except Exception:
        return False


def cea_properties(formulation: str, pc_mpa: float, eps: float = 4.0) -> dict:
    """Chamber properties for a formulation in FORMULATIONS at chamber pressure pc_mpa."""
    from rocketcea.cea_obj import add_new_propellant
    from rocketcea.cea_obj_w_units import CEA_Obj

    key = "PS_" + "".join(ch for ch in formulation if ch.isalnum())[:20]
    if key not in _registered:
        add_new_propellant(key, FORMULATIONS[formulation])
        _registered.add(key)
    obj = CEA_Obj(propName=key, pressure_units="MPa", temperature_units="K", cstar_units="m/s",
                  isp_units="sec")
    mw, gamma = obj.get_Chamber_MolWt_gamma(Pc=pc_mpa, eps=eps)
    return {"T_K": float(obj.get_Tcomb(Pc=pc_mpa)), "M_g_mol": float(mw), "k": float(gamma),
            "cstar_m_s": float(obj.get_Cstar(Pc=pc_mpa)), "isp_vac_s": float(obj.get_Isp(Pc=pc_mpa, eps=eps))}


def propellant_tabs_from_cea(formulation: str, a_si: float, n: float, pressures_mpa=(1, 3, 5, 7, 10)):
    """Build openMotor-style tabs (one per pressure band) from CEA."""
    from .propellant import PropellantTab
    tabs = []
    edges = [0.0] + [(p1 + p2) / 2 for p1, p2 in zip(pressures_mpa[:-1], pressures_mpa[1:])] + [70.0]
    for p, lo, hi in zip(pressures_mpa, edges[:-1], edges[1:]):
        c = cea_properties(formulation, p)
        tabs.append(PropellantTab(a=a_si, n=n, k=c["k"], t=c["T_K"], m=c["M_g_mol"],
                                  min_pressure=lo * 1e6, max_pressure=hi * 1e6))
    return tabs
