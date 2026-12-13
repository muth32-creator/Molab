# Molab server settings.
# "Start Molab" loads this file automatically (it points JUPYTER_CONFIG_DIR here),
# so these settings only affect Molab, never any other Jupyter on your PC.
import getpass
import os
from pathlib import Path

from jupyter_server.auth.identity import PasswordIdentityProvider, User

c = get_config()  # noqa: F821  (provided by Jupyter when it reads this file)

HERE = Path(__file__).resolve().parent                  # Molab/molab/config
HOME = Path(os.environ.get("MOLAB_HOME") or HERE.parents[1])
STATE = HOME / ".molab"

# --- Where it runs -------------------------------------------------------------
c.ServerApp.ip = "127.0.0.1"                 # only this PC can open Molab
c.ServerApp.port = int(os.environ.get("MOLAB_PORT", "8899"))
c.ServerApp.port_retries = 0                 # the launcher picks a free port itself
c.ServerApp.open_browser = False             # the launcher opens the browser
c.ServerApp.root_dir = str(HOME / "notebooks")
c.ServerApp.answer_yes = True                # Ctrl+C stops Molab without a y/n prompt
c.ServerApp.allow_root = True                # Linux/WSL users who work as root
# keep the Molab window readable; "Start Molab.bat --verbose" shows everything
c.Application.log_level = os.environ.get("MOLAB_LOG_LEVEL", "ERROR")

# --- Never disconnect ----------------------------------------------------------
c.MappingKernelManager.cull_idle_timeout = 0          # never shut down idle notebooks
c.MappingKernelManager.cull_busy = False
c.ServerApp.shutdown_no_activity_timeout = 0          # never stop the server on its own
c.TerminalManager.cull_inactive_timeout = 0           # never close idle terminals
# Connections to the browser are checked every 30 s and only dropped after 90 s of silence
# (Jupyter's defaults). Molab 2.2 and older set the limit to 30 s, which dropped every
# connection after its first check: kernels quietly reconnected, but the code tools gave up.
import logging  # noqa: E402


class _HideTornadoPingNote(logging.Filter):
    """Tornado prints a harmless note about these numbers (its own pinging is not used)."""

    def filter(self, record):
        return "websocket_ping_timeout" not in record.getMessage()


logging.getLogger("tornado.general").addFilter(_HideTornadoPingNote())
# Allow big printouts (Jupyter's default throttles at 1 MB/s)
c.ZMQChannelsWebsocketConnection.iopub_data_rate_limit = 1e7
c.ZMQChannelsWebsocketConnection.iopub_msg_rate_limit = 1e4

# --- Cells keep running and saving output with the browser closed ----------------
# (jupyter_server_nbmodel runs cells on the server; jupyter-collaboration keeps the
#  notebook document on the server and saves it to disk as outputs arrive)
c.YDocExtension.document_save_delay = 1
c.YDocExtension.document_cleanup_delay = None        # keep open notebooks in memory after the tab closes,
                                                     # so outputs of running cells are still written
c.YDocExtension.session_store_path = str(STATE / "collaboration_sessions.json")
c.SQLiteYStore.db_path = str(STATE / "ystore.db")
c.SQLiteYStore.squash_after_inactivity_of = 3600      # keep the history database small

# Progress tables that update in place (e.g. Hugging Face Trainer) keep updating too
import sys  # noqa: E402

sys.path.insert(0, str(HERE))
import molab_display_updates  # noqa: E402,F401

# RAM / CPU meter in the top bar
c.ResourceUseDisplay.track_cpu_percent = True

# Molab menu > Check for updates, and a pop-up when a newer Molab exists
# (molab_server.py; switched on by jupyter_server_config.d/molab_server.json)
c.LabApp.check_for_updates_class = "molab_server.MolabUpdateNotice"

# Each notebook is also saved as a .py file next to it (Molab menu > Settings to turn off)
c.ContentsManager.post_save_hook = "molab_server.save_py_copy"

# Molab's own add-ons (the GPU meter in the top bar)
c.LabApp.extra_labextensions_path = [str(HERE / "labextensions")]

# --- Code tools: Jump to definition (Ctrl+B), hover docs, error underlines ------------
# jupyterlab-lsp talks to the Python language server (pylsp). Package code that Jump to
# definition opens lives outside the notebooks folder; Molab's contents manager serves it
# read-only (molab_server.MolabContentsManager), so no link to the whole drive is needed.
c.ServerApp.contents_manager_class = "molab_server.MolabContentsManager"
try:
    from jupyter_lsp.specs.python_lsp_server import PythonLSPServer

    _pylsp = PythonLSPServer()(None)["pylsp"]
    if _pylsp.get("argv"):
        # Molab's own Python runs it (molab_pylsp.py); problems go to .molab/pylsp.log
        _pylsp["argv"] = [sys.executable, str(HERE / "molab_pylsp.py"), "--log-file", str(STATE / "pylsp.log")]
        _pylsp["display_name"] = "Python code tools (pylsp)"
        c.LanguageServerManager.language_servers = {"pylsp": _pylsp}
except Exception:  # code tools not installed: Molab works without them
    pass

# --- Molab look --------------------------------------------------------------
c.LabApp.custom_css = True                            # loads config/custom/custom.css
c.ServerApp.extra_static_paths = [str(HERE / "static")]  # Molab tab icons


# --- Your name in the top-right corner instead of "Anonymous ..." -----------------
class MolabIdentity(PasswordIdentityProvider):
    def generate_anonymous_user(self, handler):
        try:
            name = os.environ.get("MOLAB_USER_NAME") or getpass.getuser() or "Molab"
        except Exception:
            name = "Molab"
        words = name.replace("_", " ").replace(".", " ").split()
        initials = "".join(w[0] for w in words[:2]).upper() if len(words) > 1 else name[:2].upper()
        return User(
            username="molab",
            name=name,
            display_name=name,
            initials=initials or "MO",
            avatar_url=None,
            color="#6D28D9",
        )


c.ServerApp.identity_provider_class = MolabIdentity
