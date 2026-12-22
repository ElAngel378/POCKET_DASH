#!/bin/sh
# Builds .cache/pce_trace/furnace.exe: the Furnace that fur2gb builds, which also logs what the
# PC Engine chip is told ("W register value", "V channel phase" before a wave is loaded, "Z channel"
# when a note restarts it; next to fur2gb's tick and loop marks).
# fur2gb's own build is only read: the changed file is compiled apart and linked into a new exe.
set -e
REPO=$(cd "$(dirname "$0")/../.." && pwd)
FUR2GB=${FUR2GB:-$REPO/../fur2gb}
SRC=$(cd "$FUR2GB/.build/furnace-0682" && pwd)
BUILD=$(cd "$FUR2GB/.build/furnace-0682-build" && pwd)
OUT=$REPO/.cache/pce_trace
export PATH=/c/msys64/ucrt64/bin:$PATH
mkdir -p "$OUT"
{ echo '#include <stdio.h>'; echo 'FILE* fur2gbTrace();'
  sed -e 's@#include "pce.h"@#include "'"$(cygpath -m "$SRC")"'/src/engine/platform/pce.h"@' \
      -e 's@#include "../engine.h"@#include "'"$(cygpath -m "$SRC")"'/src/engine/engine.h"@' \
      -e 's@^#define rWrite(a,v) if (!skipRegisterWrites) {@&if (fur2gbTrace()) fprintf(fur2gbTrace(),"W %x %x\\n",(unsigned int)(a),(unsigned int)(v)\&0xff); @' \
      -e 's@^void DivPlatformPCE::updateWave(int ch) {@&  if (fur2gbTrace() \&\& !chan[ch].pcm) fprintf(fur2gbTrace(),"V %d %d\\n",ch,chan[ch].antiClickWavePos\&31);@' \
      -e 's@^      chan\[i\].antiClickWavePos=0;@&  if (fur2gbTrace()) fprintf(fur2gbTrace(),"Z %d\\n",i);@' \
      "$SRC/src/engine/platform/pce.cpp"; } > "$OUT/pce.cpp"
test "$(grep -c 'fprintf(fur2gbTrace' "$OUT/pce.cpp")" = 3
cd "$BUILD"
W=$(cygpath -m "$OUT")
ninja -t commands furnace.exe | grep 'platform/pce.cpp.obj ' | tr '\\' '/' |
  sed -e "s@ -MD .*@ -I$(cygpath -m "$SRC")/src/engine/platform -o $W/pce.obj -c $W/pce.cpp@" > "$OUT/cc.sh"
sh "$OUT/cc.sh"
RULE=$(sed -n 's/^build furnace.exe.*: \([A-Za-z_]*\) .*/\1/p' build.ninja)
ninja -t compdb -x "$RULE" > "$OUT/link.json"
python - "$W" <<'PY'
import json, re, sys
w = sys.argv[1]
c = next(e["command"] for e in json.load(open(w + "/link.json")) if "platform/pce.cpp.obj" in e["command"].replace("\\", "/"))
c = c.replace("\\", "/")
c = c[c.index("-mwindows") + 9:c.index(" -o furnace.exe")] + " " + " ".join(re.findall(r"\S+\.a\b|-l\S+", c[c.index(" -o furnace.exe"):].replace("libfurnace.dll.a", "")))
c = c.replace("CMakeFiles/furnace.dir/src/engine/platform/pce.cpp.obj", w + "/pce.obj")
open(w + "/link.rsp", "w").write(c)
PY
c++ -O3 -mwindows @"$W/link.rsp" -o "$W/furnace.exe"
ls -l "$OUT/furnace.exe"
