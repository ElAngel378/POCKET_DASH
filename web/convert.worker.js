// Turns a level (TMX) into a ROM: the project's own converter, in Python, away from the page's thread.
// in: { id, tmx }   out: { id, rom } | { id, error, details } | { ready } | { failed }
const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v0.29.3/full/';
importScripts(PYODIDE + 'pyodide.js');

const SETUP = `
import io, sys, zipfile
from pathlib import Path
KIT = Path('/kit')
with zipfile.ZipFile('/slot_kit.zip') as z:
    z.extractall(KIT)
sys.path[:0] = ['/', '/kit/tools/slot']
import slot_patch

def explain(text):
    sys.path.insert(0, '/kit/tools')
    try:
        import build
        return build.explain(text)
    except Exception:
        return None

def convert():
    """-> (ROM or None, what went wrong, the converter's output)"""
    import traceback
    log = io.StringIO()
    try:
        return slot_patch.patch_tree(KIT, '/level.tmx', True, log), None, log.getvalue()
    except (SystemExit, Exception) as e:
        known = isinstance(e, SystemExit) or type(e).__name__ == 'SlotError'
        text = str(e) if known else traceback.format_exc()
        return None, explain(text) or (str(e) if known else 'The level could not be converted (%s: %s).' % (type(e).__name__, e)), log.getvalue() + text
`;

async function file(name) {
  const r = await fetch(name);
  if (!r.ok) throw new Error(name + ': ' + r.status);
  return new Uint8Array(await r.arrayBuffer());
}

const ready = (async () => {
  const [py, kit, patch] = await Promise.all([
    loadPyodide({ indexURL: PYODIDE }).then(async p => { await p.loadPackage('pillow'); return p; }),
    file('slot_kit.zip'), file('slot_patch.py')]);
  py.FS.writeFile('/slot_kit.zip', kit);
  py.FS.writeFile('/slot_patch.py', patch);
  py.runPython(SETUP);
  return py;
})();
ready.then(() => postMessage({ ready: true }), e => postMessage({ failed: String(e) }));

let turn = Promise.resolve();
onmessage = ({ data }) => {
  turn = turn.then(async () => {
    try {
      const py = await ready;
      py.FS.writeFile('/level.tmx', data.tmx);
      const result = py.runPython('convert()');
      const [rom, error, details] = [0, 1, 2].map(i => result.get(i));
      if (!rom) { postMessage({ id: data.id, error: error.replace(/Level 'slot'|\bslot\b(?=:)/g, 'This level'), details }); return; }
      const bytes = rom.toJs();
      rom.destroy(); result.destroy();
      postMessage({ id: data.id, rom: bytes }, [bytes.buffer]);
    } catch (e) {
      postMessage({ id: data.id, error: 'The converter stopped working. Reload the page and try again.', details: String(e) });
    }
  });
};
