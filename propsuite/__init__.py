"""PropSuite - team propulsion workbench (version 0 concept).

Packages
--------
core       plugin registry, units, shared data structures
motor      internal ballistics (openMotor port + transient chamber model)
flight     flight-log import and post-flight analysis
models     engineering models with field visuals (nozzle flow, thermal, structural, acoustics)
vehicle    trajectory coupling (built-in 1-DOF, optional RocketPy)
assistant  AI tutor / post-flight assistant interface (provider-agnostic)
reports    PDF report export
gui        PySide6 desktop application
"""
__version__ = "0.3.0"
