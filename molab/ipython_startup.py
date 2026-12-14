# Molab: runs at the start of every notebook.
# Cells run on the server in Molab, where progress-bar widgets can't be drawn,
# so tqdm.notebook / tqdm.auto bars are shown as plain text bars instead
# (they keep updating even while the browser tab is closed).
import warnings as _warnings

_warnings.filterwarnings("ignore", message="IProgress not found")
try:
    import tqdm.notebook as _tqdm_notebook
    import tqdm.std as _tqdm_std

    _tqdm_notebook.tqdm = _tqdm_notebook.tqdm_notebook = _tqdm_std.tqdm
    _tqdm_notebook.trange = _tqdm_notebook.tnrange = _tqdm_std.trange
    del _tqdm_notebook, _tqdm_std
except Exception:
    pass
del _warnings


def _molab_variables():
    """The list for Molab's Variables panel: also shows functions and classes, and an
    object that can't be displayed is shown as best it can instead of breaking the list."""
    import inspect
    import json
    import types

    ip = get_ipython()  # noqa: F821 (IPython provides it)
    ns = ip.user_ns
    helpers = ns  # the panel's own helper functions live here
    try:
        helpers["_check_imported"]()
    except Exception:
        pass
    try:
        names = helpers["_jupyterlab_variableinspector_nms"].who_ls()
    except Exception:
        names = sorted(n for n in ns if not n.startswith("_") and n not in ip.user_ns_hidden)

    def call(helper, obj, default=""):
        try:
            return helpers[helper](obj)
        except Exception:
            return default

    out = []
    for name in names:
        if name not in ns:
            continue
        obj = ns[name]
        try:
            if isinstance(obj, types.ModuleType):
                continue
            if (inspect.isfunction(obj) or inspect.isclass(obj) or inspect.isbuiltin(obj)) \
                    and getattr(obj, "__module__", None) != "__main__":
                continue  # imported tools, not something written in the notebook
            if inspect.isfunction(obj) or inspect.isbuiltin(obj) or inspect.ismethod(obj):
                try:
                    sig = str(inspect.signature(obj))
                except (TypeError, ValueError):
                    sig = "(...)"
                kind, content, shape, matrix = "function", f"def {name}{sig}", "", False
            elif inspect.isclass(obj):
                bases = ", ".join(b.__name__ for b in obj.__bases__ if b is not object)
                kind, shape, matrix = "class", "", False
                content = f"class {obj.__name__}({bases})" if bases else f"class {obj.__name__}"
            else:
                kind = type(obj).__name__
                content = str(call("_jupyterlab_variableinspector_getcontentof", obj, f"<{kind} object>"))
                shape = call("_jupyterlab_variableinspector_getshapeof", obj, "")
                shape = str(shape) if shape else ""
                matrix = bool(call("_jupyterlab_variableinspector_is_matrix", obj, False))
            size = str(call("_jupyterlab_variableinspector_getsizeof", obj, ""))
            out.append({"varName": name, "varType": kind, "varSize": size, "varShape": shape,
                        "varContent": content, "isMatrix": matrix, "isWidget": False})
        except Exception:
            out.append({"varName": name, "varType": type(obj).__name__, "varSize": "", "varShape": "",
                        "varContent": "(can't be shown)", "isMatrix": False, "isWidget": False})
    return json.dumps(out, ensure_ascii=False)


# --- Faster print() ---------------------------------------------------------------------
# In Jupyter every print() is handed to the kernel's output stream one by one, which costs
# about 10 microseconds each (a plain terminal: about 1). Molab collects printed text for a
# moment and passes it on in bigger pieces: loops that print a lot run several times faster.
# Text still shows up within a twentieth of a second, and always before errors, plots,
# input() prompts and the end of the cell. Turn it off with the environment variable
# MOLAB_FAST_PRINT=0.
def _molab_fast_print():
    import os
    import sys
    import threading
    import time

    getpid = os.getpid
    if os.environ.get("MOLAB_FAST_PRINT", "1") == "0":
        return
    stdout, stderr = sys.stdout, sys.stderr
    if type(stdout).__name__ != "OutStream":  # only inside a Jupyter kernel
        return

    class FastStdout:
        """Collects writes and forwards them to the kernel's stdout in chunks. Each piece keeps
        the cell it was printed from, so output from threads still lands in the right place."""

        _molab_fast = True

        def __init__(self, target):
            self._target = target
            self._parts = []  # [parent header, [texts]] in printing order
            self._size = 0
            self._lock = threading.Lock()
            self._pid = os.getpid()
            self._var = getattr(target, "_parent_header", None)  # which cell is printing

        def write(self, text):
            if text.__class__ is not str or getpid() != self._pid:
                return self._target.write(text)  # e.g. a forked child process: no buffering
            var = self._var
            parent = var.get(None) if var is not None else None
            if parent is None:
                parent = getattr(self._target, "_parent_header_global", None)
            parts = self._parts
            if parts and parts[-1][0] is parent:
                parts[-1][1].append(text)  # list.append is atomic, no lock needed here
            else:
                with self._lock:
                    self._parts.append([parent, [text]])
            self._size += len(text)
            if self._size >= 16384:
                with self._lock:
                    self._push()
            return len(text)

        def writelines(self, lines):
            for line in lines:
                self.write(line)

        def _push(self):
            parts, self._parts, self._size = self._parts, [], 0
            var = self._var
            for parent, texts in parts:
                data = "".join(texts)
                if var is None:
                    self._target.write(data)
                    continue
                token = var.set(parent)  # write it as coming from the cell that printed it
                try:
                    self._target.write(data)
                finally:
                    var.reset(token)

        def flush(self):
            with self._lock:
                self._push()
            self._target.flush()

        def __getattr__(self, name):  # isatty, encoding, fileno, set_parent ... come from the real stream
            return getattr(self._target, name)

    class OrderedStderr:
        """Writes to stderr first pass on any waiting stdout text, so the order stays right."""

        def __init__(self, target, out):
            self._target = target
            self._out = out

        def write(self, text):
            if self._out._parts:
                with self._out._lock:
                    self._out._push()
            return self._target.write(text)

        def flush(self):
            self._out.flush()
            self._target.flush()

        def __getattr__(self, name):
            return getattr(self._target, name)

    fast = FastStdout(stdout)

    def pass_on():
        while True:
            time.sleep(0.05)
            current = sys.stdout
            if getattr(current, "_molab_fast", False) and current._parts:
                try:
                    with current._lock:
                        current._push()
                except Exception:
                    pass

    sys.stdout = fast
    sys.stderr = OrderedStderr(stderr, fast)
    threading.Thread(target=pass_on, name="molab-fast-print", daemon=True).start()


try:
    _molab_fast_print()
except Exception:  # never stop a kernel from starting
    pass
del _molab_fast_print
