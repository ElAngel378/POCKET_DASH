"""The console without a window: NgpCraft's emulator core (its own BIOS replacement). e = Emu(); e.run(60); e.w(a); e.shot()"""
import ctypes as C
import re
import sys

import kit
import numpy as np
from PIL import Image

H = (kit.EMU / "cpp" / "include" / "ngpc_core.h").read_text(encoding="utf8")
