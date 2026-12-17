"""What the level conversion worked out, kept in temp/cache by what went into it: a level that did not
change is not converted again, and those that did are converted at the same time, one a processor.

    run_all("name", tool_key("level_objects", files...), [(key, function, arguments), ...])

A result goes by the contents of the tools it comes from (with the tools they import), of the files
they read and of the job's own key, so nothing has to be thrown away by hand (build.bat --clean does).
"""
import contextlib
import hashlib
import io
import os
import pickle
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
DIR = ROOT / "temp" / "cache"
KEEP_DAYS = 30
ENVIRONMENT = ("DMG_DECO", "BG_STREAM_SLOTS")       # (what the tools can be told for tests)


def digest(*parts):
    h = hashlib.sha1()
    for p in parts:
        p = p.encode() if isinstance(p, str) else p
        h.update(b"%d:" % len(p))
        h.update(p)
    return h.hexdigest()


def imported(name, seen=None):
    """The tool and every tool it imports, at the top or in a function"""
    seen = {} if seen is None else seen
    path = TOOLS / (name + ".py")
    if name in seen or not path.exists():
        return seen
    text = seen[name] = path.read_text(encoding="utf-8")
    for a, b in re.findall(r"^\s*(?:from\s+(\w+)\s+import|import\s+([\w ,]+))", text, re.M):
        for n in [a] if a else [w.split()[0] for w in b.split(",") if w.strip()]:
            imported(n, seen)
    return seen


def tool_key(tool, files):
    """The key of everything a job reads that is not its own"""
    parts = [sys.version]
    for name, text in sorted(imported(tool).items()):
        parts += [name, text]
    for f in sorted(Path(f) for f in files):
        parts += [f.relative_to(ROOT).as_posix(), f.read_bytes() if f.exists() else b"-"]
    return digest(*parts, *(os.environ.get(v, "") for v in ENVIRONMENT))


def _run(job):
    """-> (result, what it printed, its SystemExit's message)"""
    function, arguments = job
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            return function(*arguments), out.getvalue(), None
        except SystemExit as e:
            return None, out.getvalue(), str(e)


def load(path):
    try:
        data = pickle.loads(path.read_bytes())
        os.utime(path)          # (used: not old)
        return data
    except Exception:           # none, or half written
        return None


def store(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".%d" % os.getpid())
    part.write_bytes(data)
    os.replace(part, path)


def clean():
    """Drops what no build used for KEEP_DAYS"""
    old = time.time() - KEEP_DAYS * 86400
    for f in DIR.rglob("*"):
        with contextlib.suppress(OSError):
            if f.is_file() and f.stat().st_mtime < old:
                f.unlink()


def run_all(kind, tools, jobs):
    """jobs: [(key, function, arguments)] -> their results in order, printing what each printed"""
    paths = [DIR / kind / digest(tools, key) for key, _, _ in jobs]
    done = [load(p) for p in paths]
    todo = [i for i, d in enumerate(done) if d is None]
    work = [jobs[i][1:] for i in todo]
    results = None
    if len(todo) > 1:
        with contextlib.suppress(OSError, ImportError):      # (a system without them: one after the other)
            # (Windows waits for at most 61 processes)
            with ProcessPoolExecutor(min(len(todo), os.cpu_count() or 1, 61)) as pool:
                results = list(pool.map(_run, work))
    if results is None:
        results = [_run(w) for w in work]
    for i, r in zip(todo, results):
        done[i] = r
        if r[2] is None:
            store(paths[i], pickle.dumps(r))
    for _, text, error in done:
        print(text, end="")
        if error is not None:
            raise SystemExit(error)
    return [r for r, _, _ in done]
