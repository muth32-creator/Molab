#!/usr/bin/env python3
"""
Molab - your own Colab, running on your own GPU and CPU.

    python molab.py install   set everything up (the Install script runs this)
    python molab.py start     start Molab and open it in your browser
    python molab.py check     show what PyTorch sees (GPU name, memory, CUDA)
    python molab.py update    get the newest Molab (only what changed is downloaded)

Uses only the Python standard library, so it can run before anything is installed.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

APP = "Molab"
PYTHON_VERSION = "3.12"
DEFAULT_PORT = 8899

ENGINE = Path(__file__).resolve().parent        # Molab/molab
HOME = ENGINE.parent                             # Molab
VENV = HOME / ".venv"
STATE = HOME / ".molab"                        # token, settings, history (created on install)
NOTEBOOKS = HOME / "notebooks"                   # your work lives here
CONFIG = ENGINE / "config"                       # Molab's Jupyter settings
ASSETS = ENGINE / "assets"
WELCOME = "Welcome to Molab.ipynb"
IS_WIN = os.name == "nt"
INSTALLER = '"Install Molab.bat"' if IS_WIN else "./install.sh"
UPGRADE_HINT = 'double-click "Update Molab.bat"' if IS_WIN else "run ./update.sh"
UPDATE_FILE = ENGINE / "update.json"             # where new versions come from
VERSION_FILE = ENGINE / "VERSION"
# kit files outside the molab folder (notebooks, .venv and .molab are never touched by updates)
KIT_TOP_FILES = ["Install Molab.bat", "Start Molab.bat", "Update Molab.bat",
                 "install.sh", "start.sh", "update.sh", "README.md", "CHANGELOG.md", ".gitattributes"]

# The notebook engine. These versions were tested together: running cells on the
# server (so closing the tab is safe) needs these pieces to match.
JUPYTER_PACKAGES = [
    "jupyterlab==4.6.7",
    "jupyter-server==2.21.2",
    "jupyter-collaboration==5.0.4",
    "jupyter-collaboration-ui==3.0.4",
    "jupyter-docprovider==3.0.4",
    "jupyter-server-ydoc==3.0.4",
    "jupyter-ydoc==4.2.1",
    "pycrdt==0.14.13",
    "pycrdt-websocket==0.16.9",
    "pycrdt-store==0.1.5",
    "jupyter-server-fileid==0.10.0",
    "jupyter_server_nbmodel[lab]==0.2.10",
    "ipykernel==7.4.0",
    # handy extras: run time under each cell, CPU/RAM meter, Format button, Variables panel
    "jupyterlab-execute-time==3.4.0",
    "jupyter-resource-usage==1.3.1",
    "jupyterlab-code-formatter==3.1.0",
    "black",
    "isort",
    "lckr-jupyterlab-variableinspector==3.2.4",
    "nvidia-ml-py",  # reads GPU use / memory / temperature from the NVIDIA driver (GPU meter)
    # code tools: Jump to definition (Ctrl+B), hover docs, error underlines
    "jupyterlab-lsp==5.3.0",
    "jupyter-lsp==2.3.1",
    "python-lsp-server[pyflakes]==1.15.0",
    "jupyterlab-indent-guides==0.1.0",  # PyCharm/Colab-style lines that show each indent level
]
# (No ipywidgets: cells run on the server, where widgets can't be drawn. Progress bars
#  from tqdm, tqdm.auto and tqdm.notebook are shown as text bars instead.)
# The usual Colab basics. Add more any time from a notebook with  %pip install <name>
DATA_PACKAGES = ["numpy", "pandas", "matplotlib", "scikit-learn", "tqdm", "pillow"]
# PyTorch comes from PyTorch's own server, in the build that matches your GPU driver.
TORCH_PACKAGES = ["torch", "torchvision"]


# --------------------------------------------------------------------------- output
def say(msg: str = "") -> None:
    print(msg, flush=True)


def step(n: int, total: int, msg: str) -> None:
    say(f"\n[{n}/{total}] {msg}")


def warn(msg: str) -> None:
    say(f"\n  ! {msg}")


def die(msg: str, code: int = 1) -> None:
    say(f"\n  X {msg}\n")
    sys.exit(code)


def run(cmd: list[str], **kw) -> None:
    result = subprocess.run(cmd, **kw)
    if result.returncode != 0:
        die(
            f"This step failed (exit code {result.returncode}). Check your internet connection and "
            "run the installer again - it continues where it stopped."
        )


# --------------------------------------------------------------------------- helpers
def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")


def venv_bin() -> Path:
    return VENV / ("Scripts" if IS_WIN else "bin")


def find_uv() -> str | None:
    exe = "uv.exe" if IS_WIN else "uv"
    candidates = [os.environ.get("UV"), shutil.which("uv")]
    candidates += [str(Path.home() / ".local" / "bin" / exe), str(Path.home() / ".cargo" / "bin" / exe)]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


def nvidia_gpu() -> dict | None:
    """Ask the NVIDIA driver which GPU is installed (no Python packages needed)."""
    exe = shutil.which("nvidia-smi")
    if not exe and IS_WIN:
        p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
        exe = str(p) if p.exists() else None
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True, errors="replace", timeout=20,
        ).stdout.strip()
        name, driver, memory = [s.strip() for s in out.splitlines()[0].split(",")[:3]]
        return {"name": name, "driver": driver, "memory": memory}
    except Exception:
        return None


def get_token() -> str:
    f = STATE / "token.txt"
    if f.exists():
        token = f.read_text(encoding="utf-8").strip()
        if token:
            return token
    STATE.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(24)
    f.write_text(token + "\n", encoding="utf-8")
    return token


_no_proxy = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def molab_alive(port: int, token: str) -> bool:
    try:
        with _no_proxy.open(f"http://127.0.0.1:{port}/api/status?token={token}", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


# --------------------------------------------------------------------------- install
CHECK_CODE = r"""
import json, sys
info = {"python": sys.version.split()[0]}
try:
    import torch
    info["torch"] = torch.__version__
    info["cuda_build"] = torch.version.cuda
    info["cuda"] = torch.cuda.is_available()
    if info["cuda"]:
        p = torch.cuda.get_device_properties(0)
        info["gpu"] = p.name
        info["vram_gb"] = round(p.total_memory / 1024**3, 1)
        info["capability"] = f"{p.major}.{p.minor}"
        try:
            x = torch.randn(1024, 1024, device="cuda")
            info["gpu_test"] = bool(torch.isfinite(x @ x).all().item())
        except Exception as e:
            info["gpu_test"] = False
            info["gpu_error"] = f"{type(e).__name__}: {e}"
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        info["mps"] = True
except Exception as e:
    info["error"] = f"{type(e).__name__}: {e}"
print("MOLAB_CHECK " + json.dumps(info))
"""


def gpu_report(py: Path) -> bool:
    """Run a tiny PyTorch test inside Molab's Python and explain the result."""
    out = subprocess.run([str(py), "-c", CHECK_CODE], capture_output=True, text=True, errors="replace")
    line = next((l for l in out.stdout.splitlines() if l.startswith("MOLAB_CHECK ")), None)
    if not line:
        say(out.stdout + out.stderr)
        warn("Could not run the PyTorch test. Run the installer again.")
        return False
    info = json.loads(line.split(" ", 1)[1])
    if "error" in info:
        warn(f"PyTorch failed to load: {info['error']}\n    To repair it, {UPGRADE_HINT}.")
        return False
    say(f"  Python {info['python']}  |  PyTorch {info['torch']}"
        + (f"  |  CUDA {info['cuda_build']}" if info.get("cuda_build") else ""))
    if info.get("cuda") and info.get("gpu_test"):
        say(f"  GPU ready: {info['gpu']}  ({info['vram_gb']} GB, compute capability {info['capability']})")
        return True
    if info.get("cuda"):
        warn(f"PyTorch sees {info['gpu']} but a test on it failed:\n    {info.get('gpu_error')}\n"
             f"    Update your NVIDIA driver (NVIDIA App or nvidia.com/drivers), restart the PC, then {UPGRADE_HINT}.\n"
             f"    If it still fails, run in a terminal:  {INSTALLER} --upgrade --torch-backend cu130")
        return False
    if info.get("mps"):
        say("  Apple GPU ready (device 'mps').")
        return True
    if nvidia_gpu():
        warn("You have an NVIDIA GPU, but PyTorch cannot use it yet.\n"
             f"    Update your NVIDIA driver (NVIDIA App or nvidia.com/drivers), restart the PC, then {UPGRADE_HINT}.\n"
             f"    If it still says this, run in a terminal:  {INSTALLER} --torch-backend cu130")
        return False
    say("  No GPU found - Molab will run on your CPU.")
    return True


def write_kernelspec() -> None:
    """Name the notebook engine "Molab" (keeps the standard 'python3' id so Colab notebooks open as-is)."""
    kdir = VENV / "share" / "jupyter" / "kernels" / "python3"
    kdir.mkdir(parents=True, exist_ok=True)
    spec = {
        # log_level=ERROR hides a scary-sounding but harmless notice about local (127.0.0.1) traffic
        "argv": ["python", "-m", "ipykernel_launcher", "-f", "{connection_file}", "--IPKernelApp.log_level=ERROR"],
        "display_name": f"{APP} (Python {PYTHON_VERSION})",
        "language": "python",
        "metadata": {"debugger": True},
    }
    (kdir / "kernel.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    for name in ("logo-32x32.png", "logo-64x64.png", "logo-svg.svg"):
        shutil.copyfile(ASSETS / name, kdir / name)


VARIABLES_QUERY = ("(_molab_variables() if '_molab_variables' in globals() "
                   "else _jupyterlab_variableinspector_dict_list())")


def dock_variables_panel_right() -> None:
    """Variables panel: open beside the notebook (not on top of it), and use Molab's list,
    which also shows functions and classes and can't be broken by one odd object."""
    import re

    static = VENV / "share" / "jupyter" / "labextensions" / "@lckr" / "jupyterlab_variableinspector" / "static"
    pattern = re.compile(r'(\b\w)\.add\((\w)\.panel,"main"\)')
    for js in static.glob("*.js"):
        try:
            text = js.read_text(encoding="utf-8")
        except OSError:
            continue
        new = text
        if 'title.label="Variable Inspector"' in new:
            new = pattern.sub(r'\1.add(\2.panel,"main",{mode:"split-right"})', new, count=1)
        new = new.replace('queryCommand:"_jupyterlab_variableinspector_dict_list()"',
                          f'queryCommand:"{VARIABLES_QUERY}"')
        if new != text:
            js.write_text(new, encoding="utf-8")


def prepare_state() -> None:
    """Create Molab's folders and refresh the notebook start-up script."""
    for d in (STATE, NOTEBOOKS):
        d.mkdir(parents=True, exist_ok=True)
    startup = STATE / "ipython" / "profile_default" / "startup"
    startup.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ENGINE / "ipython_startup.py", startup / "00-molab.py")


def add_python3_command() -> None:
    """On Windows, typing python3 in Molab's terminal opened the Microsoft Store ("Python was not
    found"). Molab's Python folder gets a python3.exe too, so python3 works like python."""
    if not IS_WIN:
        return
    scripts = venv_bin()
    for name in ("python3.exe", "python3.12.exe"):
        target = scripts / name
        if (scripts / "python.exe").is_file() and not target.exists():
            with contextlib.suppress(OSError):
                shutil.copy2(scripts / "python.exe", target)


def import_old_notebooks() -> None:
    """Copy notebooks from an earlier "Mo Colab" install (e.g. C:\\MoColab) - the old copy is left as it is."""
    for old in (HOME.parent / "MoColab" / "notebooks", HOME.parent / "MoColab" / "MoColab" / "notebooks"):
        if not old.is_dir() or old.resolve() == NOTEBOOKS.resolve():
            continue
        copied = 0
        for f in old.rglob("*"):
            rel = f.relative_to(old)
            if f.is_dir() or ".ipynb_checkpoints" in rel.parts or f.name == "Welcome to Mo Colab.ipynb":
                continue
            dest = NOTEBOOKS / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
                copied += 1
        if copied:
            say(f"  Copied {copied} file(s) from your old Mo Colab notebooks folder ({old}).")
        return


def ps_quote(s: object) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def make_shortcuts() -> None:
    if IS_WIN:
        target = HOME / "Start Molab.bat"
        script = (
            "$ws = New-Object -ComObject WScript.Shell; "
            "foreach ($d in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { "
            "  if ($d) { "
            "    Remove-Item -LiteralPath (Join-Path $d 'Mo Colab.lnk') -ErrorAction SilentlyContinue; "
            "    $s = $ws.CreateShortcut((Join-Path $d 'Molab.lnk')); "
            f"    $s.TargetPath = {ps_quote(target)}; "
            f"    $s.WorkingDirectory = {ps_quote(HOME)}; "
            f"    $s.IconLocation = {ps_quote(str(ASSETS / 'molab.ico') + ',0')}; "
            "    $s.Description = 'Molab - notebooks on your own GPU'; "
            "    $s.Save() } }"
        )
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                           capture_output=True, text=True, errors="replace")
        if r.returncode == 0:
            say("  Added a 'Molab' icon to your Desktop and Start menu.")
        else:
            warn("Could not create the Desktop icon (you can still use 'Start Molab.bat').")
    elif sys.platform.startswith("linux"):
        apps = Path.home() / ".local" / "share" / "applications"
        try:
            apps.mkdir(parents=True, exist_ok=True)
            (apps / "molab.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Molab\n"
                "Comment=Notebooks on your own GPU\n"
                f"Exec=\"{HOME / 'start.sh'}\"\nIcon={ASSETS / 'molab.png'}\n"
                "Terminal=true\nCategories=Development;Science;\n",
                encoding="utf-8",
            )
            say("  Added Molab to your applications menu.")
        except OSError:
            warn("Could not add a menu entry (you can still run ./start.sh).")


def check_location() -> None:
    where = str(HOME)
    if "onedrive" in where.lower():
        warn("This folder is inside OneDrive. Molab's Python environment is several GB and OneDrive\n"
             "    would try to upload it. Consider moving the Molab folder to e.g. C:\\Molab first.")
    if IS_WIN and len(where) > 80:
        warn("This folder's path is long. Windows limits path lengths, so if the install fails,\n"
             "    move the Molab folder to a short path such as C:\\Molab and run it again.")
    with contextlib.suppress(OSError):
        free_gb = shutil.disk_usage(HOME).free / 1024**3
        if free_gb < 10:
            warn(f"Only {free_gb:.0f} GB free on this drive. Molab needs about 8 GB (mostly PyTorch).")


def cmd_install(args: argparse.Namespace) -> int:
    title = "Refreshing packages (only what changed is downloaded)" if args.refresh else f"Installing {APP}"
    say(f"\n  ===  {title}  ===\n  Folder: {HOME}")
    check_location()
    uv = find_uv()
    if not uv:
        die("The 'uv' tool was not found. Start the install with 'Install Molab.bat' (or install.sh).")

    gpu = nvidia_gpu()
    if gpu:
        say(f"  Found GPU: {gpu['name']}  (driver {gpu['driver']}, {gpu['memory']})")
    elif not args.refresh:
        say("  No NVIDIA GPU found - PyTorch will be installed for CPU.")

    total = 4
    step(1, total, f"Python {PYTHON_VERSION} just for Molab")
    py = venv_python()
    if not py.exists():
        run([uv, "venv", str(VENV), "--python", PYTHON_VERSION, "--managed-python", "--seed", "--clear",
             "--prompt", "molab"])
    else:
        say("  Already there - reusing it.")

    if args.refresh and not args.upgrade:
        step(2, total, "Checking packages - downloads only what changed")
    else:
        step(2, total, "PyTorch for your GPU + JupyterLab + data libraries  (big download: 2-3 GB, takes a while)")
    if args.refresh and not args.upgrade:
        # an update: PyTorch is already there, so only Molab's own packages are checked
        cmd = [uv, "pip", "install", "--python", str(py), *JUPYTER_PACKAGES, *DATA_PACKAGES]
    else:
        cmd = [uv, "pip", "install", "--python", str(py), *TORCH_PACKAGES, *JUPYTER_PACKAGES, *DATA_PACKAGES]
        if args.torch_backend != "pypi":
            cmd += ["--torch-backend", args.torch_backend]
    if args.upgrade or args.torch_backend != "auto":
        # fetch PyTorch again (newest build, or a different GPU build than before)
        for pkg in TORCH_PACKAGES:
            cmd += ["--upgrade-package", pkg, "--reinstall-package", pkg]
    env = {**os.environ, "UV_HTTP_TIMEOUT": os.environ.get("UV_HTTP_TIMEOUT", "300")}
    if gpu and args.torch_backend == "auto" and not env.get("UV_CUDA_DRIVER_VERSION"):
        env["UV_CUDA_DRIVER_VERSION"] = gpu["driver"]  # tell uv the driver we found, so it picks a CUDA build
    run(cmd, env=env)
    if gpu and args.torch_backend == "auto" and TORCH_PACKAGES[0] in cmd and torch_is_cpu_only(py):
        # the automatic choice gave the CPU-only build although there is an NVIDIA GPU: pick it ourselves
        backend = backend_for_driver(gpu["driver"])
        say(f"\n  PyTorch came without GPU support - getting the {backend} build for your "
            f"{gpu['name']} instead (big download).")
        fix = [uv, "pip", "install", "--python", str(py), *TORCH_PACKAGES, "--torch-backend", backend]
        for pkg in TORCH_PACKAGES:
            fix += ["--upgrade-package", pkg, "--reinstall-package", pkg]
        if subprocess.run(fix, env=env).returncode != 0:
            warn(f"Could not get the {backend} build. Molab still works, on the CPU. To retry later run:\n"
                 f"    {INSTALLER} --upgrade --torch-backend {backend}")

    step(3, total, "Molab settings")
    write_kernelspec()
    dock_variables_panel_right()
    prepare_state()
    add_python3_command()
    welcome = NOTEBOOKS / WELCOME
    if not welcome.exists():
        shutil.copyfile(ENGINE / "templates" / WELCOME, welcome)
    if not args.refresh:
        import_old_notebooks()
    get_token()
    if not args.no_shortcuts:
        make_shortcuts()

    step(4, total, "Testing PyTorch")
    gpu_report(py)

    if args.refresh:
        say("\n  Packages are up to date.")
        return 0
    start_hint = "double-click the Molab icon (or 'Start Molab.bat')" if IS_WIN else "run ./start.sh"
    say(f"\n  ===  Done! To open {APP}, {start_hint}.  ===\n")
    return 0


# --------------------------------------------------------------------------- start
@contextlib.contextmanager
def keep_awake(enabled: bool):
    """Stop the PC from going to sleep on its own while Molab runs (closing a laptop lid can still sleep it)."""
    if not enabled:
        yield False
        return
    if IS_WIN:
        import ctypes

        es_continuous, es_system_required = 0x80000000, 0x00000001
        kernel32 = ctypes.windll.kernel32
        kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint]
        kernel32.SetThreadExecutionState.restype = ctypes.c_uint
        ok = bool(kernel32.SetThreadExecutionState(es_continuous | es_system_required))
        try:
            yield ok
        finally:
            kernel32.SetThreadExecutionState(es_continuous)
        return
    helper = None
    if sys.platform == "darwin" and shutil.which("caffeinate"):
        cmd = ["caffeinate", "-i", "-w", str(os.getpid())]
    elif shutil.which("systemd-inhibit"):
        cmd = ["systemd-inhibit", "--what=sleep:idle", "--who=Molab", "--why=Running notebooks",
               "--mode=block", "sleep", "infinity"]
    else:
        cmd = None
    if cmd:
        with contextlib.suppress(OSError):
            helper = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            time.sleep(0.3)
            if helper.poll() is not None:
                helper = None
    try:
        yield helper is not None
    finally:
        if helper and helper.poll() is None:
            helper.terminate()


def molab_env(token: str, port: int, verbose: bool = False) -> dict:
    env = os.environ.copy()
    for var in ("PYTHONHOME", "PYTHONPATH", "JUPYTER_PATH", "JUPYTER_RUNTIME_DIR", "JUPYTER_CONFIG_PATH",
                "JUPYTER_TOKEN_FILE", "CONDA_PREFIX"):
        env.pop(var, None)
    env.update({
        "MOLAB_HOME": str(HOME),
        "MOLAB_PORT": str(port),
        "JUPYTER_CONFIG_DIR": str(CONFIG),
        "JUPYTER_DATA_DIR": str(STATE / "data"),
        "JUPYTERLAB_SETTINGS_DIR": str(STATE / "user-settings"),
        "JUPYTERLAB_WORKSPACES_DIR": str(STATE / "workspaces"),
        "JUPYTER_TOKEN": token,
        "IPYTHONDIR": str(STATE / "ipython"),
        "VIRTUAL_ENV": str(VENV),
        # so  !pip  and  !python  inside notebooks use Molab's Python, not another one
        "PATH": str(venv_bin()) + os.pathsep + env.get("PATH", ""),
        # read/write text files as UTF-8 by default, like Colab (Linux) does
        "PYTHONUTF8": "1",
        "MOLAB_LOG_LEVEL": "INFO" if verbose else "ERROR",
    })
    return env


def stop(proc: subprocess.Popen) -> int:
    """Jupyter got the same Ctrl+C; give it time to shut the notebooks down cleanly."""
    for wait_s, action in ((25, proc.terminate), (10, proc.kill), (5, None)):
        try:
            return proc.wait(timeout=wait_s)
        except KeyboardInterrupt:
            continue
        except subprocess.TimeoutExpired:
            if action:
                action()
    return 1


def cmd_start(args: argparse.Namespace) -> int:
    py = venv_python()
    if not py.exists():
        die("Molab is not installed yet. Run 'Install Molab.bat' (or ./install.sh) first.")
    token = get_token()
    port = args.port

    if molab_alive(port, token):
        say(f"\n  {APP} is already running - opening it in your browser.")
        if not args.no_browser:
            webbrowser.open(f"http://127.0.0.1:{port}/lab?token={token}")
        return 0
    while port_busy(port):
        port += 1

    if auto_update(token):
        # the new version is in place - start it instead of this old copy of the launcher
        env = {**os.environ, "MOLAB_JUST_UPDATED": "1"}
        child = subprocess.Popen([str(py), str(ENGINE / "molab.py"), "start", *sys.argv[2:]], env=env)
        while True:
            try:
                return child.wait()
            except KeyboardInterrupt:  # the new copy handles Ctrl+C itself; just wait for it
                continue

    prepare_state()
    first_visit = not (STATE / "welcomed").exists()
    page = "lab/tree/" + urllib.parse.quote(WELCOME) if first_visit and (NOTEBOOKS / WELCOME).exists() else "lab"
    url = f"http://127.0.0.1:{port}/{page}?token={token}"

    say(f"\n  Starting {APP} ...")
    gpu = nvidia_gpu()
    with keep_awake(not args.allow_sleep) as awake:
        proc = subprocess.Popen([str(py), "-m", "jupyterlab"], cwd=str(NOTEBOOKS),
                                env=molab_env(token, port, args.verbose))
        if not IS_WIN:
            def on_sigterm(_signum, _frame):  # e.g. the terminal or the service manager stops us
                if proc.poll() is None:
                    proc.send_signal(signal.SIGTERM)
                raise KeyboardInterrupt

            signal.signal(signal.SIGTERM, on_sigterm)
        try:
            deadline = time.time() + 180
            while not molab_alive(port, token):
                if proc.poll() is not None:
                    die(f"{APP} stopped while starting (see the messages above).")
                if time.time() > deadline:
                    proc.terminate()
                    die(f"{APP} did not start within 3 minutes (see the messages above).")
                time.sleep(0.5)

            line = "=" * 66
            say(f"\n  {line}")
            say(f"   {APP} is running on your own computer")
            say(f"   Open:      http://127.0.0.1:{port}/lab?token={token}")
            say(f"   GPU:       {gpu['name'] if gpu else 'none found - using CPU'}")
            say(f"   Notebooks: {NOTEBOOKS}")
            if awake:
                say("   Your PC will not go to sleep on its own while this window is open.")
            say("   Keep this window open. Close it (or press Ctrl+C) to stop Molab.")
            say(f"  {line}\n")

            if not args.no_browser:
                webbrowser.open(url)
            import threading
            threading.Thread(target=announce_updates, daemon=True).start()
            if first_visit:
                (STATE / "welcomed").write_text("1", encoding="utf-8")
            code = proc.wait()
            flag = STATE / "update-requested"
            if flag.exists():  # "Update now" was clicked inside Molab
                flag.unlink()
                say(f"\n  Updating {APP} ...")
                subprocess.run([str(py), str(ENGINE / "molab.py"), "update"])
                say(f"\n  Starting {APP} again ...")
                env = {**os.environ, "MOLAB_JUST_UPDATED": "1"}
                child = subprocess.Popen([str(py), str(ENGINE / "molab.py"), "start", "--no-browser",
                                          "--port", str(port)], env=env)
                while True:
                    try:
                        return child.wait()
                    except KeyboardInterrupt:
                        continue
            return code
        except KeyboardInterrupt:
            say(f"\n  Stopping {APP} ...")
            return stop(proc)


# --------------------------------------------------------------------------- update
def local_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip() or "0"
    except OSError:
        return "0"


def version_tuple(v: str) -> tuple:
    return tuple(int("".join(c for c in part if c.isdigit()) or 0) for part in v.strip().split("."))


def update_source() -> dict | None:
    """Where new versions come from: a GitHub repository named in molab/update.json."""
    base = os.environ.get("MOLAB_UPDATE_BASE")          # a mirror (used for testing)
    if base:
        base = base.rstrip("/")
        return {"name": base, "version_url": base + "/VERSION", "zip_url": base + "/Molab.zip"}
    try:
        cfg = json.loads(UPDATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    repo, branch = cfg.get("repo"), cfg.get("branch") or "main"
    if not repo:
        return None
    return {
        "name": f"github.com/{repo}",
        "version_url": f"https://raw.githubusercontent.com/{repo}/{branch}/molab/VERSION",
        "zip_url": f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}",
    }


def fetch(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Molab-updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def remote_version(src: dict, timeout: float = 10) -> str | None:
    try:
        text = fetch(f"{src['version_url']}?t={int(time.time())}", timeout).decode("utf-8").strip()
        version_tuple(text)
        return text if text and len(text) < 40 else None
    except Exception:
        return None


def _retry(action, *args) -> None:
    for attempt in range(5):  # antivirus or Explorer can hold a file for a moment on Windows
        try:
            return action(*args)
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(1)


def apply_new_kit(src: dict) -> str:
    """Download the newest kit, back up the current files, put the new ones in place."""
    import io
    import tempfile
    import zipfile

    data = fetch(src["zip_url"], 180)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                parts = Path(name).parts
                if name.startswith(("/", "\\")) or ".." in parts or ":" in name:
                    raise ValueError(f"unexpected file in the download: {name}")
            z.extractall(tmp)
        found = list(tmp.glob("*/molab/molab.py")) + list(tmp.glob("molab/molab.py"))
        if not found:
            raise ValueError("the download is not a Molab kit")
        new = found[0].parent.parent
        new_version = (new / "molab" / "VERSION").read_text(encoding="utf-8").strip()

        backup = STATE / "backups" / f"{local_version()}_{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copytree(ENGINE, backup / "molab", ignore=shutil.ignore_patterns("__pycache__"))
        for name in KIT_TOP_FILES:
            if (HOME / name).is_file():
                shutil.copy2(HOME / name, backup / name)

        # copy the new engine over the old one, file by file, then drop files that are gone
        new_engine = new / "molab"
        wanted = set()
        for f in new_engine.rglob("*"):
            rel = f.relative_to(new_engine)
            wanted.add(rel)
            if f.is_dir():
                (ENGINE / rel).mkdir(parents=True, exist_ok=True)
            else:
                (ENGINE / rel).parent.mkdir(parents=True, exist_ok=True)
                _retry(shutil.copy2, f, ENGINE / rel)
        for f in sorted(ENGINE.rglob("*"), reverse=True):
            rel = f.relative_to(ENGINE)
            if rel in wanted or "__pycache__" in rel.parts:
                continue
            with contextlib.suppress(OSError):
                f.rmdir() if f.is_dir() else f.unlink()
        for name in KIT_TOP_FILES:
            if (new / name).is_file():
                _retry(shutil.copy2, new / name, HOME / name)
                if name.endswith(".sh") and not IS_WIN:
                    os.chmod(HOME / name, 0o755)  # unzipping drops the "executable" flag
    say(f"  Backup of the previous version: {backup}")
    return new_version


def torch_is_cpu_only(py: Path) -> bool:
    """True when the installed PyTorch is the CPU-only build (e.g. 2.15.0+cpu)."""
    r = subprocess.run([str(py), "-c", "import torch; print(torch.version.cuda)"],
                       capture_output=True, text=True, errors="replace")
    return r.returncode == 0 and r.stdout.strip() == "None"


def backend_for_driver(driver: str) -> str:
    """The PyTorch CUDA build that an NVIDIA driver version can run."""
    try:
        major = int(str(driver).split(".")[0])
    except ValueError:
        return "cu130"
    if major >= 595:
        return "cu132"
    if major >= 580:
        return "cu130"
    if major >= 570:
        return "cu128"  # also covers RTX 50-series cards on older drivers
    return "cu126"


def torch_needs_gpu_fix(py: Path) -> bool:
    """True when there is an NVIDIA GPU but the installed PyTorch can't use it."""
    if not nvidia_gpu():
        return False
    r = subprocess.run([str(py), "-c", "import sys, torch; sys.exit(0 if torch.cuda.is_available() else 3)"],
                       capture_output=True)
    return r.returncode != 0


def changelog_for(version: str) -> str:
    try:
        text = (HOME / "CHANGELOG.md").read_text(encoding="utf-8")
    except OSError:
        return ""
    out, keep = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            keep = line[3:].strip().startswith(version)
            continue
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def molab_running(token: str) -> bool:
    return any(molab_alive(port, token) for port in range(DEFAULT_PORT, DEFAULT_PORT + 10) if port_busy(port))


def cmd_update(args: argparse.Namespace) -> int:
    py = venv_python()
    if not py.exists():
        die(f"Molab is not installed yet. Run {INSTALLER} first.")
    if molab_running(get_token()):
        die("Molab is running. Close the black Molab window first, then run the update again.")

    say(f"\n  ===  Updating {APP}  ===\n  This copy: version {local_version()}")
    new_version = None
    src = None if args.offline else update_source()
    if args.offline:
        say("  Not looking online - refreshing this copy only.")
    elif not src:
        say("  No update source is set (molab/update.json) - refreshing this copy only.")
    else:
        latest = remote_version(src)
        if latest is None:
            say(f"  Could not reach {src['name']} (no internet?) - refreshing this copy only.")
        elif args.force or version_tuple(latest) > version_tuple(local_version()):
            say(f"  New version {latest} found on {src['name']} - downloading Molab's files (small) ...")
            try:
                new_version = apply_new_kit(src)
                say(f"  Molab files updated to version {new_version}.")
            except Exception as e:
                warn(f"Could not apply the update ({e}). Your current version is unchanged.")
        else:
            say(f"  You already have the newest version ({local_version()}).")

    cmd = [str(py), str(ENGINE / "molab.py"), "install", "--refresh", "--no-shortcuts"]
    if args.pytorch:
        say("  Getting the newest PyTorch as well (big download).")
        cmd.append("--upgrade")
    elif torch_needs_gpu_fix(py):
        say("  Your NVIDIA GPU isn't usable by the current PyTorch - getting the right build (big download).")
        cmd.append("--upgrade")
    code = subprocess.run(cmd).returncode
    if code != 0 and "--upgrade" in cmd:
        say("  PyTorch could not be downloaded right now - refreshing the other packages only.")
        code = subprocess.run(cmd[:-1]).returncode

    if new_version:
        notes = changelog_for(new_version)
        if notes:
            say(f"\n  What's new in {new_version}:\n" + "\n".join("    " + l for l in notes.splitlines()))
    return code


def auto_update(token: str) -> bool:
    """When Molab starts: if a newer version is online, install it first (small download)."""
    if os.environ.get("MOLAB_JUST_UPDATED") or os.environ.get("MOLAB_NO_AUTO_UPDATE"):
        return False
    src = update_source()
    latest = remote_version(src, timeout=5) if src else None
    if not latest or version_tuple(latest) <= version_tuple(local_version()):
        return False
    say(f"\n  New Molab version {latest} found (you have {local_version()}) - updating first ...")
    try:
        new_version = apply_new_kit(src)
    except Exception as e:
        warn(f"Could not update ({e}). Starting the current version.")
        return False
    py = venv_python()
    code = subprocess.run([str(py), str(ENGINE / "molab.py"), "install", "--refresh", "--no-shortcuts"]).returncode
    notes = changelog_for(new_version)
    if notes:
        say(f"\n  What's new in {new_version}:\n" + "\n".join("    " + l for l in notes.splitlines()))
    if code != 0:
        warn("Some packages could not be refreshed; Molab will still start. Run the update again later.")
    return True


def announce_updates() -> None:
    """Runs in the background when Molab starts; prints a note if a newer version exists."""
    src = update_source()
    latest = remote_version(src, timeout=6) if src else None
    if latest and version_tuple(latest) > version_tuple(local_version()):
        how = 'double-click "Update Molab.bat"' if IS_WIN else "run ./update.sh"
        say(f"\n  * Molab {latest} is available (you have {local_version()}). To get it, close this\n"
            f"    window and {how}. Your notebooks are kept.\n")


def cmd_check(_args: argparse.Namespace) -> int:
    py = venv_python()
    if not py.exists():
        die("Molab is not installed yet.")
    return 0 if gpu_report(py) else 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        with contextlib.suppress(Exception):
            sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="molab", description=f"{APP}: your own Colab on your own GPU.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("install", help="install or repair Molab")
    p.add_argument("--torch-backend", default="auto",
                   help="which PyTorch build to get: auto (default, matches your GPU driver), cpu, cu126, "
                        "cu128, cu130, cu132 ... or 'pypi' for the plain PyPI build")
    p.add_argument("--upgrade", action="store_true", help="also update PyTorch to the newest build")
    p.add_argument("--no-shortcuts", action="store_true", help="do not create Desktop / menu icons")
    p.add_argument("--refresh", action="store_true", help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("update", help="get the newest Molab and refresh its packages")
    p.add_argument("--pytorch", action="store_true", help="also get the newest PyTorch (big download)")
    p.add_argument("--force", action="store_true", help="re-download Molab even if it is up to date")
    p.add_argument("--offline", action="store_true", help="don't look online; just refresh this copy")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("start", help="start Molab")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port to use (default {DEFAULT_PORT})")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--allow-sleep", action="store_true", help="let the PC sleep while Molab runs")
    p.add_argument("--verbose", action="store_true", help="show all Jupyter messages (for troubleshooting)")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("check", help="test PyTorch and the GPU")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
