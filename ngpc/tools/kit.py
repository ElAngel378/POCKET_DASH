"""Where NgpCraft's assembler and emulator are: https://github.com/Tixul/NgpCraft_Toolchain, .../Ngpcraft_emulator ($NGPC: the folder with both)"""
import os
import sys
from pathlib import Path
KIT = Path(os.environ.get("NGPC", "C:/msys64/opt/ngpc"))
sys.path.insert(0, str(KIT / "toolchain" / "toolchain" / "v2" / "src"))
EMU = KIT / "emulator"
