"""openMotor 0.6.2 motorlib (GPL-3.0, (c) Andrew Reilley and contributors), bundled unmodified
except that the Cython perimeter routine is replaced by an equivalent NumPy implementation
(mathlib/_find_perimeter_cy.py). See LICENSE_openMotor_GPL3.txt.

Use:  from propsuite.vendor.openmotor import motorlib
"""
import os
import sys
import warnings

# openMotor's nozzle exit-pressure solver probes invalid ratios on its way to the root; harmless
warnings.filterwarnings("ignore", category=RuntimeWarning, module=r"motorlib\.nozzle")
warnings.filterwarnings("ignore", message="The iteration is not making good progress")

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)          # motorlib does `import mathlib`

import motorlib  # noqa: E402
import motorlib.motor  # noqa: E402,F401
import motorlib.grains  # noqa: E402,F401

OPENMOTOR_VERSION = "0.6.2"
__all__ = ["motorlib", "OPENMOTOR_VERSION"]
