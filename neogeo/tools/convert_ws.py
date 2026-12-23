"""ws/tools/convert.py as a module (this folder's converter has the same name)"""
import importlib.util
import sys
from pathlib import Path
_p = Path(__file__).resolve().parents[2] / "ws" / "tools" / "convert.py"
_s = importlib.util.spec_from_file_location(__name__, _p)
_m = importlib.util.module_from_spec(_s)
sys.modules[__name__] = _m
_s.loader.exec_module(_m)
