"""Molab's own pages inside the server: version, "what's new" and the Update button.

    /molab/about          the Updates and Settings page (opened from the Molab menu)
    POST /molab/settings  changes a setting (e.g. "also save notebooks as .py files")
    /molab/gpu            GPU use, memory and temperature for the top-bar GPU meter
    /molab/version        {"version": ..., "latest": ...} as JSON
    POST /molab/update    asks Molab to update: the server stops, the launcher (the black
                          window) installs the new version and starts Molab again
Also: MolabContentsManager (opens package code for Jump to definition, read-only) and a
start-up check that the Python language server (pylsp) works.
"""
import asyncio
import html
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from jupyter_server.base.handlers import JupyterHandler
from jupyter_server.services.contents.largefilemanager import AsyncLargeFileManager
from jupyter_server.utils import url_path_join
from tornado import web
from tornado.ioloop import IOLoop

ENGINE = Path(__file__).resolve().parents[1]          # Molab/molab
sys.path.insert(0, str(ENGINE))
import molab as launcher  # noqa: E402  (the installer/launcher: version + update helpers)

try:
    from jupyterlab.handlers.announcements import CheckForUpdateABC
except ImportError:  # pragma: no cover
    CheckForUpdateABC = object


SETTINGS_FILE = launcher.STATE / "settings.json"
DEFAULTS = {"py_copy": True}
PY_MARK = "# Saved by Molab from "


def load_settings() -> dict:
    try:
        return {**DEFAULTS, **json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(values: dict) -> dict:
    settings = {**load_settings(), **{k: v for k, v in values.items() if k in DEFAULTS}}
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return settings


def notebook_to_py(nb: dict, name: str) -> str:
    """The notebook as a Python file with "# %%" cells (VS Code, PyCharm and Spyder run these)."""
    lines = [f"{PY_MARK}{name} - this file is rewritten every time the notebook is saved.", ""]
    for cell in nb.get("cells", []):
        src = cell.get("source", "")
        src = "".join(src) if isinstance(src, list) else str(src)
        kind = cell.get("cell_type")
        if kind == "code":
            lines.append("# %%")
            body = src.splitlines()
            first = body[0].strip() if body else ""
            whole_cell_magic = first.startswith("%%") and first.split()[0] not in ("%%time", "%%timeit", "%%capture")
            for line in body:
                # %magics and !shell lines only work in notebooks, so they are kept as comments
                notebook_only = whole_cell_magic or line.lstrip().startswith(("%", "!"))
                lines.append("# " + line if notebook_only else line)
        else:
            lines.append("# %% [markdown]" if kind == "markdown" else "# %% [raw]")
            lines.extend(("# " + line) if line else "#" for line in src.splitlines())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def save_py_copy(model=None, os_path=None, contents_manager=None, **kwargs):
    """Runs after every save: writes my_notebook.py next to my_notebook.ipynb."""
    try:
        if not os_path or not str(os_path).endswith(".ipynb") or not load_settings()["py_copy"]:
            return
        nb_path = Path(os_path)
        if ".ipynb_checkpoints" in nb_path.parts:
            return
        target = nb_path.with_suffix(".py")
        if target.exists():
            with target.open(encoding="utf-8", errors="replace") as f:
                if not f.readline().startswith(PY_MARK):
                    return  # a .py file you wrote yourself - never overwrite it
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        text = notebook_to_py(nb, nb_path.name)
        if not target.exists() or target.read_text(encoding="utf-8", errors="replace") != text:
            target.write_text(text, encoding="utf-8")
    except Exception as e:  # never let this get in the way of saving the notebook
        if contents_manager is not None:
            contents_manager.log.warning("Molab could not write the .py copy: %s", e)


# --- GPU meter ------------------------------------------------------------------
_gpu = {"t": 0.0, "data": None, "nvml": None}


def _gpus_from_nvml() -> list | None:
    """Ask the NVIDIA driver directly (fast). None if NVML can't be used."""
    if _gpu["nvml"] is False:
        return None
    try:
        if _gpu["nvml"] is None:
            import pynvml

            pynvml.nvmlInit()
            _gpu["nvml"] = pynvml
        nv = _gpu["nvml"]
        out = []
        for i in range(nv.nvmlDeviceGetCount()):
            h = nv.nvmlDeviceGetHandleByIndex(i)
            name = nv.nvmlDeviceGetName(h)
            mem = nv.nvmlDeviceGetMemoryInfo(h)
            try:
                temp = int(nv.nvmlDeviceGetTemperature(h, nv.NVML_TEMPERATURE_GPU))
            except Exception:
                temp = None
            out.append({
                "name": name.decode() if isinstance(name, bytes) else str(name),
                "util": int(nv.nvmlDeviceGetUtilizationRates(h).gpu),
                "mem_used": int(mem.used // 2**20), "mem_total": int(mem.total // 2**20), "temp": temp,
            })
        return out
    except Exception:
        _gpu["nvml"] = False
        return None


def _gpus_from_nvidia_smi() -> list:
    """Fallback: the nvidia-smi tool that comes with the driver."""
    import os
    import shutil
    import subprocess

    exe = shutil.which("nvidia-smi")
    if not exe and os.name == "nt":
        p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        exe = str(p) if p.exists() else None
    if not exe:
        return []
    r = subprocess.run(
        [exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
         "--format=csv,noheader,nounits"],
        capture_output=True, text=True, errors="replace", timeout=8,
        creationflags=0x08000000 if os.name == "nt" else 0,  # no console window flash
    )
    out = []
    for line in r.stdout.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 5:
            continue

        def num(x):
            try:
                return int(float(x))
            except ValueError:
                return None

        out.append({"name": parts[0], "util": num(parts[1]) or 0, "mem_used": num(parts[2]) or 0,
                    "mem_total": num(parts[3]) or 0, "temp": num(parts[4])})
    return out


def gpu_status() -> dict:
    import time

    now = time.time()
    if _gpu["data"] is None or now - _gpu["t"] > 1.5:
        gpus = _gpus_from_nvml()
        if gpus is None:
            try:
                gpus = _gpus_from_nvidia_smi()
            except Exception:
                gpus = []
        _gpu.update(t=now, data={"available": bool(gpus), "gpus": gpus})
    return _gpu["data"]


# --- Jump to definition into installed packages --------------------------------------
# "Jump to definition" (Ctrl+B) asks the Python language server (pylsp) where a name is
# defined. For packages (prettytable, torch, ...) that is a file in Molab's .venv, outside
# the notebooks folder, so the code-tools extension opens it as ".lsp_symlink/<full path>".
# Molab serves those paths itself - read-only - instead of needing a link to the whole drive.
LSP_PREFIX = ".lsp_symlink"


def outside_path(api_path: str | None) -> str | None:
    """'.lsp_symlink/<absolute path>' -> that path on this computer; None for normal paths."""
    p = (api_path or "").strip("/")
    if p != LSP_PREFIX and not p.startswith(LSP_PREFIX + "/"):
        return None
    rest = p[len(LSP_PREFIX):].strip("/")
    if os.name == "nt":
        m = re.match(r"([A-Za-z])(?::|%3[Aa])(?:/(.*))?$", rest)
        if m:
            drive, tail = m.group(1).upper(), m.group(2) or ""
        else:  # no drive letter in the path: the drive Windows is on
            drive, tail = (os.environ.get("SystemDrive") or "C:")[0].upper(), rest
        return os.path.normpath(f"{drive}:\\" + tail.replace("/", "\\"))
    return os.path.normpath("/" + rest)


READ_ONLY = ("This file belongs to an installed package, so Molab opens it read-only. "
             "To try changes, copy the code into a notebook.")


def _allow_package_paths_in_hidden_check() -> None:
    """Jupyter's "is this a hidden file?" check raises an error for files outside the notebooks
    folder. Only package files opened by Jump to definition get that far (every other path is
    refused earlier), so answer "not hidden" for them instead of failing."""
    from jupyter_server.services.contents import filemanager

    original = filemanager.is_hidden
    if getattr(original, "_molab", False):
        return

    def is_hidden(abs_path, abs_root=""):
        try:
            return original(abs_path, abs_root)
        except ValueError:  # outside abs_root
            return False

    is_hidden._molab = True
    filemanager.is_hidden = is_hidden


_allow_package_paths_in_hidden_check()


# --- Terminal: no red "Missing type name after '['" errors on Windows ------------------
# The terminal in the browser answers "which terminal are you?" questions with codes like
# ESC[?1;2c. On Windows those answers reach PowerShell as if you had typed them, which
# prints red errors when a terminal opens. Molab drops those answers on Windows.
TERMINAL_ANSWER = re.compile(r"\x1b\[[?>][0-9;]*c")


def _drop_terminal_answers() -> None:
    if os.name != "nt" and not os.environ.get("MOLAB_FILTER_TERMINAL_ANSWERS"):
        return
    try:
        from terminado.websocket import TermSocket
    except ImportError:  # pragma: no cover
        return
    original = TermSocket.stdin_to_ptyproc
    if getattr(original, "_molab", False):
        return

    def stdin_to_ptyproc(self, text):
        if isinstance(text, str) and "\x1b" in text:
            text = TERMINAL_ANSWER.sub("", text)
        return original(self, text)

    stdin_to_ptyproc._molab = True
    TermSocket.stdin_to_ptyproc = stdin_to_ptyproc


_drop_terminal_answers()


class MolabContentsManager(AsyncLargeFileManager):
    """Jupyter's normal file handling, plus read-only access to package source files
    opened with Jump to definition."""

    def _get_os_path(self, path):
        outside = outside_path(path)
        return outside if outside is not None else super()._get_os_path(path)

    def _deny(self, *paths):
        if any(outside_path(p) is not None for p in paths if p):
            raise web.HTTPError(403, READ_ONLY)

    async def is_hidden(self, path):
        if outside_path(path) is not None:
            return False
        return await super().is_hidden(path)

    async def save(self, model, path=""):
        if outside_path(path) is not None:  # never written (the editor is locked too); Ctrl+S just does nothing
            return await self.get(path, content=False)
        return await super().save(model, path)

    async def delete_file(self, path):
        self._deny(path)
        return await super().delete_file(path)

    async def rename_file(self, old_path, new_path):
        self._deny(old_path, new_path)
        return await super().rename_file(old_path, new_path)

    async def new_untitled(self, path="", type="", ext=""):
        self._deny(path)
        return await super().new_untitled(path, type, ext)

    async def new(self, model=None, path=""):
        self._deny(path)
        return await super().new(model, path)

    async def copy(self, from_path, to_path=None):
        self._deny(to_path or from_path)  # copying a package file INTO your notebooks is fine
        return await super().copy(from_path, to_path)

    async def list_checkpoints(self, path):
        if outside_path(path) is not None:
            return []
        return await super().list_checkpoints(path)

    async def create_checkpoint(self, path):
        if outside_path(path) is not None:  # nothing to keep: the file can't change here
            return {"id": "checkpoint", "last_modified": datetime.now(timezone.utc)}
        return await super().create_checkpoint(path)

    async def restore_checkpoint(self, checkpoint_id, path):
        self._deny(path)
        return await super().restore_checkpoint(checkpoint_id, path)

    async def delete_checkpoint(self, checkpoint_id, path):
        if outside_path(path) is not None:
            return None
        return await super().delete_checkpoint(checkpoint_id, path)


# --- Is the language server working? ------------------------------------------------
# Checked once when Molab starts; the result is shown on the Molab page and, if it
# fails, printed in the black Molab window.
code_tools = {"ok": None, "message": "checking..."}


def check_code_tools(timeout: float = 120) -> tuple[bool, str]:
    """Start pylsp the same way Molab does and ask it to initialize."""
    import queue
    import subprocess
    import threading

    root = Path(launcher.NOTEBOOKS)
    try:
        proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("molab_pylsp.py"))],
                                stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(root),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return False, f"could not start pylsp ({e})"
    answers: queue.Queue = queue.Queue()

    def read():
        try:
            while True:
                length = 0
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        return answers.put(None)
                    if not line.strip():
                        break
                    if line.lower().startswith(b"content-length:"):
                        length = int(line.split(b":", 1)[1])
                answers.put(json.loads(proc.stdout.read(length)))
        except Exception as e:  # pragma: no cover
            answers.put(e)

    def send(msg: dict) -> None:
        body = json.dumps(msg).encode("utf-8")
        proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        proc.stdin.flush()

    threading.Thread(target=read, daemon=True).start()
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"processId": None, "rootUri": root.as_uri(), "capabilities": {}}})
        deadline = time.time() + timeout
        while True:
            left = deadline - time.time()
            if left <= 0:
                return False, f"pylsp did not answer within {int(timeout)} seconds"
            try:
                msg = answers.get(timeout=left)
            except queue.Empty:
                continue
            if msg is None or isinstance(msg, Exception):
                err = proc.stderr.read().decode("utf-8", "replace").strip().splitlines()
                return False, "pylsp stopped: " + (err[-1] if err else "no error message")
            if msg.get("id") == 1:
                caps = (msg.get("result") or {}).get("capabilities") or {}
                if caps.get("definitionProvider"):
                    return True, "working"
                return False, "pylsp started but offers no Jump to definition"
    finally:
        try:
            send({"jsonrpc": "2.0", "id": 2, "method": "shutdown"})
            send({"jsonrpc": "2.0", "method": "exit"})
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def _run_code_tools_check() -> None:
    try:
        ok, message = check_code_tools()
    except Exception as e:  # pragma: no cover
        ok, message = False, f"{type(e).__name__}: {e}"
    code_tools.update(ok=ok, message=message)
    if not ok:
        print("\n  ! Code tools (Jump to definition, hover docs, error underlines) are not working:\n"
              f"    {message}\n    Fix: run 'Update Molab' once. If it still says this, send this message "
              f"and the file {launcher.STATE / 'pylsp.log'}\n", file=sys.stderr, flush=True)


def remove_old_lsp_link() -> None:
    """Earlier instructions had you make notebooks/.lsp_symlink, a link to the whole C: drive.
    Molab doesn't need it any more, and some tools would search the whole drive through it.
    Only the link is removed - never anything it points to."""
    link = Path(launcher.NOTEBOOKS) / LSP_PREFIX
    try:
        is_junction = getattr(os.path, "isjunction", lambda p: False)(link)
        if os.path.islink(link) or is_junction:
            try:
                os.unlink(link)
            except OSError:
                os.rmdir(link)  # a directory junction/link: rmdir removes the link itself
    except OSError:
        pass


async def latest_version() -> str | None:
    src = launcher.update_source()
    if not src:
        return None
    return await asyncio.get_running_loop().run_in_executor(None, launcher.remote_version, src, 6)


def newer(latest: str | None) -> bool:
    return bool(latest) and launcher.version_tuple(latest) > launcher.version_tuple(launcher.local_version())


class MolabUpdateNotice(CheckForUpdateABC):
    """Shown as a pop-up in Molab when a newer version exists (JupyterLab's update check)."""

    async def __call__(self):
        latest = await latest_version()
        if newer(latest):
            return (f"Molab {latest} is available (you have {launcher.local_version()}).",
                    ("Update now", "/molab/about"))
        return None


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Molab updates</title>
<style>
 body{{font-family:Inter,'Segoe UI',Roboto,Arial,sans-serif;margin:0;padding:34px 40px;color:#1f1d2b;background:#fff}}
 h1{{font-size:26px;margin:0 0 4px}} .sub{{color:#666;margin:0 0 26px}}
 .card{{border:1px solid #e4e2ef;border-radius:12px;padding:20px 24px;max-width:640px;margin-bottom:18px}}
 .row{{display:flex;justify-content:space-between;padding:6px 0;font-size:16px}} .row b{{font-weight:600}}
 .ok{{color:#15803d;font-weight:600}} .bad{{color:#b91c1c;font-weight:600;text-align:right;max-width:60%}} .new{{color:#6d28d9;font-weight:700}}
 button{{background:#6d28d9;color:#fff;border:0;border-radius:9px;padding:12px 22px;font-size:16px;font-weight:600;cursor:pointer}}
 button.light{{background:#eee9fb;color:#4c1d95}} button:disabled{{opacity:.6;cursor:default}}
 pre{{white-space:pre-wrap;font-family:inherit;font-size:14px;line-height:1.5;margin:8px 0 0}} .note{{color:#666;font-size:14px;margin-top:12px}}
 #status{{margin-top:16px;font-size:16px;font-weight:600}}
</style></head><body>
<h1>Molab</h1><p class="sub">Your own Colab, on your own GPU and CPU</p>
<div class="card">
 <div class="row"><span>Installed version</span><b>{current}</b></div>
 <div class="row"><span>Newest version</span><b>{latest_html}</b></div>
 <div class="row"><span>Updates come from</span><span>{source}</span></div>
 <div class="row"><span>Code tools (Jump to definition)</span>{code_tools}</div>
</div>
{action}
<div class="card" id="settings"><b>Settings</b>
 <label style="display:flex;gap:10px;align-items:flex-start;margin-top:12px;font-size:15px;cursor:pointer">
  <input type="checkbox" id="py_copy" {py_checked} onchange="saveSetting('py_copy', this.checked)" style="margin-top:3px">
  <span>Also save every notebook as a <b>.py</b> file next to it (my_notebook.ipynb &rarr; my_notebook.py).
  The .py file has the same cells, marked with <code># %%</code> so VS Code can run them one by one.
  A .py file you wrote yourself is never overwritten.</span></label>
 <div id="saved" class="note"></div>
</div>
<div class="card"><b>What's new in {current}</b><pre>{notes}</pre></div>
<script>
const xsrf = (document.cookie.match(/(?:^|; )_xsrf=([^;]*)/) || [])[1] || "";
async function saveSetting(key, value) {{
  const r = await fetch("{base}molab/settings", {{method: "POST",
    headers: {{"X-XSRFToken": decodeURIComponent(xsrf), "Content-Type": "application/json"}},
    body: JSON.stringify({{[key]: value}})}});
  document.getElementById("saved").textContent = r.ok ? "Saved." : "Could not save (" + r.status + ")";
}}
async function updateNow() {{
  const btn = document.getElementById("go"); btn.disabled = true;
  const st = document.getElementById("status");
  st.textContent = "Updating... Molab will restart by itself. This page reloads when it's back.";
  try {{ await fetch("{base}molab/update", {{method: "POST", headers: {{"X-XSRFToken": decodeURIComponent(xsrf)}}}}); }} catch (e) {{}}
  await new Promise(r => setTimeout(r, 4000));
  for (let i = 0; i < 300; i++) {{
    try {{
      const r = await fetch("{base}molab/version", {{cache: "no-store"}});
      if (r.ok) {{ const v = await r.json();
        st.textContent = "Done - Molab " + v.version + " is running. Reloading...";
        setTimeout(() => (window.top || window).location.reload(), 1500); return; }}
    }} catch (e) {{}}
    await new Promise(r => setTimeout(r, 2000));
  }}
  st.textContent = "Molab hasn't come back yet - look at the black Molab window.";
}}
</script></body></html>"""


class AboutHandler(JupyterHandler):
    @web.authenticated
    async def get(self):
        current = launcher.local_version()
        latest = await latest_version()
        src = launcher.update_source()
        if latest is None:
            latest_html = '<span>could not check right now (no internet, or nothing published yet)</span>'
            action = ""
        elif newer(latest):
            latest_html = f'<span class="new">{html.escape(latest)}</span>'
            action = ('<div class="card"><button id="go" onclick="updateNow()">Update to '
                      f'{html.escape(latest)} now</button><div id="status"></div>'
                      '<div class="note">Takes about a minute. Molab restarts by itself; running cells stop, '
                      'your notebooks are saved and kept. PyTorch is not downloaded again.</div></div>')
        else:
            latest_html = f'<span class="ok">{html.escape(latest)} - you are up to date</span>'
            action = ('<div class="card"><button class="light" onclick="location.reload()">Check again</button>'
                      '</div>')
        self.set_header("Cache-Control", "no-store")
        self.finish(PAGE.format(
            current=html.escape(current), latest_html=latest_html, action=action,
            source=html.escape(src["name"] if src else "not set"),
            notes=html.escape(launcher.changelog_for(current) or "-"),
            py_checked="checked" if load_settings()["py_copy"] else "",
            code_tools=('<span class="ok">working</span>' if code_tools["ok"] else
                        f'<span>{html.escape(code_tools["message"])}</span>' if code_tools["ok"] is None else
                        f'<span class="bad">not working: {html.escape(code_tools["message"])}</span>'),
            base=self.base_url,
        ))


class VersionHandler(JupyterHandler):
    @web.authenticated
    async def get(self):
        self.set_header("Content-Type", "application/json")
        self.set_header("Cache-Control", "no-store")
        latest = await latest_version() if self.get_argument("check", "") else None
        self.finish(json.dumps({"version": launcher.local_version(), "latest": latest}))


class GpuHandler(JupyterHandler):
    @web.authenticated
    async def get(self):
        data = await asyncio.get_running_loop().run_in_executor(None, gpu_status)
        self.set_header("Content-Type", "application/json")
        self.set_header("Cache-Control", "no-store")
        self.finish(json.dumps(data))


class SettingsHandler(JupyterHandler):
    @web.authenticated
    def post(self):
        try:
            values = json.loads(self.request.body or b"{}")
        except ValueError:
            raise web.HTTPError(400, "expected JSON") from None
        self.set_header("Content-Type", "application/json")
        self.finish(json.dumps(save_settings({k: bool(v) for k, v in values.items()})))


class UpdateHandler(JupyterHandler):
    @web.authenticated
    def post(self):
        launcher.STATE.mkdir(parents=True, exist_ok=True)
        (launcher.STATE / "update-requested").write_text("1", encoding="utf-8")
        self.finish(json.dumps({"restarting": True}))
        app = self.settings["serverapp"]
        IOLoop.current().call_later(1.0, app.stop)  # the launcher takes over from here


async def follow_renames(logger, schema_id, data):
    """When a notebook is renamed, rename its .py copy too (only copies Molab made)."""
    try:
        if data.get("action") != "rename":
            return
        src, dst = data.get("source_path") or "", data.get("path") or ""
        if not (src.endswith(".ipynb") and dst.endswith(".ipynb")):
            return
        root = Path(launcher.NOTEBOOKS)
        old_py, new_py = (root / src).with_suffix(".py"), (root / dst).with_suffix(".py")
        if old_py.exists() and not new_py.exists():
            with old_py.open(encoding="utf-8", errors="replace") as f:
                made_by_molab = f.readline().startswith(PY_MARK)
            if made_by_molab:
                old_py.rename(new_py)
                save_py_copy(os_path=str(root / dst))  # refresh the header with the new name
    except Exception:
        pass


def _jupyter_server_extension_points():
    return [{"module": "molab_server"}]


def _load_jupyter_server_extension(serverapp):
    import threading

    remove_old_lsp_link()
    threading.Thread(target=_run_code_tools_check, daemon=True).start()
    base = serverapp.web_app.settings["base_url"]
    serverapp.web_app.add_handlers(".*$", [
        (url_path_join(base, "molab/about"), AboutHandler),
        (url_path_join(base, "molab/version"), VersionHandler),
        (url_path_join(base, "molab/update"), UpdateHandler),
        (url_path_join(base, "molab/settings"), SettingsHandler),
        (url_path_join(base, "molab/gpu"), GpuHandler),
    ])
    try:
        from jupyter_server import JUPYTER_SERVER_EVENTS_URI

        serverapp.event_logger.add_listener(schema_id=JUPYTER_SERVER_EVENTS_URI + "/contents_service/v1",
                                            listener=follow_renames)
    except Exception:
        pass
