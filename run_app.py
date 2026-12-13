"""Start PropSuite:   python run_app.py  [project.psproj]
(or double-click PropSuite.bat after running setup.bat once)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

if __name__ == "__main__":
    from propsuite.gui.main_window import main
    sys.exit(main())
