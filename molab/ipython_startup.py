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
